# Sayı-LED

Mikrofona söylenen Türkçe sayıyı (sıfır…on beş) STM32 Black Pill'in üzerinde çalışan küçük bir modelle (Edge Impulse,
MFCC + sinir ağı) tanır ve 4 LED'de binary gösterir ("on üç" → 1101). Şartname ve kararlar `CLAUDE.md`'de, rapor
`docs/rapor.md`'de.

Akış: karttaki butona bas → kart 300 ms ortam gürültüsünü ölçer, PC13 LED'i yanar → konuş → kart sesin başladığı anı
bulur, 120 ms öncesinden başlayan 1 sn'lik pencereyi keser → model → sayı LED'lerde. Anlamazsa (gürültü, sayı olmayan
kelime ya da düşük güven) LED'ler aynı kalır, PC13 üç kez hızlı yanıp söner.

## Bağlantılar

```
MAX9814              Black Pill
  VDD  ──────────────  3V3          (5 V'a değil: çıkış 1,25 V civarında kalsın, ADC 3,3 V'a kadar ölçer)
  GND  ──────────────  G
  OUT  ──────────────  A1 (PA1)
  Gain ──────────────  G            kazanç 50 dB  (3V3'e: 40 dB, boş: 60 dB)
  AR   (boş)

  B6 ──[330 Ω]──►|── G      bit0, en sağdaki LED
  B7 ──[330 Ω]──►|── G      bit1
  B8 ──[330 Ω]──►|── G      bit2
  B9 ──[330 Ω]──►|── G      bit3, en soldaki LED
```

- LED'in uzun bacağı (anot) dirence, kısa bacağı (düz kenar, katot) G'ye.
- Buton kartın üstündeki KEY (PA0), durum LED'i kartın C13 LED'i: ek kablo yok.
- İsteğe bağlı: OUT ile A1 arasına 1 kΩ, A1 ile G arasına 22 nF (≈7 kHz alçak geçiren; örtüşmeye karşı).
- Kazanç ve AR ayarları Adafruit'in MAX9814 sayfasından:
  https://learn.adafruit.com/adafruit-agc-electret-microphone-amplifier-max9814/overview

## Kurulum (Windows, PowerShell, `C:\projeler\sayi-led`)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r tools\requirements.txt
python -m venv firmware\.venv
firmware\.venv\Scripts\python -m pip install platformio
```

Telefon kayıtları için ffmpeg: `winget install -e --id Gyan.FFmpeg` (sonra yeni bir PowerShell aç).

## Yükleme (USB DFU)

1. Kartı USB'ye tak. BOOT0'a basılı tut, NRST'ye bas ve bırak, sonra BOOT0'ı bırak: kart "STM32 BOOTLOADER" olur.
2. Derle ve yükle (çipin F411 ise `-e f411`; bilmiyorsan `f401` iki kartta da çalışır):

   ```powershell
   firmware\.venv\Scripts\pio run -d firmware -e f401 -t upload
   ```

3. `dfu-util` aygıtı bulamazsa: Zadig → Options → List All Devices → "STM32 BOOTLOADER" → WinUSB → Install Driver, sonra
   2. adımı tekrarla.
4. NRST'ye bas. Açılışta LED'ler sırayla bit0, bit1, bit2, bit3 (sağdan sola), sonra dördü birden yanar ve söner: sıra
   farklıysa B6…B9 kablolarını düzelt.

## Kullanım

```powershell
python tools\link.py --list                    # portlar; kartı takıp çıkarınca beliren port onun (ör. COM5)
python tools\link.py --port COM5               # bilgi: çip (cip:), RAM (mem:), model (model:)
python tools\link.py --port COM5 level         # mikrofon seviyesi, Ctrl+C ile çık
```

`cip:` satırı çipi söyler: `F401xB/C` 64 KB RAM, `F401xD/E` 96 KB, `F411xC/E` 128 KB (F411 ise `-e f411` ile yükle).
Seviyede konuşurken `tepe` kabaca 3000–25000 arası iyi; sessizken `dc` 1,2–1,3 V civarı olmalı. `KIRPILMA` görürsen uzaklaş ya
da Gain'i 3V3'e al (40 dB); konuşurken `tepe` 2000'in altındaysa Gain'i boş bırak (60 dB).

### Veri toplama (kartın mikrofonu, asıl veri)

Pencereyi kart keser: eğitim verisi ve demo aynı C kodundan geçer. Kayıtlar `data\board\<etiket>\`'e.

```powershell
python tools\record.py --port COM5 --speaker "Hasan"                  # 16 sayı × 30, karışık sırayla
python tools\record.py --port COM5 --speaker "Hasan" --unknown        # sayı olmayan kelimeler
python tools\record.py --port COM5 --speaker "Hasan" --labels noise   # alkış, vurma, öksürük
python tools\record.py --port COM5 --speaker "Hasan" --noise 120      # 120 × 1 sn tetiksiz oda sesi
python tools\record.py --port COM5 --speaker "Veli" --out data\test   # test kümesi: eğitimde olmayan bir kişi
python tools\prepare_dataset.py report                                # etiket × konuşmacı sayıları
```

- "● konuş" yazınca (kartta PC13 yanınca) söyle. Her kayıt PC'de dinletilir; Enter kaydeder, `t` tekrar, `a` atla,
  `q` çık. Yarıda kalırsa aynı komut kaldığı yerden sürer. `--no-play` dinletmeyi kapatır.
- Mikrofona 20–40 cm, normal sesle. Konuşmacılar "on üç"ü duraksamadan söylesin.
- PC mikrofonu ve telefon kayıtları ek veri: `record.py` `--port`'suz, `prepare_dataset.py split` (bkz.
  `docs\edge-impulse.md`).

## Model (Edge Impulse)

Studio adımları `docs\edge-impulse.md`'de. Sonunda Deployment → **Arduino library**, **Quantized (int8)** + **EON
Compiler** → Build: bir zip iner.

```powershell
python tools\add_model.py $HOME\Downloads\ei-sayi_led-arduino-1.0.0.zip   # zip'in adı sende farklı olabilir
firmware\.venv\Scripts\pio run -d firmware -e f401 -t upload               # önce DFU modu (Yükleme, 1. adım)
python tools\link.py --port COM5
```

- `add_model.py` kütüphaneyi `firmware\lib\<proje>_inferencing\`'e açar, önceki modeli siler ve `firmware\src\model.h`'yi
  yazar. Firmware modeli bu dosyadan bulur. Dosya yokken model olmadan derlenir; kayıt yine çalışır.
- Rapor için derleme çıktısının sonundaki `RAM:` ve `Flash:` satırlarını not et.
- `link.py` çıktısında `model: sayi_led, 18 etiket, esik 0.60` gibi bir satır görünmeli.
- İlk sınıflandırmadan sonra (demo ya da test) `mem:` satırı gerçek RAM kullanımını yazar:
  - `statik`: değişkenler (33 KB'si ses halkası);
  - `heap`: Edge Impulse'ın MFCC ve model tamponları;
  - `yigin`: yığının en derin noktası;
  - `bos`: hiç dokunulmamış RAM. 2 KB'nin altına düşerse RAM sınırdadır.
- Model değişince (yeniden eğitim) aynı üç komutu çalıştır.

## Demo

```powershell
python tools\demo.py --port COM5
```

Enter'a ya da karttaki butona bas. Ekranda `● konuş` yazınca (PC13 yanınca) sayıyı söyle. Örnek çıktı (süreler
örnek):

```
→ 13 (on üç)  LED 1101  güven 0.91  | on 0.05 | uc 0.02 | MFCC 210 ms + NN 12 ms
→ LED değişmedi: unknown 0.84  | on 0.10 | bir 0.03 | MFCC 210 ms + NN 12 ms
```

- Kart PC'siz de çalışır: USB'yi şarj aletine ya da powerbank'e tak, butona bas, konuş. PC'de port açık değilken kart
  seri porta yazmaya çalışmaz, beklemez.
- `--save data\demo` duyulan pencereleri de kaydeder. Dosya adı tahmin edilen etiketi taşır, gerçek etiketi değil;
  yalnızca dinlemek için.

## Cihaz testi

```powershell
python tools\eval_device.py --port COM5 --speaker "Hasan"                              # 16 sayı × 3, karışık sıra
python tools\eval_device.py --port COM5 --speaker "Ali" --count 2 --labels on,on_bir,bir,unknown,noise
python tools\eval_device.py --port COM5 --wav data\test                                # WAV'ları karta gönderir
```

- Canlı test her denemeyi `data\eval\<etiket>\`'e kaydeder. Bunlar etiketli yeni veridir.
- Sonunda bir özet yazar:
  - genel doğruluk ve sınıf başına doğruluk;
  - LED'de doğru sonuç (noise ya da unknown'da LED'in değişmemesi doğrudur);
  - eşik altı sayısı (sayı tahmin edildi ama güven 0,6'nın altında kaldı);
  - en sık karışan çiftler ve karışıklık matrisi;
  - ortalama MFCC ve NN süresi.
- Satırlar `data\eval\canli-<zaman>.csv`'ye yazılır. Excel Türkçe karakterleri doğru açar.
- Statik test (`--wav`) mikrofonu ve tetiği atlar, yalnızca modelin kendisini ölçer. Canlı testle aradaki fark
  mikrofondan ve tetikten gelir.
- Rapor için en az 3 kişiyle canlı test yap; içlerinden biri eğitim verisinde olmasın.

## Yedek mod: kulaklık mikrofonu

MAX9814 gelmezse ya da kartın ses yakalaması çalışmazsa: ses kulaklığın (ya da laptopun) mikrofonundan gelir.
Pencereyi PC keser (kartla aynı tetik kuralı, `tools/audio.py`), USB'den karta yollar. MFCC + model yine kartta, sonuç
yine kartın LED'lerinde. Firmware aynı. Raporda ses kaynağını açıkça yaz.

1. Kulaklığı tak. Kablolu (3,5 mm ya da USB) tercih et: Bluetooth'ta mikrofon açılınca ses genelde görüşme moduna
   geçer, kalite düşer. Mikrofonun numarasını bul:

   ```powershell
   python tools\record.py --list-devices
   ```

   Girişi olan (`in` sayısı 0'dan büyük), adında Headset/Kulaklık/Mikrofon geçen satır. Aynı mikrofon birkaç kez
   görünür (MME, WASAPI…): önce MME'dekini dene, açılmazsa diğerini. Kulaklık Windows'ta varsayılan mikrofonsa
   `--device` gerekmez. Aşağıda numara 3 varsayıldı.
2. Veri **aynı kulaklıkla** (model hangi mikrofonu duyarak eğitildiyse onda iyi çalışır). Komutlar "Veri toplama"daki
   gibi, `--port` yerine `--device 3`; kayıtlar `data\raw`'a gider, EI'ye `data\raw` yüklenir (docs/edge-impulse.md,
   2. adım):

   ```powershell
   python tools\record.py --speaker "Hasan" --device 3
   python tools\record.py --speaker "Hasan" --device 3 --unknown
   python tools\record.py --speaker "Hasan" --device 3 --labels noise
   python tools\record.py --speaker "Hasan" --device 3 --noise 120
   python tools\record.py --speaker "Veli" --device 3 --out data\test    # test kümesi: eğitimde olmayan bir kişi
   ```

3. Model kurulumu aynı ("Model (Edge Impulse)"). Test ve demo `--mic` ile:

   ```powershell
   python tools\eval_device.py --port COM5 --speaker "Veli" --mic --device 3   # sonuçlar data\eval_pc\
   python tools\demo.py --port COM5 --mic --device 3
   ```

- Enter'a bas, `● konuş` görününce söyle. **Karttaki butona basma:** buton kartın kendi mikrofon girişini (A1) dinletir.
- `uyarı: kırpılma` görürsen Windows'un ses ayarlarında mikrofonun giriş düzeyini düşür, `uyarı: çok sessiz` görürsen
  yükselt ya da mikrofona yaklaş.
- Kayıtta Windows'un "gürültü engelleme" gibi ses geliştirmeleri açıksa veri toplarken ve demoda aynı kalsın.

## Seri protokol (kısa)

**PC → kart:** tek harflik komutlar:
- `R`: dinle, pencereyi gönder;
- `L`: dinle ve sınıflandır;
- `N`: tetiksiz 1 sn kayıt;
- `S`: seviye satırları;
- `X`: dur;
- `I`: bilgi.

PC karta bir `W` çerçevesi (1 sn'lik pencere) de gönderebilir; kart onu sınıflandırır.

**Kart → PC:** metin satırları (`GO`, `TIMEOUT`, `RES ...`, `ERR ...`, `mem: ...`) ve `W` çerçevesi.

Çerçeve biçimi: `A5 5A | tür | uzunluk (u16) | veri | CRC32`. Ayrıntılar `tools\link.py` ve `docs\rapor.md`'de.

## Sorun giderme

| Belirti | Neden ve çözüm |
|---|---|
| `dfu-util: No DFU capable USB device available` | Kart DFU modunda değil (Yükleme, 1. adım) ya da sürücü yok (Zadig, 3. adım). |
| `COM5 açılamadı` | Yanlış port, ya da portu başka bir program tutuyor (Arduino seri monitörü, ikinci bir araç). `link.py --list` ile bak. |
| `kart yanıt vermiyor` | Firmware yüklü değil, kart DFU modunda kalmış (NRST'ye bas) ya da port yanlış. |
| Hep `ses gelmedi` | Ses eşiği aşmıyor. `level` ile bak; mikrofona yaklaş ya da Gain'i boş bırak (60 dB). |
| Konuşmadan tetikleniyor | Kart gürültü tabanını butondan sonraki ilk 0,3 sn'de ölçer: o sırada sessiz kal. Fandan ve klavyeden uzaklaş. |
| `KIRPILMA` | Mikrofona çok yakınsın ya da kazanç yüksek. Uzaklaş ya da Gain'i 3V3'e al (40 dB). |
| `çerçeve bozuk (CRC)` sık görünüyor | USB'de veri kaybı; araç öğeyi tekrarlar. Kart, PC 50 ms gecikirse veriyi atar (`platformio.ini`, `USB_CDC_TRANSMIT_TIMEOUT`). Çok sıksa bana yaz. |
| `ERR mesgul` | Kart başka bir işte (ör. butonla başlamış bir dinleme). 3 sn bekle, tekrar dene. |
| `ERR halka tasti`, `ERR pencere ezildi` | Kart geride kaldı. Beklenen bir durum değil; tekrar dene, sürerse bana yaz. |
| `Kartta kullanılabilir model yok` | `add_model.py` çalıştır, sonra derle ve yükle. Satırda `kullanilamaz` geçiyorsa EI'de pencere 1000 ms ya da frekans 16000 Hz değil. |
| Derlemede `region RAM overflowed` | Model F401CC'ye sığmadı. Çip F411 ise `-e f411` ile derle; değilse EI'de daha küçük bir model dene (rapor, Sınırlar). |
| LED sırası yanlış | B6…B9 kablolarını açılış testine göre düzelt (bit0 en sağda). |
| LED'ler değişmiyor, PC13 üç kez yanıp sönüyor | Model emin değil (güven < 0,6) ya da sesi noise/unknown saydı. `demo.py`'de ilk 3 tahmine bak. |
