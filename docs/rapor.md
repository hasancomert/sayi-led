# Sayı-LED: söylenen sayıyı 4 LED'de gösteren STM32 (TinyML)

> Taslak (2026-12-18). `…` ile gösterilen yerler kart testinden, Edge Impulse'tan ve `eval_device.py` çıktısından gelen
> sayılarla doldurulacak. Köşeli parantezdeki numaralar sondaki kaynaklar.

## 1. Özet

Mikrofona söylenen Türkçe sayıyı (sıfır…on beş) STM32F401 "Black Pill" kartının üzerinde çalışan küçük bir sinir ağı tanır
ve 4 LED'de binary gösterir ("on üç" → 1101). Ödevdeki "tiny LLM" ifadesi TinyML olarak yorumlandı: dil modeli yok, işi
18 sınıflı bir anahtar kelime (keyword spotting) sınıflandırıcısı yapıyor [1]. Sınıflar: 16 sayı, `noise` (kelime
olmayan sesler) ve `unknown` (sayı olmayan kelimeler).

Ses kartın kendi mikrofonundan (MAX9814) alınır. Pencereyi kesen, ön işlemeyi yapan ve modeli çalıştıran kod kartta. PC
yalnızca veri toplamak ve sonucu izlemek için kullanılır.

Sonuç: canlı testte doğruluk %…, LED'de doğru sonuç %… (bölüm 10).

## 2. Donanım

| Parça | Görevi |
|---|---|
| WeAct STM32F401 Black Pill (çip `cip:` satırına göre: F401CC 64 KB RAM ya da …) | Örnekleme, tetik, MFCC, sinir ağı, LED'ler |
| MAX9814 mikrofon modülü | Elektret mikrofon + otomatik kazançlı (AGC) yükselteç |
| 4 LED + 4 × 330 Ω (B6…B9) | Sonuç, binary (bit0 en sağda) |
| Karttaki KEY butonu (PA0), C13 LED'i | Kaydı başlatma, durum |
| USB-C | Güç, yükleme (DFU), PC ile seri bağlantı (CDC) |

MAX9814'ün AGC'si yakındaki yüksek sesleri kısar (kırpılmasın), uzaktaki sessiz sesleri yükseltir. Azami kazanç Gain pini
boşta 60 dB, VDD'ye bağlıyken 40 dB, GND'ye bağlıyken 50 dB. Çıkış 1,25 V DC üzerinde en fazla yaklaşık 2 Vpp, yani
3,3 V'luk ADC'ye doğrudan bağlanabilir [2]. Gain GND'de (50 dB) başlandı. AR pini boş bırakıldı (varsayılan
attack/release oranı 1:4000) [2]. Bağlantı şeması `README.md`'de.

## 3. Mimari

```
MAX9814 OUT ─► PA1 ─► ADC1 ◄── TIM2 TRGO (16 kHz)
                        │  DMA2 Stream0, dairesel
                        ▼
          halka tampon: 103 çerçeve × 10 ms (33 KB)
                        │
                        ▼
          tetik (çerçeve enerjisi, uyarlanır eşik)
                        │  başlangıçtan 120 ms önce başlayan 1 sn
                        ▼
          ön işleme (int16, DC çıkarma)
                 ┌──────┴────────────────────┐
                 ▼                           ▼
  Edge Impulse: MFCC → sinir ağı      USB CDC → PC
  (int8, EON)                         (record.py: eğitim verisi;
                 │                     demo/test: izleme)
                 ▼
  LED'ler (binary) ya da PC13 yanıp söner; seri porta ilk 3 sınıf
```

Temel karar: eğitim verisi de aynı yoldan toplanır. `record.py --port`, kartın kestiği ve ön işlediği pencereyi
kaydeder. Model eğitimde ve kartta birebir aynı biçimde pencereler görür. Şartname bunu istiyor: "Veri toplamada ve
çıkarımda AYNI ön işleme kullanılmalı" [1].

Kartın akışı:
1. Butona bas: kart 300 ms ortam sesini ölçer, sonra PC13 yanar.
2. Konuş: kart sesin başladığı anı bulur ve 1 sn'lik pencereyi keser.
3. Pencere MFCC'ye, oradan sinir ağına verilir.
4. Sonuç LED'lere yazılır.

## 4. Ses yakalama ve zamanlama (ADC + timer + DMA)

Örnekleme yazmaç düzeyinde kuruldu (`firmware/src/capture.cpp`). İşlemci örnek başına hiçbir şey yapmaz, kesme de yok.

- **Timer (TIM2):** Saat 84 MHz (F401) ya da 96 MHz (F411). APB1 bölücüsü 1 değilse timer saati PCLK1'in iki katıdır
  [9]; kod bunu `RCC->CFGR`'den okur. ARR = 84 000 000 / 16 000 − 1 = 5249: tam 16 000 Hz. F411'de 6000 − 1 = 5999.
  Her taşmada güncelleme olayı TRGO çıkışına verilir (MMS = 010). Kart `merhaba:` satırında (port açılınca ya da `I`
  komutuyla) SYSCLK ve ARR'yi yazar: hesap kartta görülebilir.
- **ADC1 (PA1, kanal 1):** 12 bit. TIM2_TRGO'nun yükselen kenarıyla tetiklenir (EXTSEL = 0110 [7]). ADC saati
  PCLK2/4: F401'de 21 MHz, F411'de 24 MHz. Örnekleme süresi 84 döngü, 12 bit dönüşüm 12 döngü daha [9]: toplam 96
  döngü ≈ 4,6 µs. 16 kHz'te iki örnek arası 62,5 µs, ADC rahat yetişir.
- **DMA2 Stream0, kanal 0 (ADC1) [9]:** Her dönüşüm sonucunu (16 bit) halka tampona yazar. Tampon dairesel, uzunluğu
  103 × 160 = 16 480 örnek (32 960 bayt).
- **Okuma:** Ana döngü DMA'nın kalan sayacını (NDTR) yoklar ve tamamlanan 10 ms'lik çerçeveleri sayar. İşlenmeyi
  bekleyen çerçeve sayısı 102'ye ulaşırsa (işlem geride kalırsa) `ERR halka tasti` verir.
- **Neden 103 çerçeve:** Pencere 100 çerçeve. Kalan 3 çerçeve payı, pencerenin son çerçevesi yazılırken DMA'nın ilk
  çerçeveyi ezmemesi için.
- **İkinci tampon yok:** Kayıt durunca halka yerinde döndürülür (`std::rotate`), pencere bitişik hale gelir. 12 bit
  değerler aynı yerde int16'ya çevrilir. Edge Impulse'a `signal_t.get_data` ile verilir: float'a çeviri istendiği anda,
  parça parça yapılır. Şartname de ikinci tampon tutulmamasını istiyor [1].

## 5. Ön işleme

1. **12 bit → int16:** `c = (adc − 2048) × 16`. Kayıpsız: her ADC değeri ayrı bir int16 değere düşer. int16 aralığının
   tamamı kullanılır.
2. **DC çıkarma:** Pencerenin ortalaması çıkarılır. MAX9814'ün 1,25 V'luk ofseti [2] ADC'de yaklaşık 1551'e, int16'da
   −7950 civarına düşer; ortalama çıkarılınca sinyal 0 etrafına oturur.
3. **Yuvarlama ve kırpma:** Ortalama Python'un `round`'u gibi yuvarlanır (yarımda çift olana). Sonuç int16'ya kırpılır.

Aynı işlem PC araçlarında da var (`tools/audio.py`). PC mikrofonu ve telefon kayıtları da aynı biçime gelir.

## 6. Tetikleme

Kod: `firmware/src/trigger.c`. Çerçeve 10 ms (160 örnek).

- **Çerçeve enerjisi:** Çerçevenin varyansı: `(n·Σx² − (Σx)²) / n²`. Tamsayıyla hesaplanır, DC'den etkilenmez.
- **Gürültü tabanı:** Komut ya da butondan sonraki ilk 30 çerçevede (300 ms) tetik kapalı. Bu sürede taban ölçülür:
  30 enerjinin medyanı. Medyan, butonun tıkırtısı gibi tek bir sesten etkilenmez. Taban ölçülünce PC13 yanar ve kart
  PC'ye `GO` yollar.
- **Eşik:** `max(8 × taban, 100²)`. 8 katlık enerji yaklaşık 9 dB eder. Alt sınır, çok sessiz odada fanın ya da nefesin
  tetiklemesini önler.
- **Başlangıç:** 3 çerçeve art arda eşiği aşarsa ses başlamış sayılır. Tek bir çıtırtı tetiklemez.
- **Tabanın uyarlanması:** Eşiği aşmayan çerçeveler tabanı yavaşça günceller: `taban += 0,05 × (e − taban)`. Neden
  gerekli: MAX9814'ün AGC'si sessizlikte kazancı artırır, gürültü de onunla yükselir [2]. Şartname eşiğin bu yüzden
  uyarlanmasını istiyor [1].
- **Pencere:** Başlangıçtan 12 çerçeve (120 ms) önce başlar ve 100 çerçeve (1 sn) sürer. Ön tampon, kelimenin yumuşak
  başlangıcının ("s", "ş", "y") kesilmemesi için.
- **Zaman aşımı:** `GO`'dan sonra 3 sn içinde ses gelmezse kayıt iptal olur: `TIMEOUT`, PC13 yanıp söner.

Aynı algoritma Python'da da var (`tools/audio.py`): PC mikrofonuyla ve telefonla toplanan veri aynı kuralla kesilir.
İki kodun aynı kararı verdiği testle kanıtlandı: `tools/tests/test_firmware_c.py`, C kodunu gcc ile derleyip ctypes ile
çağırır. 300 rastgele sinyalde ve sınır durumlarında (eşiğe tam eşit enerji, zaman aşımı sınırında başlayan ses, tam
sessizlik) enerji, taban, başlangıç ve DC çıkarma sonuçları bit bit aynı çıkıyor.

## 7. Veri

- **Toplama:** `tools/record.py --port` sayıları karışık sırayla söyletir. Ekranda `● konuş` (kartta PC13) görününce
  söylenir. Her kayıt dinletilir, istenirse tekrarlanır. Dosya adı `<etiket>.<konuşmacı>_<zaman>.wav`. Edge Impulse
  etiketi dosya adından çıkarır.
- **Kaynaklar:** asıl veri kartın mikrofonu (`data/board`); PC mikrofonu ve telefon kayıtları ek veri.
- **Konuşmacılar:** … kişi (kadın …, erkek …).
- **Kayıt sayısı:** etiket başına … (tablo: `python tools\prepare_dataset.py report` çıktısı).
- **Test kümesi:** eğitimde hiç olmayan bir kişinin kayıtları. Demoda hoca konuşacağı için modelin yeni bir sese ne kadar
  genellediğini en iyi bu ölçer. Rastgele bölme aynı kişiyi iki tarafa da koyar ve sonucu iyimser gösterir.
- **`unknown`:** Türkçe kelimeler. Sayılara benzeyenler bilerek seçildi (onur, bira, ikiz, üçgen, beşik, altın, yedek,
  sekme, dokunmak, sıfat): model bunları reddetmeyi öğrensin. Edge Impulse'ın hazır `unknown` verisi Google Speech
  Commands'ın bir alt kümesinden [6]. İngilizce kelimeler Türkçe sayılara benzeyebileceği için (ör. İngilizce "on")
  kullanılmadı.
- **`noise`:** Oda sesi (`record.py --noise`), tetiği aşan kelime dışı sesler (alkış, masaya vurma, öksürük) ve Edge
  Impulse'ın hazır noise örnekleri. Bu örnekler Microsoft MS-SNSD'den, lisansı BSD 3-Clause Clear [6].
- **Gizlilik:** `data/` git'e girmez, Edge Impulse projesi özel: veride arkadaşların sesi var.

## 8. Model (Edge Impulse)

- **Impulse:** Time series data (pencere 1000 ms, 16 kHz) → Audio (MFCC) → Classification (Keras). Bu, Edge Impulse'ın
  anahtar kelime eğitimindeki yapı [3].
- **MFCC:** Ses, kısa çerçevelere bölünür ve her çerçevenin Mel ölçeğindeki spektrumu çıkarılır. Sonra DCT ile birkaç
  katsayıya sıkıştırılır; genellikle 13 katsayı tutulur. Edge Impulse bunu konuşma tanıma için referans blok olarak
  veriyor [4]. Kullanılan parametreler: çerçeve uzunluğu … s, adım … s, katsayı …, filtre … (Studio'daki değerler).
- **Sinir ağı:** Studio'nun varsayılan ağı (…). Data augmentation açık: eğitimde örneklere gürültü eklenir, zaman ve
  frekans bantları maskelenir. Model ezberlemesin (overfitting) diye [3].
- **Dışa aktarım:** Arduino library, Quantized (int8) ve EON Compiler [5].
  - int8: ağırlıklar ve ara değerler 8 bit tamsayı; ağırlıklar float32'ye göre dört kat az yer kaplar.
  - EON Compiler: aynı doğrulukla daha az RAM ve flash kullanır [5].
  - Zip `tools/add_model.py` ile `firmware/lib/`'e kurulur.
- **Kartta:** `firmware/src/classify.cpp`. `run_classifier()` MFCC'yi ve ağı çalıştırır. En olası 3 sınıf seçilir. Kart
  `RES` satırında MFCC ve ağın süresini de yazar.

| | Edge Impulse tahmini | Kartta ölçülen |
|---|---|---|
| MFCC süresi | … ms | … ms (`RES ... dsp`) |
| Sinir ağı süresi | … ms | … ms (`RES ... nn`) |
| RAM | … KB (peak) | derleme … KB; `mem:` heap … + yığın … |
| Flash | … KB | derleme … KB |

## 9. Eşik ve etiket eşlemesi

- **Eşik:** En olası sınıf bir sayıysa ve güveni ≥ 0,6 ise sayı LED'lere binary yazılır (`firmware/src/config.h`,
  `CONF_MIN`). Değilse LED'ler eski hâlinde kalır, PC13 üç kez hızlı yanıp söner. Bu durumlar: sınıf `noise` ya da
  `unknown`, ya da güven düşük. Seri porta her durumda ilk 3 sınıf ve olasılıkları yazılır [1].
- **Neden eşik:** Model her sese 18 sınıftan birini atamak zorunda. Eşik, kararsız tahminin LED'leri yanlış sayıya
  çevirmesini önler. Bedeli: bazı doğru ama düşük güvenli tahminler de gösterilmez. Cihaz testi bunları "eşik altı"
  diye sayar. Eşik bu sayıya ve yanlış tahminlerin güven değerlerine bakılarak ayarlanır.
- **Etiket → sayı:** Sınıfın sırasına güvenilmez. Edge Impulse'ın sınıf sırası bize bağlı değil (alfabetik olabilir: o
  zaman 0. sınıf "alti" olur). Sayı, etiketin adı 16 elemanlı tabloda (`sifir` … `on_bes`) aranarak bulunur. Tabloda
  olmayan etiket (`noise`, `unknown`) LED'e gitmez. Bu tablonun PC araçlarındaki etiket listesiyle aynı olduğu da test
  ediliyor.

## 10. Sonuçlar

| Ölçü | Değer |
|---|---|
| Edge Impulse doğrulama doğruluğu | %… |
| Edge Impulse test doğruluğu (ayrılan kişi) | %… |
| Kartta statik test (`eval_device.py --wav data\test`) | %… (… pencere) |
| Kartta canlı test (… kişi × 16 sayı × 3) | %… |
| LED'de doğru sonuç (canlı) | %… |
| Eşik altı (canlı) | … |

Karışıklık matrisi (canlı test, `eval_device.py` çıktısı):

```
…
```

Gözlemler: en çok karışan çiftler …. İki kelimeli sayılar "on" ile başlar; ikinci kelimeleri de tek başına bir sayıdır.
Bu yüzden `on` ↔ `on_X` ve `bir` ↔ `on_bir` gibi çiftlere özellikle bakıldı.

## 11. Sınırlar

- **Pencere 1 sn:** Yavaş söylenen iki kelimeli sayılar ("on dört") sığmayabilir. `prepare_dataset.py report` sürelerini
  ölçer: …. Pencereyi büyütmek RAM ister (her 0,1 sn için 3,2 KB).
- **Bas-konuş:** Kayıt butonla başlar; sürekli dinleme yok (şartnamedeki kabul [1]).
- **Ses kaynağı:** …. Yedek mod (kulaklık mikrofonu) kullanıldıysa: pencereyi PC kesti, karta USB'den gitti;
  MFCC + model kartta çalıştı, sonuç kartın LED'lerinde. Bunu Özet'te de yaz.
- **Konuşmacı çeşitliliği:** Veri … kişiden geliyor. Hiç duyulmamış bir sesle (hoca) başarı düşebilir. Ayrılan kişiyle
  yapılan test bunun yaklaşık ölçüsü.
- **RAM (F401CC, 64 KB):** Statik 38 KB'nin 33 KB'si ses halkası. Edge Impulse'ın tamponlarına ve yığına yaklaşık 27 KB
  kalıyor. Daha büyük bir model için F411 (128 KB) ya da en son seçenek olarak 8 kHz gerekir. 8 kHz'te veri ve model
  de 8 kHz olur.
- **Örtüşme (aliasing):** 16 kHz örneklemede 8 kHz üstündeki sesler alt frekanslara katlanır. İsteğe bağlı RC filtre
  (1 kΩ + 22 nF, kesim ≈ 7,2 kHz) bunu azaltır. Kurulumda kullanıldı mı: ….
- **Doğrulama:** Tetiğin C ve Python sürümlerinin aynılığı bilgisayarda kanıtlandı. Kartta tetik gerçek gürültüyle
  çalışır, onu canlı test ölçer.

## 12. Demo videosu çekim listesi

Hedef süre 3–4 dk. Telefonu sehpaya koy, odayı biraz karart: LED'ler net görünsün. Ekranı ayrıca kaydet (ör. OBS),
montajda yan yana koy.

1. **Giriş (10 sn):** proje adı ve tek cümle: "Söylenen Türkçe sayıyı kart kendisi tanıyor, LED'lerde binary gösteriyor."
2. **Donanım (20 sn):** yakın plan: Black Pill, MAX9814, 4 LED. PA1 ve B6…B9 kablolarını göster.
3. **Açılış (10 sn):** NRST'ye bas. LED testi: 1, 2, 4, 8, sonra hepsi.
4. **Bilgi (15 sn):** ekranda `python tools\link.py --port COMx`. `cip:`, `model:` ve `mem:` satırlarını kısaca anlat.
5. **Demo (60 sn):** `python tools\demo.py --port COMx`. Butonla 4–5 sayı söyle, iki kelimeliler de olsun:
   - "on üç" → 1101
   - "yedi" → 0111
   - "on beş" → 1111
   - "sıfır" → 0000

   Her seferinde LED'leri ve ekrandaki güven/süre satırını göster.
6. **Reddetme (20 sn):** "merhaba" de, sonra alkışla. LED'ler değişmez, PC13 yanıp söner.
7. **Başka bir ses (20 sn):** bir arkadaş 2–3 sayı söylesin. Tercihen eğitim verisinde olmayan biri.
8. **PC'siz (20 sn):** USB'yi powerbank'e tak. Butona bas, sayı söyle, LED'ler yanar.
9. **Sonuçlar (20 sn):** `eval_device.py` özeti ve karışıklık matrisi, Edge Impulse ekran görüntüleri.
10. **Kapanış (10 sn):** bir cümlelik sınır ("1 sn pencere, bas-konuş") ve teşekkür.

## Kaynaklar

1. Şartname: `CLAUDE.md` (kullanıcının özgün şartnamesi, 2026-12-08; bölüm "Mimari" ve "Aşamalar").
2. Adafruit, "Adafruit AGC Electret Microphone Amplifier - MAX9814" rehberi, "Overview" ve "Wiring and Test" bölümleri:
   https://learn.adafruit.com/adafruit-agc-electret-microphone-amplifier-max9814/overview
3. Edge Impulse, "Keyword spotting" (uçtan uca eğitim): https://docs.edgeimpulse.com/tutorials/end-to-end/keyword-spotting
4. Edge Impulse, "Audio MFCC": https://docs.edgeimpulse.com/studio/projects/processing-blocks/blocks/audio-mfcc
5. Edge Impulse, "Deployment": https://docs.edgeimpulse.com/studio/projects/deployment
6. Edge Impulse, "Keyword spotting" veri seti: https://docs.edgeimpulse.com/datasets/audio/keyword-spotting
7. STMicroelectronics, STM32CubeF4 HAL, `stm32f4xx_hal_adc.h` (`ADC_EXTERNALTRIGCONV_T2_TRGO`). PlatformIO
   `ststm32@20.0.0` ile gelen framework-arduinoststm32 4.30000.0 paketinde okundu.
8. STM32duino, Arduino_Core_STM32, `libraries/USBDevice/src/cdc/usbd_cdc_if.c` (`CDC_connected`: PC portu açmamışsa
   USB yazması beklemez). Aynı pakette okundu: https://github.com/stm32duino/Arduino_Core_STM32
9. STMicroelectronics, RM0368 Reference manual (STM32F401xB/C ve STM32F401xD/E); F411 için RM0383. Kullanılan bilgiler:
   APB1 timer saatinin iki katına çıkması, ADC'nin 12 bitlik dönüşüm süresi, DMA2'de ADC1'in Stream0/kanal 0'a
   bağlanması. Bu rapor yazılırken belgeden sayfa numarasıyla yeniden doğrulanmadı. Kartta `merhaba:` satırı (ARR) ve
   `level` komutu (örnekler geliyor mu) bunları sınar.
