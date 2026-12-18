// Ses yakalama: TIM2 (16 kHz TRGO) → ADC1 (PA1) → DMA2 Stream0 → dairesel tampon. Yazmaç düzeyinde, kesmesiz.
#pragma once
#include <stdint.h>

#include "config.h"

#define RING_LEN (RING_FRAMES * FRAME_LEN)  // örnek
#define WIN_LEN (WIN_FRAMES * FRAME_LEN)    // örnek

// DMA'nın 12 bitlik örnekleri yazdığı halka. PC'den gelen pencere de buraya alınır (ayrı 32 KB tampon yok).
extern uint16_t ring[RING_LEN];

void cap_init();        // saatler, PA1 analog, TIM2'nin ARR'si; bir kez
void cap_start();       // halka baştan, ilk örnek hemen
void cap_stop();        // timer durur: ADC tetik almaz, DMA yazmaz
uint32_t cap_frames();  // başlangıçtan beri tamamlanan çerçeve (en az 1 sn'de bir çağrılmalı)
uint32_t cap_arr();

// f. çerçevenin örnekleri int16'ya çevrilmiş olarak: (adc − 2048) · 16.
void cap_frame(uint32_t f, int16_t *out);

// [start, start + WIN_FRAMES) çerçevelerini halkanın başına döndürür, int16'ya çevirir, DC'yi çıkarır.
int16_t *cap_window(uint32_t start);
