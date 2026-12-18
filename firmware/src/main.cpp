// Sayı-LED: butona bas (ya da PC'den komut) → PC13 yanar → konuş → kart 1 sn'lik pencereyi kendisi keser → Edge Impulse
// modeli → sayı 4 LED'de binary. Aynı pencere veri toplamada PC'ye gider: eğitim ve çıkarım aynı koddan geçer.
// PC ile konuşma USB CDC'den: komut harfleri ve çerçeveler (frame.h), sonuç satırları (README, "Protokol").
#include <Arduino.h>

#include "capture.h"
#include "classify.h"
#include "config.h"
#include "frame.h"
#include "trigger.h"

// LED bit0..bit3 → PB6..PB9 (aktif-yüksek). Durum LED'i PC13 (aktif-düşük). Buton PA0 (iç pull-up, aktif-düşük).
static const uint32_t LED_PINS[4] = {PB6, PB7, PB8, PB9};
static const uint32_t STACK_PAINT = 0xA5A5A5A5u;  // boş RAM'e yazılan desen: yığının en derin noktası ölçülür

extern "C" char *_sbrk(int incr);  // heap'in şimdiki sonu (_sbrk(0))
extern "C" char _end, _estack;     // bağlayıcı: statik verinin sonu, RAM'in sonu

enum Mode { IDLE, LISTEN, NOISE, LEVEL };
static Mode mode = IDLE;
static bool wantClassify;          // L ve buton: pencereden sonra sınıflandır
static uint32_t next;              // işlenecek sıradaki çerçeve
static uint32_t winStart, winEnd;  // pencere [winStart, winEnd) çerçeve; winEnd == 0: kelime bekleniyor
static trig_t trig;
static frame_rx_t rx;
static uint32_t rxAt;
static uint8_t blinkLeft;
static uint32_t blinkAt;
static double lvlEnergy;  // seviye ölçümü (S): 10 çerçevelik (100 ms) toplamlar
static int32_t lvlSum, lvlPeak, lvlN;
static bool lvlClip;

// n'in alt 4 bitini PB6..PB9'a tek yazımla yazar (BSRR: üst yarı söndürür, alt yarı yakar; dördü aynı anda değişir).
void show(uint8_t n) { GPIOB->BSRR = (0xFu << (16 + 6)) | ((uint32_t)(n & 0xFu) << 6); }

static void status(bool on) { digitalWrite(PC13, on ? LOW : HIGH); }

static void blink() {  // "anlaşılmadı": PC13 hızlı yanıp söner, LED'ler olduğu gibi kalır
  blinkLeft = BLINK_TIMES;
  blinkAt = millis();
  status(true);
}

static int hundredths(float v) { return (int)(v * 100 + 0.5f); }  // newlib-nano printf'te %f yok

static void send_frame(uint8_t type, const void *data, uint16_t len) {
  uint8_t head[5] = {FR_SYNC0, FR_SYNC1, type, (uint8_t)len, (uint8_t)(len >> 8)};
  uint32_t crc = crc32_update(crc32_update(0, head + 2, 3), (const uint8_t *)data, len);
  uint8_t tail[4] = {(uint8_t)crc, (uint8_t)(crc >> 8), (uint8_t)(crc >> 16), (uint8_t)(crc >> 24)};
  Serial.write(head, sizeof head);
  Serial.write((const uint8_t *)data, len);
  Serial.write(tail, sizeof tail);
}

static void paint_stack() {
  uint32_t *p = (uint32_t *)(((uint32_t)_sbrk(0) + 3) & ~3u);
  uint32_t *sp = (uint32_t *)(__get_MSP() - 256);  // bu fonksiyonun kendi yığınına dokunma
  while (p < sp) *p++ = STACK_PAINT;
}

// RAM: statik (.data + .bss, 33 KB'si ses halkası), heap'in tepesi (EI'nin DSP'si ve modeli malloc'la alır), yığının en
// derin noktası ve ikisinin arasında hiç dokunulmamış boşluk.
static void mem_line() {
  char *heap = _sbrk(0);
  uint32_t *p = (uint32_t *)(((uint32_t)heap + 3) & ~3u);
  while ((char *)p < &_estack && *p == STACK_PAINT) p++;
  Serial.printf("mem: statik=%lu heap=%lu yigin=%lu bos=%lu RAM=%lu\r\n", (unsigned long)(&_end - (char *)SRAM_BASE),
                (unsigned long)(heap - &_end), (unsigned long)(&_estack - (char *)p), (unsigned long)((char *)p - heap),
                (unsigned long)(&_estack - (char *)SRAM_BASE));
}

static const char *chipName(uint32_t devId) {
  switch (devId) {
    case 0x423: return "F401xB/C";  // 64 KB RAM
    case 0x433: return "F401xD/E";  // 96 KB RAM
    case 0x431: return "F411xC/E";  // 128 KB RAM
    default: return "bilinmiyor";
  }
}

static void hello() {  // son satır her zaman "model:" (PC bilgi satırlarının bittiğini buradan anlar)
#if defined(STM32F411xE)
  const char *build = "F411";
#else
  const char *build = "F401";
#endif
  uint32_t devId = DBGMCU->IDCODE & 0xFFFu;
  Serial.printf("merhaba: sayi-led, %s, SYSCLK=%lu Hz, ses %d Hz (TIM2 ARR=%lu)\r\n", build,
                (unsigned long)SystemCoreClock, SAMPLE_RATE, (unsigned long)cap_arr());
  Serial.printf("cip: DEV_ID=0x%03lx (%s), flash=%u KB\r\n", (unsigned long)devId, chipName(devId),
                (unsigned)*(const uint16_t *)FLASHSIZE_BASE);
  mem_line();
  if (!model_present())
    Serial.print("model: yok (EI zip'ini tools/add_model.py ile ekle, yeniden derle)\r\n");
  else if (!model_ready())
    Serial.printf("model: %s, AMA pencere 1 sn / 16 kHz degil: kullanilamaz\r\n", model_name());
  else
    Serial.printf("model: %s, %d etiket, esik 0.%02d\r\n", model_name(), model_labels(), hundredths(CONF_MIN));
}

static void run_classify(const int16_t *w) {
  Result r;
  if (!classify(w, &r)) {
    Serial.printf("ERR %s\r\n", r.err);
    blink();
    return;
  }
  if (r.num >= 0)
    show(r.num);
  else
    blink();
  int c[3];
  for (int k = 0; k < 3; k++) c[k] = hundredths(r.conf[k]);
  Serial.printf("RES %s %d.%02d %d | %s %d.%02d | %s %d.%02d | dsp %d nn %d\r\n", r.label[0], c[0] / 100, c[0] % 100,
                r.num, r.label[1], c[1] / 100, c[1] % 100, r.label[2], c[2] / 100, c[2] % 100, r.dsp_ms, r.nn_ms);
  mem_line();
}

static void start(Mode m, bool classifyAfter) {
  if (mode != IDLE) {
    Serial.print("ERR mesgul\r\n");
    return;
  }
  mode = m;
  wantClassify = classifyAfter;
  next = winStart = 0;
  winEnd = m == NOISE ? WIN_FRAMES : 0;  // tetiksiz: ilk 1 sn
  trig_reset(&trig);
  lvlEnergy = 0;
  lvlSum = lvlPeak = lvlN = 0;
  lvlClip = false;
  blinkLeft = 0;
  status(false);
  cap_start();
}

static void stop() {
  cap_stop();
  mode = IDLE;
  status(false);
}

static void finish() {  // pencere halkada tamam
  cap_stop();
  bool overwritten = cap_frames() >= winStart + RING_FRAMES;  // döngü gecikip halka pencerenin başını ezdiyse
  stop();
  if (overwritten) {
    Serial.print("ERR pencere ezildi\r\n");
    return;
  }
  int16_t *w = cap_window(winStart);
  if (Serial.dtr()) send_frame('W', w, WIN_LEN * 2);
  if (wantClassify) run_classify(w);
}

static void level(uint32_t f) {
  int16_t x[FRAME_LEN];
  cap_frame(f, x);
  int32_t sum = 0, lo = 32767, hi = -32768;
  for (int i = 0; i < FRAME_LEN; i++) {
    sum += x[i];
    lo = x[i] < lo ? x[i] : lo;
    hi = x[i] > hi ? x[i] : hi;
  }
  int32_t mean = sum / FRAME_LEN;
  lvlEnergy += frame_energy(x);
  lvlSum += sum;
  int32_t peak = hi - mean > mean - lo ? hi - mean : mean - lo;
  if (peak > lvlPeak) lvlPeak = peak;
  lvlClip |= lo == -32768 || hi >= 32752;  // ADC'nin ucu (0 ya da 4095)
  if (++lvlN == 10) {
    Serial.printf("seviye rms=%lu tepe=%ld dc=%ld%s\r\n", (unsigned long)sqrtf((float)(lvlEnergy / 10)),
                  (long)lvlPeak, (long)(lvlSum / (10 * FRAME_LEN) / 16 + 2048), lvlClip ? " KIRPILMA" : "");
    lvlEnergy = 0;
    lvlSum = lvlPeak = lvlN = 0;
    lvlClip = false;
  }
}

static void process() {
  uint32_t done = cap_frames();
  if (done - next >= RING_FRAMES - 1) {
    stop();
    Serial.print("ERR halka tasti\r\n");
    return;
  }
  int16_t x[FRAME_LEN];
  for (; next < done; next++) {
    if (mode == LEVEL) {
      level(next);
    } else if (mode == LISTEN && winEnd == 0) {
      cap_frame(next, x);
      int r = trig_feed(&trig, frame_energy(x));
      if (r == TRIG_GO) {  // ilk 300 ms doldu: gürültü tabanı ölçüldü, konuşulabilir
        status(true);
        Serial.print("GO\r\n");
      } else if (r == TRIG_ONSET) {
        winStart = trig.onset - PREROLL_FRAMES;
        winEnd = winStart + WIN_FRAMES;
      } else if (r == TRIG_TIMEOUT) {
        stop();
        Serial.print("TIMEOUT\r\n");
        blink();
        return;
      }
    }
  }
  if (winEnd && done >= winEnd) finish();
}

static void uploaded() {  // PC'den gelen pencere (statik test): halkanın başında
  if (rx.type != 'W' || rx.len != WIN_LEN * 2) {
    Serial.print("ERR cerceve turu ya da uzunlugu\r\n");
    return;
  }
  run_classify((const int16_t *)ring);
}

static void command(uint8_t c) {
  switch (c) {
    case 'R': start(LISTEN, false); break;  // dinle, pencereyi gönder (veri toplama)
    case 'L': start(LISTEN, true); break;   // dinle, gönder, sınıflandır (buton da bunu yapar)
    case 'N': start(NOISE, false); break;   // tetiksiz 1 sn (noise sınıfı)
    case 'S': start(LEVEL, false); break;   // 100 ms'de bir seviye satırı, X'e kadar
    case 'X':
      stop();
      Serial.print("OK\r\n");
      break;
    case 'I': hello(); break;
    default: break;  // terminalin satır sonu vb.
  }
}

void setup() {
  for (uint32_t pin : LED_PINS) pinMode(pin, OUTPUT);
  pinMode(PC13, OUTPUT);
  status(false);
  pinMode(PA0, INPUT_PULLUP);
  Serial.begin(115200);  // USB CDC: hız önemsiz
  cap_init();
  frame_rx_init(&rx, (uint8_t *)ring, sizeof ring);
  static const uint8_t TEST[] = {1, 2, 4, 8, 15};  // LED testi: bit0 (PB6) → bit3 (PB9), sonra dördü
  for (uint8_t n : TEST) {
    show(n);
    delay(200);
  }
  show(0);
  paint_stack();
}

void loop() {
  static bool portOpen = false, raw = HIGH, stable = HIGH;
  static uint32_t changedAt = 0;
  uint32_t now = millis();

  bool open = Serial.dtr();  // PC portu açtı mı (DTR)
  if (open && !portOpen) hello();
  if (!open && portOpen && mode == LEVEL) stop();
  portOpen = open;

  while (Serial.available()) {
    uint8_t c = Serial.read();
    rxAt = now;
    if (rx.state == 0) rx.cap = mode == IDLE ? sizeof ring : 0;  // meşgulken gelen çerçeve yutulur, komut sanılmaz
    switch (frame_rx_feed(&rx, c)) {
      case FR_BYTE: command(c); break;
      case FR_DONE: uploaded(); break;
      case FR_ERR: Serial.print(rx.cap ? "ERR cerceve bozuk\r\n" : "ERR mesgul\r\n"); break;
      default: break;
    }
  }
  if (rx.state && now - rxAt > RX_IDLE_MS) {  // yarım kalan çerçeve sonraki komutları yutmasın
    rx.state = 0;
    Serial.print("ERR yarim cerceve\r\n");
  }

  bool btn = digitalRead(PA0);
  if (btn != raw) {  // değişti: sıçrama bitene kadar bekle
    raw = btn;
    changedAt = now;
  } else if (raw != stable && now - changedAt >= DEBOUNCE_MS) {
    stable = raw;
    if (stable == LOW && mode == IDLE && rx.state == 0) start(LISTEN, true);  // basma kenarı
  }

  if (mode != IDLE) process();

  if (blinkLeft && now - blinkAt >= BLINK_MS) {
    blinkAt = now;
    blinkLeft--;
    status(blinkLeft % 2 == 0 && blinkLeft > 0);
  }
}
