#include "frame.h"

uint32_t crc32_update(uint32_t crc, const uint8_t *p, size_t n) {
  crc = ~crc;
  while (n--) {
    crc ^= *p++;
    for (int k = 0; k < 8; k++) crc = (crc >> 1) ^ (0xEDB88320u & (0u - (crc & 1u)));  // ters çevrilmiş polinom
  }
  return ~crc;
}

void frame_rx_init(frame_rx_t *r, uint8_t *buf, uint16_t cap) {
  r->buf = buf;
  r->cap = cap;
  r->state = 0;
}

int frame_rx_feed(frame_rx_t *r, uint8_t c) {
  switch (r->state) {
    case 0:  // çerçeve dışı
      if (c != FR_SYNC0) return FR_BYTE;
      r->state = 1;
      return FR_NONE;
    case 1:  // ikinci senkron baytı gelmediyse bu bayt yeniden değerlendirilir
      r->state = 0;
      if (c != FR_SYNC1) return frame_rx_feed(r, c);
      r->state = 2;
      return FR_NONE;
    case 2:
      r->type = c;
      r->crc = crc32_update(0, &c, 1);
      r->state = 3;
      return FR_NONE;
    case 3:
      r->len = c;
      r->crc = crc32_update(r->crc, &c, 1);
      r->state = 4;
      return FR_NONE;
    case 4:
      r->len |= (uint16_t)(c << 8);
      r->crc = crc32_update(r->crc, &c, 1);
      r->got = 0;
      r->rx = 0;
      r->state = r->len ? 5 : 6;
      return FR_NONE;
    case 5:  // veri
      if (r->got < r->cap) r->buf[r->got] = c;
      r->crc = crc32_update(r->crc, &c, 1);
      if (++r->got == r->len) {
        r->got = 0;
        r->state = 6;
      }
      return FR_NONE;
    default:  // CRC, küçük uçlu
      r->rx |= (uint32_t)c << (8 * r->got);
      if (++r->got < 4) return FR_NONE;
      r->state = 0;
      return r->rx == r->crc && r->len <= r->cap ? FR_DONE : FR_ERR;
  }
}
