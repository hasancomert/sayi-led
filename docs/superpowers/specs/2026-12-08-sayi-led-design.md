# Sayı-LED: söylenen Türkçe sayıyı 4 LED'de gösteren STM32 (aşama 0 planı)

Tarih: 2026-12-08, güncelleme 2026-12-13 · Teslim: ~2026-12-18 · Durum: **onaylandı** (2026-12-13: elindeki STM32 ve
PC mikrofonuyla, A seçeneği)

Gereksinimlerin tamamı senin şartnamende; onaydan sonra aynen `CLAUDE.md` olarak repoya girer. Bu belge aşama 0'ın
çıktısıdır: değişen koşullara göre kararlar, proje ağacı, takvim ve riskler.

## 1. Koşullar

- Teslime 5 gün var (2026-12-13'te). Teslim edilecekler: çalışan demo, demo videosu, kısa rapor.
- MAX9814 elde değil ve ne zaman geleceği belli değil. XIAO ESP32S3 gibi kart değişikliği düşünülmedi; değişiklik olursa
  kullanıcı söyleyecek.
- Kart F401 ya da F411 (ikisi için de derleme yapılacak).
- Bu oturum bulutta çalışıyor: derleme ve PC testleri burada, yükleme ve seri port senin Windows'unda.

## 2. Karar: ses girişi

| Seçenek | Durum |
|---|---|
| **A. PC mikrofonu → USB → kart (önerim)** | Dizüstünün mikrofonu sesi alır. PC'deki araç sesi algılar (tetik + ön tampon) ve 1 sn'lik pencereyi USB CDC'den karta gönderir. MFCC ve sinir ağı tamamen kartta çalışır, sonuç LED'lerde görünür. Eğitim verisi de aynı mikrofonla toplanır, yani demo ile veri aynı ses zincirinden geçer. |
| B. Mikrofonu beklemek | Mikrofon gelince yapılacaklar (ADC/DMA, karttan veri, eğitim, entegrasyon) 1–2 güne sığmaz. |
| C. Şartnamedeki yedek (PC sınıflandırır) | Model kartta çalışmaz; ödevin özü kaybolur. |

Kullanım akışı şartnamedeki gibi kalır: karttaki butona bas, PC13 yanar, konuş, LED'ler sayıyı gösterir. Buton olayı USB'den
PC'ye gider ve PC dinlemeye başlar. Raporda açıkça yazılır: "Mikrofon modülü yetişmediği için ses PC mikrofonundan USB ile
karta gönderiliyor; tanıma tamamen kartta." Hocana şimdiden sorman iyi olur.

Mikrofon gelirse kart pencereyi USB yerine kendi ADC'sinden alır (pencere biçimi aynı). Ancak model PC mikrofonuyla eğitildiği
için MAX9814 zincirinde doğruluk düşebilir ve karttan ek veri gerekebilir. Bu ancak mikrofon ilk gün gelirse mümkün; gelmezse
rapora "sonraki adım" olarak yazılır. Önceki plandaki ADC/DMA tasarımı (yazmaç düzeyinde TIM2 → ADC1 → DMA2, C'de tetik) o
zaman kullanılır.

## 3. Araç zinciri (değişmedi)

PlatformIO + Arduino çerçevesi (STM32duino) + Edge Impulse "Arduino library". İki ortam:

- `f401`: `board = blackpill_f401cc` (CCU6 varsayımıyla 64 KB RAM)
- `f411`: `board = blackpill_f411ce` (128 KB RAM; macrousb README'sinde de böyle)

Ortak ayarlar: `platform = ststm32@20.0.0`, `framework = arduino`, `upload_protocol = dfu`,
`-D PIO_FRAMEWORK_ARDUINO_ENABLE_CDC`. Bu kurulum forum projendeki LoRa modem firmware'inde aynı kartla zaten çalışıyor.
F411'in varsa demoda onu kullan: RAM riski kalkar.

PC araçları Windows'ta, kökteki `.venv`'de çalışır: `numpy`, `scipy` (örnekleme hızı dönüşümü), `sounddevice` (mikrofon ve
dinletme), `pyserial`. Telefon kayıtları (m4a, opus) için `ffmpeg` gerekir.

## 4. Proje ağacı

```
sayi-led/
├── CLAUDE.md                  # şartname (senin metnin) + kararlar + durum
├── README.md                  # aşama 7
├── .gitignore                 # .pio/, .venv/, __pycache__/, data/ (data/README.md hariç)
├── firmware/                  # PlatformIO projesi (env:f401, env:f411)
│   ├── platformio.ini
│   ├── src/
│   │   ├── config.h           # güven eşiği, zaman aşımları vb.
│   │   ├── main.cpp           # buton, LED, USB'den pencere alma, sınıflandırma, sonuç
│   │   └── frame.cpp/.h       # çerçeve: A5 5A | tür | uzunluk (u32 LE) | veri | CRC32 (zlib ile aynı)
│   └── lib/<proje>_inferencing/   # EI Arduino library (aşama 5)
├── tools/
│   ├── requirements.txt
│   ├── audio.py               # ortak: mikrofon, tetik + ön tampon, 1 sn pencere, WAV, ayarlar
│   ├── link.py                # ortak: seri port + çerçeve
│   ├── record.py              # aşama 2': PC mikrofonuyla etiketli kayıt
│   ├── prepare_dataset.py     # aşama 3: telefon kayıtları → kelimelere böl → etiketle → 1 sn, 16 kHz
│   ├── demo.py                # aşama 5: buton ya da Enter → dinle → karta gönder → sonucu yaz
│   ├── eval_device.py         # aşama 6
│   └── tests/                 # pytest
├── data/                      # git'e girmez; yalnızca data/README.md
│   ├── raw/<etiket>/          # record.py çıktısı
│   ├── phone/                 # arkadaşlarından gelen ham dosyalar
│   └── processed/<etiket>/    # EI'ye yüklenecek WAV'lar
└── docs/
    ├── superpowers/specs/2026-12-08-sayi-led-design.md   # bu belge
    ├── superpowers/plans/     # uygulama planı
    ├── edge-impulse.md        # aşama 4
    └── rapor.md               # aşama 7 (çekim listesi dahil)
```

## 5. Tasarım kararları

1. **Tek ön işleme yolu.** `record.py`, `prepare_dataset.py` ve `demo.py` pencereyi aynı fonksiyonla keser: 10 ms'lik
   çerçeveler; ilk ~300 ms tetik kapalı (gürültü tabanı ölçülür); enerji gürültü tabanının k katını art arda birkaç çerçeve
   aşınca tetik; pencere tetikten ~120 ms önce başlar ve 1 sn sürer; 3 sn içinde ses yoksa iptal. Sonra pencere ortalaması
   çıkarılır, int16 olarak kalır. Kart aldığı pencereye bir şey yapmaz, doğrudan EI'ye verir. Böylece eğitim verisi ile canlı
   demo aynı yoldan geçer. Sayılar `tools/audio.py`'nin başında tek yerde.
2. **Dosya adı = etiket.** EI etiketi dosya adının başından `^[a-zA-Z0-9\s-_]+` kuralıyla çıkarır (`idle.01` → `idle`) [2].
   Biçim: `<etiket>.<konuşmacı>_<zaman>.wav`. Konuşmacı adı noktadan sonra olduğu için etikete karışmaz, ama EI'de
   konuşmacıya göre test ayırmayı mümkün kılar (bir arkadaşının verisi test kümesi olursa "yeni bir sese karşı doğruluk"
   ölçülür).
3. **Telefon kayıtlarında sırayla etiketleme.** Arkadaşların "sıfırdan on beşe" sayar. `prepare_dataset.py` kaydı kelimelere
   böler ve etiketleri sırayla verir. Kelime sayısı 16'nın katı çıkmayan dosya (bölme hatası) işaretlenir ve atlanır;
   sonrasındaki bütün etiketler kaymasın diye.
4. **Kalite denetimi.** Kırpılma, çok sessiz kayıt, kelimenin pencere sonunda kesilmesi ve pencere sonunda bir sonraki
   kelimenin başlaması işaretlenir. `record.py`'de dinletme açılıp kapatılabilir.
5. **`noise` ve `unknown`.** `noise`: oda sesi (tetiksiz sabit pencereler), kartı tetikleyen sesler (alkış, kapı) ve EI'nin
   hazır gürültü verisi [3]. `unknown`: başka Türkçe kelimeler; "onur", "bira", "ikiz", "beşik", "altın", "yedek", "sekme",
   "dokunmak" gibi sayılara benzeyenler bilerek eklenir ki model bunları reddetmeyi öğrensin. EI'nin hazır `unknown` verisi
   İngilizce Speech Commands kelimelerinden [3]; "on" gibi kelimeler içerdiği için kullanılmaz ya da ayıklanır.
6. **Etiketten sayıya.** Tablo açılışta EI'nin kategori listesinden kurulur; sınıf indeksine güvenilmez.
7. **LED'ler** tek bir yazmaç yazımıyla (`GPIOB->BSRR`) dördü aynı anda değişir.
8. **Statik test, yeniden derlemeden.** `demo.py --wav <dosya>` EI'nin test kümesinden bir WAV'ı karta gönderir; kartın sonucu
   Studio'nun o örnek için verdiği sonuçla aynı olmalı. Kartta MFCC ve modelin doğru çalıştığını mikrofondan bağımsız
   gösterir.
9. **EI kütüphanesi kart tarafına iki yoldan gelir:** (a) zip'i açıp `firmware/lib/` altına koyar, commit'leyip push'larsın;
   (b) istersen EI'de bir API anahtarı oluşturursun, anahtarı güvenli formdan girersin (sohbete değil), kütüphaneyi her
   eğitimden sonra ben indiririm. (b) gün 2'deki yeniden eğitim turlarını hızlandırır.

## 6. Takvim

**Gün 1 (13 Aralık)**
- Ben: repo; aşama 1 (firmware iskeleti: USB CDC, buton ile 0–15 sayaç, LED'ler, "merhaba"; F401 + F411); aşama 2'
  (`record.py`) ve aşama 3 (`prepare_dataset.py`, testleriyle); aşama 4 (`docs/edge-impulse.md`).
- Sen: PlatformIO ve DFU sürücüsü (Zadig); iskeleti yükleyip test etme; arkadaşlarına kayıt mesajı; EI hesabı ve özel
  proje; `record.py` hazır olunca kendi kayıtların (sınıf başına en az 30, yaklaşık 30 dk).

**Gün 2 (14 Aralık)**
- Sen: kayıtlar, arkadaşlarının dosyaları (`prepare_dataset.py`), EI'ye yükleme, ilk eğitim, Arduino kütüphanesi
  (int8 + EON).
- Ben: aşama 5'in kütüphanesiz kısmı (USB'den pencere alma, çerçeve, `demo.py`); kütüphane gelince derleme sorunları.

**Gün 3 (15 Aralık)**
- Ben: aşama 5: EI kütüphanesi + sınıflandırma + LED; statik test; RAM/flash raporu.
- Sen: canlı deneme; karışıklık matrisine göre zayıf sınıflara ek kayıt; yeniden eğitim.

**Gün 4 (16 Aralık)**
- Aşama 6 (`eval_device.py`: rastgele sayı söyletir, CSV, sınıf başına doğruluk, karışıklık matrisi).
- Mikrofon gelmiş ve vakit kalmışsa: kart kendi mikrofonundan dinler (bonus).

**Gün 5 (17 Aralık)**
- Aşama 7 (README, `docs/rapor.md`, çekim listesi) ve video. 18 Aralık yedek gün.

Her aşama ayrı commit'lenir ve sonunda nasıl test edeceğini yazarım. Süreç önerim: sen test ederken ben bir sonraki aşamaya
geçerim, beklemem.

## 7. Riskler

**R1. Süre (en büyük risk).** Gerekirse kesilecekler, sırayla: mikrofon entegrasyonu → `eval_device.py` otomasyonu (test
elle de yapılır) → ek veri kaynakları. Kesilmeyecekler: çalışan demo, video, rapor.

**R2. Veri miktarı.** EI iyi bir KWS modeli için sınıf başına en az 10 dakika öneriyor [1]; bu 16 sayı için ~9600 kayıt
demek. Bizim hedefimiz sınıf başına 50–100 kayıt: senin kayıtların ve arkadaşlarınınki. Buton ile tetiklenen, hizalı pencere
işi kolaylaştırır ve EI'nin veri çoğaltması (gürültü ekleme, zaman/frekans maskeleme, zaman eğme) [1] açık olacak. Kaydı
olan konuşmacılarda demo için makul olur diye tahmin ediyorum; hocanın sesinde ne olacağını ölçmeden bilemem.

**R3. EI kütüphanesinin PlatformIO + STM32duino ile derlenmesi.** Arduino IDE için paketleniyor; PlatformIO'da bayrak ya da
klasör ayarı gerekebilir, emin değilim. Önlem: gün 1 akşamı kötü bile olsa ilk model kütüphanesini bana ulaştır, sorunu
erkenden çözeyim.

**R4. Windows'ta DFU.** Zadig ile WinUSB sürücüsü gerekebilir (forum projesinde de "denenmedi" notu var). Gün 1 sabahı
denenmeli.

**R5. RAM (yalnızca F401CC'de).** 32 KB pencere + EI (MFCC + model) + USB + yığın 64 KB'ye sığmalı. EI Studio modelin tepe
RAM kullanımını tahmin ediyor [1]. Ücretsiz planda EON Compiler var ama "RAM Optimized" modu yok [4]. PlatformIO'nun
yazdığı RAM yalnızca statik bellek; EI'nin DSP'si, bildiğim kadarıyla, çalışma anında heap kullanıyor. Bu yüzden ölçüm
çalışma anında yapılır. F411'de bu risk yok.

**R6. "on" / "on X" / "X" karışması.** Ön tampon "on"un kaçmaması için var. Konuşmacılar "on üç"ü duraksamadan söylemeli.
Karışıklık matrisine Studio'da ve cihazda bakılır.

**R7. Pencere süresi.** İki kelimeli sayıların süresi aşama 3'te ölçülür. 1 sn'ye sığmayanlar çoksa önce "normal hızda söyle"
talimatı, sonra 1,2 sn'lik pencere (F411'de sorun değil, F401CC'de RAM'e bakılır).

**R8. Kişisel veri.** Arkadaşlarının sesi kişisel veri: neye kullanılacağını söyleyip izin al. `data/` git'e girmez, EI
projesi özel olur (ücretsiz planda 3 özel proje var [4]).

## Kaynaklar

1. Edge Impulse Docs, Keyword spotting ("Responding to your voice"):
   https://docs.edgeimpulse.com/tutorials/end-to-end/keyword-spotting
2. Edge Impulse Docs, Studio uploader ("Label your data"):
   https://docs.edgeimpulse.com/studio/projects/data-acquisition/dataset/uploader
3. Edge Impulse Docs, Keyword spotting dataset: https://docs.edgeimpulse.com/datasets/audio/keyword-spotting
4. Edge Impulse, Pricing (2026-12-08'de okundu): https://edgeimpulse.com/pricing
5. Kendi repoların: `council-forum/firmware/platformio.ini` (aynı kart, DFU, USB CDC), `macrousb/README.md` (F411CEU6:
   512 KB / 128 KB).
