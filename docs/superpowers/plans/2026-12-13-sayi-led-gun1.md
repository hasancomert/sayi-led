# Sayı-LED, 1. gün uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kartın iskelet firmware'i (buton → 0–15 sayaç → 4 LED, USB CDC log) ile PC mikrofonundan ve telefon
kayıtlarından Edge Impulse'a hazır, etiketli 1 sn'lik WAV'lar üreten araçlar; EI kontrol listesi.

**Architecture:** Firmware PlatformIO + STM32duino, iki ortam (F401/F411). PC tarafında tek ortak modül
`tools/audio.py` pencereyi keser (tetik + ön tampon); `record.py` (PC mikrofonu) ve `prepare_dataset.py` (telefon
dosyaları) ikisi de onu kullanır, 5. aşamadaki `demo.py` de kullanacak. Tetik nedenseldir (her karar yalnızca o ana kadarki
örneklere bakar), bu yüzden canlı akışta ve dosyada aynı sonucu verir.

**Tech Stack:** PlatformIO (`ststm32@20.0.0`, Arduino), Python 3.10+ (numpy, sounddevice, pyserial; testte pytest),
ffmpeg.

**Spec:** `docs/superpowers/specs/2026-12-08-sayi-led-design.md` ve `CLAUDE.md` ("Aşama 0 kararları").

## Global Constraints

- Etiketler (ASCII, bu sırayla): `sifir bir iki uc dort bes alti yedi sekiz dokuz on on_bir on_iki on_uc on_dort on_bes`,
  ayrıca `noise`, `unknown`.
- Ses: 16 000 Hz, mono, int16; pencere 1 sn (16 000 örnek); çerçeve 10 ms (160 örnek); ön tampon 120 ms; tetik kapalı
  ilk 300 ms; 3 sn'de tetik yoksa zaman aşımı.
- Dosya adı `<etiket>.<konuşmacı>_<...>.wav`; konuşmacı küçük harf ASCII (`ç→c ğ→g ı→i İ→i ö→o ş→s ü→u`, gerisi atılır).
- Kod adları İngilizce, kullanıcıya görünen metinler Türkçe. Sayılar modülün başında sabit olarak, tek yerde.
- `data/` git'e girmez. Her aşama ayrı commit.
- Firmware: `platform = ststm32@20.0.0`, `framework = arduino`, `upload_protocol = dfu`,
  `-D PIO_FRAMEWORK_ARDUINO_ENABLE_CDC`; ortamlar `f401` → `blackpill_f401cc`, `f411` → `blackpill_f411ce`.
- LED bit0..bit3 → PB6..PB9 (aktif-yüksek); PC13 aktif-düşük; PA0 iç pull-up, aktif-düşük.

## Review Focus

1. Klavye tıkırtısı (Enter) ya da masaya vurma kaydın ilk 300 ms'sinde → tetiklememeli (Task 2 testi).
2. Tam sessizlik (sıfırlar) ya da çok düşük gürültü → gürültü tabanı 0 olsa da tetik olmamalı (Task 2 testi).
3. Türkçe karakterli ya da boşluklu konuşmacı adı ("Ayşe Nur") → `aysenur` (Task 2 testi).
4. Bir sayının bölünmesi ya da kaçması yüzünden 16'nın katı çıkmayan sayma kaydı → dosya bütünüyle atlanır, etiketler
   kaymaz (Task 4 testi).
5. Kelimeler arasında 3 sn'den uzun sessizlik olan telefon kaydı → aramayı bırakmamalı (Task 4 testi).
   Ayrıca: yarıda bırakılıp yeniden başlatılan `record.py` kaldığı yerden sürmeli (Task 3 testi). Mikrofonun 16 kHz
   açılamaması test edilemez; açık bir hata mesajı ve `--device` ile elle doğrulanır.

---

### Task 1: Firmware iskeleti (aşama 1)

**Files:**
- Create: `firmware/platformio.ini`, `firmware/src/main.cpp`

**Interfaces:**
- Produces: `void show(uint8_t n)` (main.cpp): `n`'in alt 4 bitini PB6..PB9'a tek `GPIOB->BSRR` yazımıyla yazar
  (`(0xFu << 22) | ((n & 0xFu) << 6)`). 5. aşamada sonuç gösterimi de bunu kullanır.

- [ ] **Step 1:** `platformio.ini`: `[env]` ortak ayarlar + `[env:f401]`, `[env:f411]`; `default_envs = f401`.
- [ ] **Step 2:** `main.cpp`: kurulumda LED'ler çıkış, sönük; PC13 çıkış, sönük (HIGH); PA0 `INPUT_PULLUP`. Döngüde:
  30 ms'lik debounce ile basma kenarında `count = (count + 1) & 15`, `show(count)`, PC13'ü 50 ms yak, CDC'ye
  `sayac=<n> (<4 bit>)` yaz. Port açıldığında (`Serial` false → true) bir kez
  `merhaba: sayi-led iskelet, <F401|F411>, SYSCLK=<SystemCoreClock> Hz` yaz (saat doğrulaması).
- [ ] **Step 3:** Derle: `pio run -d firmware -e f401` ve `-e f411`. Beklenen: ikisi de `SUCCESS`; RAM/flash satırları
  not edilir.
- [ ] **Step 4:** Commit: `Aşama 1: firmware iskeleti (buton, 4 LED sayaç, USB CDC)`.
- Donanım testi (kullanıcı, Windows): yükleme, `merhaba` satırı ve SYSCLK (F401'de 84 000 000 beklenir), basışta
  `sayac` ve LED'ler; LED sırası soldan sağa bit3…bit0; PC13 ve buton kutupları.

### Task 2: `tools/audio.py`: tetik, pencere, kalite denetimi, WAV, adlar

**Files:**
- Create: `tools/audio.py`, `tools/requirements.txt` (`numpy`, `sounddevice`, `pyserial`), `tools/tests/conftest.py`
  (`tools/`'u `sys.path`'e ekler), `tools/tests/test_audio.py`

**Interfaces:**
- Produces (sabitler): `SR=16000, WIN=16000, FRAME=160, PREROLL=12, BLANK=30, TIMEOUT=300, K=8.0, MIN_RMS=100,
  CONSEC=3, NOISE_ALPHA=0.05`; `LABELS` (16 sayı, yukarıdaki sırayla), `SPOKEN: dict[str, str]` (etiket → ekranda
  okunacak Türkçe metin; `noise`, `unknown` dahil), `UNKNOWN_WORDS: list[str]` (CLAUDE.md'deki 18 kelime + 8 sıradan
  kelime, şartnamedeki listeyle aynı).
- Produces (fonksiyonlar):
  - `frame_energy(x: np.ndarray) -> np.ndarray`: tam 10 ms çerçeve başına, çerçeve ortalaması çıkarılmış ortalama kare.
  - `find_onset(x: np.ndarray) -> int | None`: `x` arm anından başlar. Gürültü tabanı = ilk `BLANK` çerçevenin
    medyanı; çerçeve `BLANK` … `BLANK+TIMEOUT-1` arasında enerji `> max(K*taban, MIN_RMS**2)` olan art arda `CONSEC`
    çerçevenin ilkinin indeksi. Eşiği aşmayan çerçevede taban `(1-NOISE_ALPHA)*taban + NOISE_ALPHA*e` olur. Yoksa
    `None`.
  - `timed_out(x: np.ndarray) -> bool`: `len(x) >= (BLANK+TIMEOUT)*FRAME` ve `find_onset(x) is None`.
  - `window(x: np.ndarray, onset: int) -> np.ndarray | None`: `x[(onset-PREROLL)*FRAME :][:WIN]`, tamsayı ortalaması
    çıkarılmış, int16'ya kırpılmış; örnek yetmiyorsa `None`.
  - `listen(blocks: Iterable[np.ndarray]) -> np.ndarray | None`: blokları biriktirir, her blokta
    `find_onset`/`window`'u yeniden çağırır; pencere ya da zaman aşımında `None`.
  - `check(w: np.ndarray) -> list[str]`: `"kırpılma"` (|örnek| ≥ 32000 olan en az 5 örnek), `"çok sessiz"`
    (en yüksek çerçeve RMS'i < 2×`MIN_RMS`), `"sonda ses var"` (son 5 çerçevenin enerjisi en yüksek çerçevenin
    %10'undan fazla).
  - `word_ms(w: np.ndarray) -> int`: penceredeki kelimenin süresi (ms): ilk `PREROLL-2` çerçevenin medyanı taban
    alınarak, eşiği aşan ilk ve son çerçeve arası.
  - `speaker_id(name: str) -> str`, `wav_name(label: str, speaker: str, tag: str) -> str`
    (`f"{label}.{speaker}_{tag}.wav"`), `save_wav(path: Path, w: np.ndarray) -> None`, `load_wav(path: Path) -> np.ndarray`.
  - `mic_blocks(device: int | None = None) -> Iterator[np.ndarray]`: `sounddevice.InputStream(samplerate=SR,
    channels=1, dtype="int16", blocksize=5*FRAME)`; açılamazsa Türkçe açıklamalı `SystemExit`.

- [ ] **Step 1: Testleri yaz** (`test_audio.py`; sentetik sinyal yardımcıları: `noise(n, rms)`, `burst(n, amp)` 1 kHz
  sinüs):
  - `test_onset_and_preroll`: 0,5 sn gürültü (RMS 50) + 0,5 sn burst (genlik 8000) + 1,5 sn gürültü →
    `find_onset` = 50 (±1); `window` uzunluğu 16000, burst pencerenin 1920. örneği civarında (±160) başlar.
  - `test_click_in_blank_ignored`: 50 ms'de 20 ms'lik tıkırtı (genlik 20000), başka ses yok → 3,3 sn sonunda
    `timed_out` True.
  - `test_digital_silence_no_trigger`: 4 sn sıfır → `find_onset` None, `timed_out` True.
  - `test_streaming_equals_offline`: aynı sinyal 800'lük bloklarla `listen`'e → `window(x, find_onset(x))` ile
    birebir aynı dizi.
  - `test_check_flags`: kırpılmış pencere → `"kırpılma"`; sona yakın burst → `"sonda ses var"`; temiz pencere → `[]`.
  - `test_word_ms`: 700 ms'lik burst → 690–720.
  - `test_names`: `speaker_id("Ayşe Nur") == "aysenur"`, `speaker_id("İLKER") == "ilker"`,
    `wav_name("on_bir", "ali", "x1") == "on_bir.ali_x1.wav"`; `save_wav`/`load_wav` gidiş-dönüş aynı.
- [ ] **Step 2:** `python -m pytest tools/tests -q` → FAIL (modül yok).
- [ ] **Step 3:** `tools/audio.py`'yi yukarıdaki imzalarla yaz.
- [ ] **Step 4:** `python -m pytest tools/tests -q` → hepsi PASS.
- [ ] **Step 5:** Commit (Task 3 ile birlikte: `Aşama 2': ortak ses modülü ve PC mikrofonuyla kayıt`).

### Task 3: `tools/record.py` (aşama 2', PC mikrofonu)

**Files:**
- Create: `tools/record.py`, `tools/tests/test_record.py`

**Interfaces:**
- Consumes: Task 2'nin hepsi.
- Produces: `plan_items(root: Path, speaker: str, labels: list[str], count: int, seed: int | None) -> list[str]`:
  her etiket için `root/<etiket>/<etiket>.<konuşmacı>_*.wav` sayısını `count`'a tamamlayacak kadar etiket, karışık sırada.

- [ ] **Step 1:** `test_plan_items_resumes`: `on` için 2 dosya varken `count=3`, `labels=["on","bir"]` → bir `on`, üç
  `bir`; başka konuşmacının dosyaları sayılmaz.
- [ ] **Step 2:** Çalıştır → FAIL.
- [ ] **Step 3:** CLI (argparse): `--speaker` (zorunlu), `--count` (varsayılan 30), `--labels` (virgülle; varsayılan
  16 sayı), `--unknown` (etiket `unknown`, ekrana `UNKNOWN_WORDS`'ten sırayla kelime), `--noise SANİYE` (tetiksiz:
  kesintisiz kayıt 1 sn'lik parçalara bölünür, etiket `noise`), `--no-play`, `--device N`, `--list-devices`,
  `--out` (varsayılan `data/raw`). Her öğe: `[i/n] Enter'a bas, sonra söyle: «on üç»` → `listen(mic_blocks())` →
  `None` ise "ses gelmedi" ve aynı öğe → `check` uyarıları + (açıksa) dinletme → bayrak varsa ya da dinletme açıksa
  `Enter=kaydet  t=tekrar  a=atla  q=çık`, değilse doğrudan kaydet. Ad: `wav_name(label, speaker, zaman damgası)`.
- [ ] **Step 4:** Testler PASS; `python tools/record.py --help` çalışır.
- [ ] **Step 5:** Commit (Task 2 ile birlikte).

### Task 4: `tools/prepare_dataset.py` (aşama 3)

**Files:**
- Create: `tools/prepare_dataset.py`, `tools/tests/test_prepare.py`

**Interfaces:**
- Consumes: `find_onset`, `window`, `check`, `word_ms`, `LABELS`, `speaker_id`, `wav_name`, `save_wav`, `load_wav`.
- Produces:
  - `decode(path: Path) -> np.ndarray`: `ffmpeg -v error -i <path> -ac 1 -ar 16000 -f s16le -acodec pcm_s16le -`
    → int16; ffmpeg yoksa Türkçe açıklamalı `SystemExit`.
  - `split_words(x: np.ndarray) -> list[np.ndarray]`: `p`'den arm; onset varsa pencere al, `p = pencere sonu`; onset
    yoksa ve zaman aşımı dolmuşsa `p += TIMEOUT*FRAME` ile yeniden arm; dosya sonunda dur.
  - `sequence_labels(n: int) -> list[str] | None`: `n` 16'nın katıysa `LABELS * (n // 16)`, değilse `None`.

- [ ] **Step 1: Testler:**
  - `test_split_sequence`: 0,5 sn gürültü + 32 burst (400 ms, aralarında 1,2 sn) → 32 pencere; hepsinde burst
    ~120 ms'de başlar.
  - `test_long_pause`: iki burst arasında 5 sn sessizlik → 2 pencere.
  - `test_sequence_labels`: 32 → `LABELS*2`; 31 → `None`.
  - `test_decode_resamples` (ffmpeg yoksa skip): 44,1 kHz stereo 2 sn WAV → 32000 ± 50 örnek.
- [ ] **Step 2:** Çalıştır → FAIL.
- [ ] **Step 3:** CLI: `split <dosya|klasör> --speaker AD [--label ETİKET]` (etiket yoksa sayma kaydı: `sequence_labels`;
  `None` ise dosyayı "N kelime bulundu, 16'nın katı değil; atlandı" diye atla). Temiz pencereler
  `data/processed/<etiket>/`, bayraklılar `data/processed/_kontrol/<etiket>/` (EI'ye yüklenmez, dinleyip taşınır).
  Ad: `wav_name(label, speaker, f"{kaynak}_{i:03d}")`. `report [--root data]`: `raw` ve `processed` altında etiket ×
  konuşmacı sayı tablosu; `on_bir`…`on_bes` için `word_ms` medyanı, en büyüğü ve 880 ms'yi aşan sayısı
  (1 sn − ön tampon); aşan varsa R7 uyarısı.
- [ ] **Step 4:** Testler PASS; gerçek konuşmayla duman testi: ffmpeg ile üretilmiş ya da espeak-ng (varsa) Türkçe
  sayma kaydı → 16 pencere.
- [ ] **Step 5:** Commit: `Aşama 3: telefon kayıtlarını bölme ve rapor`.

### Task 5: `docs/edge-impulse.md` (aşama 4)

**Files:**
- Create: `docs/edge-impulse.md`

- [ ] **Step 1:** Kontrol listesi, şartnamedeki sırayla, Studio'daki adları güncel EI belgesinden doğrulayarak: özel proje
  (ad `sayi_led`, böylece başlık `sayi_led_inferencing.h` olur; aşama 5'te doğrulanır); yükleme (Data acquisition →
  Upload; etiket dosya adından; `_kontrol` klasörü yüklenmez; bir arkadaşının verisi test kümesine); `noise` için EI'nin
  hazır veri setinden yalnızca gürültü dosyaları, etiket elle `noise`; EI'nin İngilizce `unknown`'ı kullanılmaz;
  impulse (1000 ms pencere, 16 kHz, Audio (MFCC), Classification); eğitim (data augmentation açık); karışıklık
  matrisinde `on` ↔ `on_*` ve `X` ↔ `on_X`; deployment (Arduino library, Quantized (int8), EON Compiler); tepe RAM ve
  flash'ı not etme.
- [ ] **Step 2:** Commit (Task 4 ile ya da ayrı): `Aşama 4: Edge Impulse kontrol listesi`.

### Sonraki günler (ayrıntılı plan o gün yazılır)

- **Aşama 5a:** `tools/link.py` + `firmware/src/frame.*`: PC → kart çerçevesi `A5 5A | tür | uzunluk (u32 LE) | veri |
  CRC32`; türler `W` (pencere, 32 000 bayt), `L` (dinleniyor: PC13 yanar), `X` (iptal). Kart → PC satır satır metin:
  `BTN`, `RES <etiket> <güven> <sayı> | ilk 3 | süreler`, `ERR ...`. `tools/demo.py`: `BTN` ya da Enter → `listen` →
  `W`; `--wav` ile dosya gönderme (statik test).
- **Aşama 5b:** EI kütüphanesi `firmware/lib/`; `signal_t.get_data` int16 → float; etiket → sayı tablosu; eşik 0,6;
  LED ya da PC13 hızlı yanıp sönme; tepe heap (`mallinfo().arena`) ve yığın boyama ile RAM raporu.
- **Aşama 6:** `tools/eval_device.py`: rastgele sayı söyletir, CSV, sınıf başına doğruluk, karışıklık matrisi.
- **Aşama 7:** README, `docs/rapor.md`, çekim listesi.
