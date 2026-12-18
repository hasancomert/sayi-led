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
