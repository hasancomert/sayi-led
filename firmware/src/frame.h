// Çerçeve: A5 5A | tür (1 bayt) | uzunluk (u16 LE) | veri | CRC32 (u32 LE, zlib ile aynı; tür + uzunluk + veri).
// PC tarafı tools/link.py. Saf C: bilgisayarda da derlenip test edilir.
#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define FR_SYNC0 0xA5
#define FR_SYNC1 0x5A

enum { FR_NONE = 0, FR_BYTE = 1, FR_DONE = 2, FR_ERR = 3 };

typedef struct {
  uint8_t *buf;            // gelen verinin yazılacağı yer
  uint16_t cap, len, got;  // kapasite, çerçevenin uzunluğu, alınan
  uint8_t state, type;
  uint32_t crc, rx;        // hesaplanan ve gelen CRC
} frame_rx_t;

// zlib.crc32 ile aynı: ilk çağrıda crc = 0, sonrakilerde öncekinin sonucu.
uint32_t crc32_update(uint32_t crc, const uint8_t *p, size_t n);

void frame_rx_init(frame_rx_t *r, uint8_t *buf, uint16_t cap);

// Gelen bir bayt. FR_BYTE: çerçeve dışında, komut baytı. FR_DONE: çerçeve tamam (r->type, r->len, veri r->buf'ta).
// FR_ERR: CRC tutmadı ya da çerçeve cap'ten büyük (verisi sonuna kadar yutulur, komut sanılmaz). Diğerleri FR_NONE.
int frame_rx_feed(frame_rx_t *r, uint8_t c);

#ifdef __cplusplus
}
#endif
