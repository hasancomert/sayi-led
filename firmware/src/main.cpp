// Sayı-LED, aşama 1 (iskelet): butona her basışta sayaç 0..15 ilerler, 4 LED'de binary görünür; USB CDC'ye log.
#include <Arduino.h>

// LED bit0..bit3 → PB6..PB9 (aktif-yüksek). Durum LED'i PC13 (aktif-düşük). Buton PA0 (iç pull-up, aktif-düşük).
static const uint32_t LED_PINS[4] = {PB6, PB7, PB8, PB9};
static const uint32_t DEBOUNCE_MS = 30;  // tuş sıçraması bu süreden kısa
static const uint32_t FLASH_MS = 50;     // basışta PC13'ün yanık kalma süresi

// n'in alt 4 bitini PB6..PB9'a tek yazımla yazar. BSRR'nin üst yarısı (bit 16 + pin) söndürür, alt yarısı (pin)
// yakar; ikisi aynı pinde 1 ise yakma kazanır. Önce dördünü söndür + istenenleri yak = ara durum görünmez.
void show(uint8_t n) { GPIOB->BSRR = (0xFu << (16 + 6)) | ((uint32_t)(n & 0xFu) << 6); }

static const char *chipName(uint32_t devId) {
  switch (devId) {
    case 0x423: return "F401xB/C";  // 64 KB RAM
    case 0x433: return "F401xD/E";  // 96 KB RAM
    case 0x431: return "F411xC/E";  // 128 KB RAM
    default: return "bilinmiyor";
  }
}

static void hello() {
#if defined(STM32F411xE)
  const char *build = "F411";
#else
  const char *build = "F401";
#endif
  uint32_t devId = DBGMCU->IDCODE & 0xFFFu;               // çipin kimliği (DEV_ID)
  uint32_t flashKb = *(const uint16_t *)FLASHSIZE_BASE;  // fabrikada yazılan flash boyutu (KB)
  Serial.printf("merhaba: sayi-led iskelet, %s, SYSCLK=%lu Hz\r\n", build, (unsigned long)SystemCoreClock);
  Serial.printf("cip: DEV_ID=0x%03lx (%s), flash=%lu KB\r\n", (unsigned long)devId, chipName(devId),
                (unsigned long)flashKb);
}

void setup() {
  for (uint32_t pin : LED_PINS) pinMode(pin, OUTPUT);
  show(0);
  pinMode(PC13, OUTPUT);
  digitalWrite(PC13, HIGH);  // sönük
  pinMode(PA0, INPUT_PULLUP);
  Serial.begin(115200);  // USB CDC: hız önemsiz
}

void loop() {
  static uint8_t count = 0;
  static bool portOpen = false, raw = HIGH, stable = HIGH, flashing = false;
  static uint32_t changedAt = 0, flashAt = 0;
  uint32_t now = millis();

  bool open = Serial.dtr();  // terminal portu açtı mı (DTR)
  if (open && !portOpen) hello();
  portOpen = open;

  bool level = digitalRead(PA0);
  if (level != raw) {  // değişti: sıçrama bitene kadar bekle
    raw = level;
    changedAt = now;
  } else if (raw != stable && now - changedAt >= DEBOUNCE_MS) {
    stable = raw;
    if (stable == LOW) {  // basma kenarı
      count = (count + 1) & 15;
      show(count);
      digitalWrite(PC13, LOW);
      flashing = true;
      flashAt = now;
      if (portOpen)
        Serial.printf("sayac=%u (%u%u%u%u)\r\n", count, (count >> 3) & 1, (count >> 2) & 1, (count >> 1) & 1,
                      count & 1);
    }
  }
  if (flashing && now - flashAt >= FLASH_MS) {
    digitalWrite(PC13, HIGH);
    flashing = false;
  }
}
