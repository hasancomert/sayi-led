# Proje: Söylenen sayıyı 4 LED'de binary gösteren STM32 (TinyML keyword spotting)

> Bu dosyanın "Aşama 0 kararları" bölümüne kadarki kısmı kullanıcının özgün şartnamesidir (2026-12-08). Sonraki
> bölümler şartnamenin üstüne yazar; çelişki olursa onlar geçerlidir.

## Amaç
Mikrofona söylenen Türkçe sayıyı (sıfır…on beş) kartın üzerinde çalışan küçük bir ML
modeliyle tanı, sonucu 4 LED'de binary göster ("on beş" → 1111). Bu bir üniversite
ödevi: çalışan bir demo, demo videosu ve hocaya anlatabileceğim kısa bir rapor gerekiyor.
Ödevdeki "tiny LLM" ifadesini TinyML olarak yorumluyoruz: dil modeli yok, işi küçük bir
keyword spotting sınıflandırıcısı yapacak.

## Donanım
- Kart: WeAct STM32F401 "Black Pill". İlanda STM32F401CDU6 (384 KB flash / 96 KB RAM)
  yazıyor ama ilan tutarsız; kart CCU6 (256 KB / 64 KB) de olabilir. Çipin üstündeki
  yazı netleşene kadar F401CC'ye göre çalış (RAM bütçesi 64 KB).
- 25 MHz HSE, USB-C. PC13'te kullanıcı LED'i var (büyük ihtimalle aktif-düşük). PA0'da
  KEY butonu var; büyük ihtimalle basınca GND'ye çekiyor, bu yüzden iç pull-up +
  aktif-düşük varsay ve test et.
- ST-Link yok, yükleme USB DFU ile: BOOT0 basılıyken NRST'ye kısa bas; kart
  0483:df11 "STM32 BOOTLOADER" olarak görünür. Windows'ta dfu-util için Zadig ile sürücü
  kurmak gerekebilir. (Zephyr blackpill_f401cc ve RIOT weact-f401cc sayfaları)
- Mikrofon: MAX9814 modülü (otomatik kazançlı elektret amfisi). Çıkış ~1,25 V DC
  üzerinde en fazla ~2 Vpp; besleme 2,7–5,5 V. Girişi 3,3 V'a kadar olan bir ADC'ye
  doğrudan bağlanabilir. Varsayılan azami kazanç 60 dB; Gain pini VCC'ye ya da GND'ye
  bağlanınca 40 ya da 50 dB olur (hangisinin hangisi olduğunu datasheet'ten doğrula).
  AR pini boş kalsın. (Adafruit)
- Not: Robotistan'ın "Ses Sensör Kartı"nın açıklamasında yalnızca dijital çıkış
  (ses var/yok) geçiyor. Kelime tanımaya uygun değil, kullanmıyoruz.
- 4 LED + 330 Ω, aktif-yüksek. Fiziksel sıra soldan sağa bit3…bit0.
- Bilgisayar: Windows laptop, Python 3.

## Pin planı
- MAX9814 OUT → PA1 (ADC1_IN1); VDD → 3V3; GND → GND
- LED bit0, bit1, bit2, bit3 → PB6, PB7, PB8, PB9
- Kayıt butonu → PA0 (KEY); durum LED'i → PC13
- USB CDC (sanal COM): log + PC'ye ses aktarımı
- Opsiyonel: OUT ile PA1 arasına ~1 kΩ + 22 nF koy (≈7 kHz alçak geçiren; aliasing'e karşı).

## Araç zinciri (aşama 0'da gerekçelendirip seç)
- Tercihim PlatformIO, çünkü derleme ve yüklemeyi komut satırından sen yapabilirsin:
  platform = ststm32, board = blackpill_f401cc, upload_protocol = dfu.
- Çerçeve olarak ikisinden birini seç: Arduino (STM32duino; USB CDC hazır, gerekince
  HAL'e inilir) ya da STM32Cube (saf HAL). Edge Impulse dışa aktarımını seçtiğin
  çerçeveye göre al (Arduino library ya da C++ library).
- Alternatif: STM32CubeIDE + EI C++ library (Shawn Hymel'in örneği bu yolu izliyor). Bu
  yolda GUI adımlarını bana tarif etmen gerekir.
- Claude Code WSL'de çalışıyorsa USB erişimi (DFU, COM port) sorun çıkarabilir. Yükleme
  ve seri port araçlarını Windows tarafında çalıştır.

## Mimari
1. Saat: HSE 25 MHz → SYSCLK 84 MHz, USB 48 MHz (ör. PLLM=25, PLLN=336, PLLP=4, PLLQ=7;
   doğrula).
2. Ses yakalama: ADC1 + DMA, 16 kHz'lik bir timer TRGO'su ile tetiklenir (ör. 84 MHz
   timer saatinde PSC=0, ARR=5249). Tek 1 sn'lik tampon: 16000 örnek × 2 bayt = 32 KB.
   Ön işleme: DC'yi çıkar (pencere ortalaması), 12 bit'i int16'ya ölçekle. Veri
   toplamada ve çıkarımda AYNI ön işleme kullanılmalı.
3. Tetikleme: butona basınca kart dinlemeye hazır olur (PC13 yanar). Ses enerjisi eşiği
   aşınca ~100–150 ms ön tamponla 1 sn'lik pencere alınır; aynı tampon dairesel
   kullanılırsa ek RAM gerekmez. 3 sn içinde ses gelmezse kayıt iptal edilir.
   Eşik gürültü tabanına göre uyarlansın, çünkü MAX9814'ün otomatik kazancı sessizlikte
   gürültüyü yükseltebilir. Basit yedek: butondan hemen sonra sabit 1 sn kayıt.
4. Çıkarım: Edge Impulse kütüphanesi (int8 + EON). Ham int16 tamponu signal_t.get_data
   içinde float'a çevirerek ver; ikinci bir tampon tutma.
5. Çıkış:
   - En olası sınıf bir sayıysa ve güveni ≥ eşikse (başlangıç 0,6), sayıyı LED'lere
     binary yaz.
   - Sınıf noise ya da unknown ise veya güven düşükse LED'ler aynı kalsın, PC13 hızlı
     yanıp sönsün.
   - Seri porta ilk 3 sınıfı ve olasılıklarını logla.
6. Etiketten sayıya: sınıf indeksine güvenme (EI etiketleri alfabetik sıralayabilir);
   etiket adı → sayı tablosu kullan.
7. Sınıflar: sifir, bir, iki, uc, dort, bes, alti, yedi, sekiz, dokuz, on, on_bir,
   on_iki, on_uc, on_dort, on_bes, noise, unknown.

## Aşamalar (her aşamanın sonunda dur; ne yaptığını ve nasıl test edeceğimi söyle)
0. Plan: proje ağacını (firmware/, tools/, data/, docs/), araç zinciri kararını ve
   riskleri yaz; onay iste.
1. İskelet (mikrofonsuz): saat, GPIO, USB CDC. Butona her basışta bir sayaç 0'dan 15'e
   ilerlesin ve LED'lerde binary görünsün. CDC'de "merhaba" logu olsun; DFU ile yükleme
   talimatını yaz.
2. Ses yakalama: ADC + timer + DMA ile 16 kHz kayıt; CDC'ye RMS/tepe seviye logu.
   - Yakalama modu: işlenmiş 1 sn'lik int16 pencereyi çerçeveli ikili protokolle
     (başlık + uzunluk + CRC) PC'ye gönder.
   - tools/capture.py: port, etiket ve adet alır; "şimdi 'on üç' de" diye yönlendirir;
     16 kHz mono 16-bit WAV kaydeder; kaydı dinletir ve "tekrar" dememe izin verir.
   - Dosya adı: data/raw/<etiket>/<etiket>.<zaman>.wav. Kayıtları dinleyip kırpılma ve
     kelimenin kesilmesi açısından ben doğrulayacağım.
3. Veri araçları: tools/prepare_dataset.py
   - Telefon gibi başka kaynaklardan gelen kayıtları 16 kHz mono 16-bit'e çevir.
   - Kelimeyi kartla aynı ön tampon kuralıyla hizala; 1 sn'ye kırp ya da doldur.
   - Sınıf başına kayıt sayısını çıkar.
   - İki kelimeli sayıların (on bir…on beş) sürelerini ölç. 1 sn'ye sığmıyorsa raporla;
     pencereyi 1,2–1,5 sn yapmayı RAM'e göre değerlendir.
4. Edge Impulse (Studio adımlarını ben tarayıcıda yapacağım). docs/edge-impulse.md
   kontrol listesini şu sırayla yaz:
   - Proje oluşturma.
   - Veri yükleme: Studio Upload ya da edge-impulse-uploader (etiket verme yolunu
     güncel belgeden kontrol et).
   - noise ve unknown için EI'nin hazır keyword spotting veri seti. unknown'da Türkçe
     sayılara benzeyen İngilizce kelimeler (ör. "on") varsa çıkar.
   - Impulse: 1 sn pencere, MFCC, varsayılan NN, data augmentation açık.
   - Karışıklık matrisinde "on" ile "on_X" çiftlerine bak.
   - Deployment: seçtiğin kütüphane tipi, Quantized (int8), EON Compiler.
   - Peak RAM ve flash değerlerini not etmemi söyle.
5. Entegrasyon: indirdiğim zip'i projeye ekle ve derle; flash/RAM kullanımını raporla.
   Shawn Hymel'in ei-keyword-spotting reposu referans ama birkaç yıllık olabilir; güncel
   EI SDK yapısına göre doğrula.
6. Cihaz testi: tools/eval_device.py bana rastgele bir sayı söyletsin. Cihazın seri
   porttan verdiği sonucu CSV'ye yazsın; sınıf bazında doğruluk ve karışıklık matrisi
   çıkarsın.
7. Belgeler: README (bağlantı şeması, kurulum, yükleme, kullanım), docs/rapor.md
   (mimari, veri, model, sonuçlar, sınırlar) ve demo videosu için çekim listesi.

## Kısıtlar ve dikkat
- RAM (64 KB varsay): 32 KB ses + model/DSP + USB + yığın sığmalı. Sığmazsa önce
  int8/EON ayarlarına bak; en son seçenek olarak 8 kHz'i öner (o zaman veri ve model de
  8 kHz olur).
- Asıl eğitim verisi kartın kendi mikrofon zincirinden gelsin; telefon kayıtları ek
  veri olarak kullanılsın.
- Demoda hoca konuşacaksa çok konuşmacılı veri şart (sınıf arkadaşlarından kayıt).
- Mikrofon gelmeden aşama 1'i ve EI hattını telefon kayıtlarıyla kur. Mikrofon gelince
  asıl veriyi karttan topla ve modeli yeniden eğit.
- Her aşamayı ayrı commit'le.
- Kod yazdıktan sonra kritik kısımları (ADC/DMA zamanlaması, tetikleme, MFCC + model,
  eşik, etiket eşlemesi) kısaca Türkçe açıkla; hocaya anlatabileceğim düzeyde olsun.

## Kabuller (değiştirilebilir)
- Aralık 0–15 (4 LED). Daha büyük aralık istenirse mimari değişir (ör. onlar ve birler
  ayrı tanınır).
- Dil Türkçe. İngilizce istenirse Google Speech Commands'ta zero…nine hazır var,
  ten…fifteen yok.
- Model kartta çalışır. Hoca izin verirse yedek plan: kart sesi PC'ye yollar, PC
  sınıflandırır, sonuç karta döner.
- Kayıt butonla tetiklenir; sürekli dinleme yok.
- Edge Impulse'ın ücretsiz Developer planı kullanılacak.

## Kaynaklar
- Kart: https://docs.zephyrproject.org/latest/boards/weact/blackpill_f401cc/doc/index.html
- DFU: https://doc.riot-os.org/boards/weact-f401cc
- PlatformIO + DFU: https://community.platformio.org/t/unable-to-upload-code-to-stm32f401cdu6/31132
- MAX9814: https://learn.adafruit.com/adafruit-agc-electret-microphone-amplifier-max9814/overview
- Robotistan sensörü: https://www.robotistan.com/ses-sensor-karti-mikrofon-sensoru
- EI eğitimi: https://docs.edgeimpulse.com/docs/responding-to-your-voice
- EI planları: https://docs.edgeimpulse.com
- STM32 + EI örneği: https://github.com/ShawnHymel/ei-keyword-spotting
- Speech Commands: https://huggingface.co/datasets/google/speech_commands

## Aşama 0 kararları (2026-12-13, onaylandı)
Ayrıntı ve gerekçeler: `docs/superpowers/specs/2026-12-08-sayi-led-design.md`.
- Teslim ~2026-12-18. MAX9814 elde yok, ne zaman geleceği belli değil.
- **Ses girişi: PC mikrofonu → USB CDC → kart.** PC'deki araç tetik + ön tamponla 1 sn'lik pencereyi keser ve karta
  yollar; MFCC + model tamamen kartta. Akış şartnamedeki gibi: butona bas → PC13 yanar → konuş → LED'ler (buton olayı
  USB'den PC'ye gider). Eğitim verisi de aynı mikrofonla toplanır. Raporda açıkça yazılır. Mikrofon gelirse bonus: kart
  pencereyi kendi ADC'sinden alır (TIM2 → ADC1 → DMA2, yazmaç düzeyinde; tetik C'ye taşınır).
- **Araç zinciri:** PlatformIO + Arduino (STM32duino) + EI Arduino library. `ststm32@20.0.0`, `upload_protocol = dfu`,
  `-D PIO_FRAMEWORK_ARDUINO_ENABLE_CDC`. İki ortam: `f401` (`blackpill_f401cc`) ve `f411` (`blackpill_f411ce`); çipin
  yazısı netleşmedi, F411 varsa demoda o (128 KB RAM).
- MAX9814 (gelirse): Gain → GND (50 dB) ile başla; Gain VDD'de 40 dB, boşta 60 dB; AR boş (1:4000) (Adafruit).
- **PC araçları** `tools/`, kökteki `.venv`: numpy, scipy, sounddevice, pyserial; telefon kayıtları için ffmpeg. Pencere
  kesme tek fonksiyon (`tools/audio.py`): `record.py`, `prepare_dataset.py` ve `demo.py` aynı yoldan geçer.
  `capture.py` yerine PC mikrofonuyla çalışan `record.py`.
- Dosya adı `<etiket>.<konuşmacı>_<zaman>.wav`. EI etiketi dosya adının başından `^[a-zA-Z0-9\s-_]+` ile çıkarır
  (konuşmacı noktadan sonra, etikete karışmaz). Konuşmacı adı yalnızca ASCII.
- `noise`: oda sesi, tetikleyen sesler (alkış, kapı), EI'nin hazır gürültü verisi. `unknown`: Türkçe kelimeler, sayılara
  benzeyenler bilerek (onur, bira, ikiz, üçgen, beşik, altın, yedek, sekme, dokunmak, sıfat); EI'nin İngilizce `unknown`'ı
  kullanılmaz.
- `data/` git'e girmez (kişisel veri, boyut). EI projesi özel.
- Süreç: her aşama ayrı commit ve push; aşama sonunda test talimatı; kullanıcı test ederken Claude bir sonrakine geçer.

## Ortam
- Claude bulut oturumunda çalışıyor: derleme ve PC testleri orada. Yükleme, seri port ve mikrofon kullanıcının
  Windows'unda; komutlar PowerShell için. Proje klasörü: `C:\projeler\sayi-led`.
- PlatformIO ayrı ortamda: `python -m venv firmware\.venv`, `firmware\.venv\Scripts\python -m pip install platformio`.
  Derleme `firmware\.venv\Scripts\pio run -d firmware -e f401` (ya da `-e f411`); yükleme aynı komuta `-t upload`.
- PC araçları: `python -m venv .venv`, `.venv\Scripts\Activate.ps1`, `python -m pip install -r tools\requirements.txt`.

## Durum
- Aşama 0 ✓ (plan, 2026-12-13). Gün 1 planı: `docs/superpowers/plans/2026-12-13-sayi-led-gun1.md`.
- Aşama 1 kodu ✓ (2026-12-13): `f401` ve `f411` derleniyor (RAM 4,8 KB, flash 27 KB). Saati framework kuruyor
  (F401: 25/25×336/4 = 84 MHz, USB 48 MHz; F411: 96 MHz). Açılışta `cip:` satırı DEV_ID ve flash boyutunu yazar:
  çipin F401CC/CD/F411 olduğu buradan anlaşılır. Donanım testi kullanıcıda.
- Aşama 2' kodu ✓ (2026-12-13): `tools/audio.py` (tetik, pencere, kalite denetimi, WAV, adlar; ortak) ve
  `tools/record.py` (PC mikrofonu; `● konuş` görününce söylenir, yarıda kalırsa kaldığı yerden sürer). Testler
  `python -m pytest tools/tests -q`. Mikrofonla deneme kullanıcıda.
- Aşama 3 kodu ✓ (2026-12-13): `tools/prepare_dataset.py split` (ffmpeg ile 16 kHz mono; sayma kaydı 16'nın katı
  değilse atlanır; uyarılı pencereler `data/processed_kontrol/`) ve `report` (etiket × konuşmacı, iki kelimeli
  sayıların süresi). espeak-ng ile Türkçe sayma kaydında 32/32 kelime doğru bölündü.
- Aşama 4 belgesi ✓ (2026-12-13): `docs/edge-impulse.md` (veri hazırlama komutları + Studio kontrol listesi,
  EI belgelerinden kaynaklı). Kullanıcıda: kart testi, kayıtlar, EI eğitimi; peak RAM/flash notları.
- MAX9814 geldi (2026-12-18). Gün 2 planı: `docs/superpowers/plans/2026-12-18-sayi-led-gun2.md`. Ses girişi artık
  kartın mikrofonu (şartnamenin aşama 2'si); PC mikrofonu yolu ek veri için duruyor.
- Aşama 2 kodu ✓ (2026-12-18): kart TIM2 (16 kHz) → ADC1 (PA1) → DMA2 halkasıyla dinler, tetiği C'de (`trigger.c`,
  Python'la bit bit aynı: `tools/tests/test_firmware_c.py`) çalıştırır, pencereyi çerçeveyle PC'ye yollar.
  `tools/link.py` (port, bilgi, seviye), `record.py --port` (→ `data/board`). Statik RAM 38 KB (33 KB ses halkası).
  Donanım denemesi kullanıcıda.
- Aşama 5 kodu ✓ (2026-12-18): `tools/add_model.py` EI'nin Arduino library zip'ini `firmware/lib/`'e açar,
  `firmware/src/model.h`'yi yazar (classify.cpp modeli oradan bulur). Sahte kütüphaneyle uçtan uca derlendi (f401 RAM
  38 KB); gerçek EI kütüphanesiyle derleme ve RAM/flash raporu kullanıcının zip'iyle.
- Aşama 6 kodu ✓ (2026-12-18): `tools/eval_device.py` (canlı: rastgele sırayla söyletir; `--wav`: statik), CSV,
  sınıf başına doğruluk, karışıklık matrisi; `tools/demo.py` (canlı demo).
- Aşama 7 belgeleri ✓ (2026-12-18): `README.md` (model, demo, test, protokol, sorun giderme), `docs/rapor.md`
  (taslak, `…` yerleri ölçümlerle dolacak; çekim listesi dahil). Kalan her şey donanımda ve EI'de, kullanıcıda.
- Yedek mod ✓ (2026-12-30): kullanıcının elindeki modül MAX9814 değil, LM393'lü dijital ses sensörüymüş; MAX9814
  sipariş edilecek. `demo.py` ve `eval_device.py` `--mic [--device N]`: kulaklık/PC mikrofonu dinler, pencereyi
  `demo.mic_capture` keser, kart `W` çerçevesiyle sınıflandırır (firmware değişmedi). Veri aynı mikrofonla
  (`record.py --device N` → `data/raw`). README "Yedek mod". Kart: "STM32F401/411 V1204" (WeAct kopyası, pinler
  plana uyuyor); pin şeritleri lehimsiz, kristalin 25 MHz olduğu doğrulanmadı.
