# Sayı-LED, 2. gün uygulama planı (mikrofon geldi)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kart MAX9814'ten 16 kHz dinler, tetik + ön tamponla 1 sn'lik pencereyi kendisi keser; aynı pencere hem
eğitim verisi olarak PC'ye gider (`record.py --port`) hem de kartta Edge Impulse modeline verilir, sonuç LED'lerde.

**Architecture:** Şartnamenin aşama 2'si: pencereyi kart keser, PC yalnızca kaydeder. Böylece eğitim ve çıkarım
penceresi aynı C kodundan geçer. Tetik ve çerçeve kodu saf C (`trigger.c`, `frame.c`): bilgisayarda gcc ile derlenip
Python'daki `audio.find_onset`/`window` ve `zlib.crc32` ile birebir karşılaştırılır. Yakalama yazmaç düzeyinde
TIM2 TRGO (16 kHz) → ADC1 (PA1) → DMA2 Stream0 dairesel tampon (103 çerçeve). EI kütüphanesi `firmware/lib/` altına
gelince `__has_include` ile kendiliğinden derlenir; yokken firmware yine çalışır (kayıt modu).

**Tech Stack:** PlatformIO (`ststm32@20.0.0`, STM32duino), C/C++; Python (numpy, pyserial, pytest; testte gcc + ctypes).

**Spec:** `CLAUDE.md` (şartname: Mimari 2–6, aşama 2/5/6/7) ve `docs/superpowers/specs/2026-12-08-sayi-led-design.md`.

## Global Constraints

- Gün 1'in kısıtları geçerli (etiketler, 16 kHz, 160 örneklik çerçeve, ön tampon 12, ilk 30 çerçeve tetik kapalı,
  300 çerçevede zaman aşımı, dosya adı `<etiket>.<konuşmacı>_<...>.wav`, `data/` git'e girmez).
- Firmware sayıları tek yerde: `firmware/src/config.h`; tetik sayıları `tools/audio.py` ile aynı (test denetler).
- Ön işleme: `c = (adc − 2048) · 16` (12 bit → int16, kayıpsız), sonra pencere ortalaması (yarım çifte yuvarlama,
  Python `round` gibi) çıkarılır, int16'ya kırpılır.
- Çıkış (şartname 5): en olası sınıf sayı ve güven ≥ 0,6 → LED'lere binary; değilse LED'ler aynı kalır, PC13 hızlı
  yanıp söner; seri porta ilk 3 sınıf. Etiket → sayı tablosu adla kurulur, indekse güvenilmez.
- Kayıt butonla (ya da PC komutuyla) tetiklenir; sürekli dinleme yok.
- newlib-nano: `printf`'te `%f` yok, güven tamsayıyla yazılır.

## Protokol

- Çerçeve (iki yön): `A5 5A | tür (1) | uzunluk (u16 LE) | veri | CRC32 (u32 LE, zlib ile aynı; tür+uzunluk+veri
  üstünden)`. Tek tür `W`: 16 000 × int16 LE pencere.
- PC → kart: `R` dinle ve pencereyi gönder; `L` dinle, gönder, sınıflandır; `N` tetiksiz 1 sn; `S` seviye satırları;
  `X` dur (yanıt `OK`); `I` bilgi (son satır `model: ...`); `W` çerçevesi: bu pencereyi sınıflandır.
- Kart → PC satırları: `merhaba: ...`, `cip: ...`, `model: ...`, `GO` (tetik kuruldu, konuş), `TIMEOUT`,
  `RES <etiket> <güven> <sayı> | <2.> <güven> | <3.> <güven> | dsp <ms> nn <ms>` (sayı −1 = gösterilmedi),
  `mem: ...`, `seviye rms=<n> tepe=<n> dc=<n>[ KIRPILMA]`, `ERR <metin>`, `OK`.
- Sıra: `R`: GO → W (ya da TIMEOUT). `L` ve buton: GO → W (PC bağlıysa) → RES/ERR. `N`: W. `W` çerçevesi: RES/ERR.

## Review Focus

1. Kartla PC aynı tetik kararını vermeli: zaman aşımı sınırında başlayan kelime, eşiğe çok yakın enerji, tam sessizlik
   (Task 1 parite testleri, rastgele sinyallerle).
2. Bozuk ya da yarım çerçeve (USB'de kopma) → PC "çerçeve bozuk" deyip öğeyi tekrarlatmalı, karta yollanan bozuk
   çerçevenin verisi komut sanılmamalı (Task 1 C ayrıştırıcı testi, Task 3 link testi).
3. Kart meşgulken gelen komut ya da pencere → `ERR meşgul`, durum bozulmamalı (Task 2 kodu, Task 3 testi).
4. Kayıt sırasında karttaki butona basılması → eski GO/W PC'nin yeni kaydına karışmamalı: her komuttan önce giriş
   tamponu boşaltılır (Task 3 testi).
5. EI kütüphanesi yokken firmware derlenmeli ve kayıt modu çalışmalı; varken etiket adları tabloyla eşlenmeli
   (Task 2: kütüphanesiz ve sahte kütüphaneyle iki derleme).

---

### Task 1: Saf C tetik ve çerçeve + parite testleri

**Files:** Create `firmware/src/config.h`, `firmware/src/trigger.{h,c}`, `firmware/src/frame.{h,c}`,
`tools/tests/test_firmware_c.py`. Modify `tools/audio.py` (`frame_energy`).

**Interfaces (Produces):**
- `config.h`: `SAMPLE_RATE 16000`, `FRAME_LEN 160`, `WIN_FRAMES 100`, `PREROLL_FRAMES 12`, `BLANK_FRAMES 30`,
  `TIMEOUT_FRAMES 300`, `CONSEC_FRAMES 3`, `TRIG_K 8.0`, `MIN_RMS 100`, `NOISE_ALPHA 0.05`, `RING_FRAMES 103`,
  `CONF_MIN 0.6f`.
- `double frame_energy(const int16_t *x)`: `(n·Σx² − (Σx)²) / n²` tamsayıda, sonra double bölme.
- `trig_t`, `void trig_reset(trig_t *)`, `int trig_feed(trig_t *, double e)` → `TRIG_WAIT/GO/ONSET/TIMEOUT`
  (`GO` 30. çerçevede bir kez; `ONSET`'te `t->onset`).
- `void dc_remove(int16_t *w, int n)`.
- `uint32_t crc32_update(uint32_t crc, const uint8_t *p, size_t n)` (zlib: `crc32_update(0, ...)` = `zlib.crc32`).
- `frame_rx_t`, `frame_rx_init(rx, buf, cap)`, `int frame_rx_feed(rx, uint8_t c)` → `FR_NONE/BYTE/DONE/ERR`; `cap`'i
  aşan çerçeve sonuna kadar yutulur ve `FR_ERR` olur (verisi komut sanılmaz).

- [ ] Step 1: `audio.frame_energy` aynı tamsayı formülüne geçer (kararlar değişmez; mevcut 28 test geçmeli).
- [ ] Step 2: Testler (gcc yoksa atlanır): `config.h` sabitleri = `audio.py`; `frame_energy` birebir; akan tetik
  `find_onset` ile aynı (300 rastgele sinyal: gürültü, patlama, rampa, sessizlik, sınırda kelime, zaman aşımı) ve
  `GO` 30. çerçevede; `dc_remove` = `window`'un DC çıkarması (`.5` eşitlikleri dahil); CRC = `zlib.crc32`;
  ayrıştırıcı `link.encode` çıktısını alır, bozuk CRC'yi ve büyük çerçeveyi reddeder, ardından gelen komut baytını
  yine komut olarak verir.
- [ ] Step 3: Kodu yaz, testler geçsin.

### Task 2: Kart: yakalama, komutlar, sınıflandırma

**Files:** Create `firmware/src/capture.{h,cpp}`, `firmware/src/classify.{h,cpp}`. Rewrite `firmware/src/main.cpp`.

**Interfaces:**
- `capture.h`: `void cap_start()`, `void cap_stop()`, `uint32_t cap_frames()` (başlangıçtan beri tamamlanan
  çerçeve; NDTR yoklamasıyla, sarma sayılır), `const uint16_t *cap_frame(uint32_t f)`, `int16_t *cap_window(uint32_t
  start)` (halkayı `std::rotate` ile döndürür, int16'ya çevirir, `dc_remove`), `uint32_t cap_arr()`.
  TIM2 ARR = timer saati / 16000 − 1 (timer saati = 2 × PCLK1, APB1 bölücüsü 1 değilse); ADC1 kanal 1, EXTSEL 0110
  (TIM2_TRGO), yükselen kenar, DMA + DDS, 84 döngü örnekleme; DMA2 Stream0 kanal 0, 16 bit, dairesel.
- `classify.h`: `bool model_ready()`, `const char *model_name()`, `int model_labels()`, `bool classify(const int16_t
  *w, Result *r)` (`Result`: ilk 3 etiket/güven, `num` (−1 = gösterilmez), `dsp_ms`, `nn_ms`, `err`).
- `main.cpp`: komutlar ve sıralar Protokol bölümündeki gibi; buton (30 ms debounce) boşta `L` başlatır; açılışta
  LED testi (1-2-4-8-15, sonra sönük); `mem:` satırı (statik, heap = `sbrk(0) − &_end`, yığın boyaması).
- [ ] Step 1: `capture` + `main` (R/N/S/X/I, buton, LED testi); `pio run -e f401 -e f411` uyarısız.
- [ ] Step 2: `classify` (EI yokken `model: yok`, `L` pencereyi yine gönderir, `ERR model yok`).
- [ ] Step 3: Sahte EI kütüphanesiyle (scratchpad, commit'lenmez) derleme: etiket tablosu ve API derleniyor.

### Task 3: PC bağlantısı ve kartla kayıt

**Files:** Create `tools/link.py`, `tools/tests/test_link.py`. Modify `tools/record.py`, `tools/prepare_dataset.py`
(`report` `board` klasörünü de sayar), `tools/tests/test_record.py`.

**Interfaces:**
- `link.encode(kind: bytes, payload: bytes) -> bytes`; `link.parse_res(line) -> dict` (`label, conf, num, top,
  dsp, nn`); `class BoardError(Exception)`; `class Board(ser)`: `open(port) -> Board` (X → OK, I → `info` satırları),
  `read(timeout) -> str | (kind, payload) | None`, `send(cmd)`, `capture(cmd, on_go=None) -> (window | None, res |
  None)` (önce giriş tamponunu boşaltır), `classify(w) -> dict`, `stop()`. CLI: `--list`, `--port P` (bilgi),
  `--port P level` (çubuk).
- `record.py --port COMx`: kayıt kaynağı kart (`R`; `--noise` → `N`), varsayılan çıktı `data/board`.
- [ ] Step 1: Testler: sahte seri port; GO geri çağrısı, pencere, TIMEOUT, ERR, bozuk CRC, eski verinin atılması,
  `classify` baytları, `parse_res`; `record_items`/`record_noise` kartla.
- [ ] Step 2: Kod; bütün testler geçer. Commit + push: "Aşama 2: kart mikrofonu ...".

### Task 4: Demo ve cihaz testi

**Files:** Create `tools/demo.py`, `tools/eval_device.py`, `tools/tests/test_eval.py`.

- `demo.py --port P`: Enter → `L`; butonla başlayanlar da yazılır (okuyucu iş parçacığı).
- `eval_device.py --port P --speaker S [--count 3] [--labels ...]`: rastgele sırayla söyletir, `L`, pencereyi
  `data/eval/<etiket>/` altına, satırı `data/eval/<zaman>.csv`'ye yazar; `--wav YOL`: WAV'ları `W` ile gönderir.
  `summarize(rows) -> str`: genel ve sınıf başına doğruluk, karışıklık matrisi, en sık karışan çiftler, eşik altı
  sayısı, ortalama süreler.
- [ ] Step 1: `summarize` ve canlı akış testleri (sahte kart). Step 2: kod. Commit + push (aşama 5 ve 6).

### Task 5: Belgeler

**Files:** Create `README.md`, `docs/rapor.md` (çekim listesi dahil). Modify `docs/edge-impulse.md` (kart verisi
öncelikli), `data/README.md`, `CLAUDE.md` (Durum).
- [ ] README: bağlantı şeması, kurulum, yükleme, kullanım, sorun giderme. Rapor: mimari, ön işleme, tetik, veri,
  model, sonuçlar (boşluklu), sınırlar, kaynaklar. Commit + push (aşama 7).
