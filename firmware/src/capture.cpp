#include "capture.h"

#include <Arduino.h>

#include <algorithm>

#include "trigger.h"

uint16_t ring[RING_LEN];

static uint32_t arr, wraps, lastPos;

static inline int16_t to_i16(uint16_t a) { return (int16_t)(((int32_t)a - 2048) * 16); }  // 12 bit → int16, kayıpsız

void cap_init() {
  RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN | RCC_AHB1ENR_DMA2EN;
  RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
  RCC->APB2ENR |= RCC_APB2ENR_ADC1EN;
  (void)RCC->APB2ENR;                                         // saat açıldıktan sonra kısa bekleme (okuma)
  GPIOA->MODER |= 3u << (1 * 2);                              // PA1 analog giriş
  ADC->CCR = (ADC->CCR & ~ADC_CCR_ADCPRE) | ADC_CCR_ADCPRE_0;  // ADC saati PCLK2 / 4: 21 MHz (F401), 24 MHz (F411)
  // APB1 bölücüsü 1 değilse timer saati 2 × PCLK1: iki kartta da 2 × PCLK1 = SYSCLK (84 / 96 MHz).
  uint32_t pclk1 = HAL_RCC_GetPCLK1Freq();
  uint32_t timclk = (RCC->CFGR & RCC_CFGR_PPRE1) == RCC_CFGR_PPRE1_DIV1 ? pclk1 : 2 * pclk1;
  arr = timclk / SAMPLE_RATE - 1;  // 84 MHz'te 5249, 96 MHz'te 5999: tam 16000 Hz
}

uint32_t cap_arr() { return arr; }

void cap_start() {
  TIM2->CR1 = 0;
  ADC1->CR2 = 0;
  DMA2_Stream0->CR = 0;
  while (DMA2_Stream0->CR & DMA_SxCR_EN) {
  }
  DMA2->LIFCR = 0x3Du;  // Stream0'ın bayrakları: FE, DME, TE, HT, TC
  DMA2_Stream0->PAR = (uint32_t)&ADC1->DR;
  DMA2_Stream0->M0AR = (uint32_t)ring;
  DMA2_Stream0->NDTR = RING_LEN;
  DMA2_Stream0->FCR = 0;  // FIFO yok (doğrudan)
  // Kanal 0 (ADC1), yüksek öncelik, 16 bit → 16 bit, bellek adresi artar, dairesel.
  DMA2_Stream0->CR = (0u << DMA_SxCR_CHSEL_Pos) | DMA_SxCR_PL_1 | DMA_SxCR_MSIZE_0 | DMA_SxCR_PSIZE_0 |
                     DMA_SxCR_MINC | DMA_SxCR_CIRC;
  DMA2_Stream0->CR |= DMA_SxCR_EN;

  ADC1->SR = 0;
  ADC1->CR1 = 0;   // 12 bit, tek kanal
  ADC1->SQR1 = 0;  // dizide 1 dönüşüm
  ADC1->SQR3 = 1;  // kanal 1 = PA1
  ADC1->SMPR2 = (ADC1->SMPR2 & ~ADC_SMPR2_SMP1) | (4u << ADC_SMPR2_SMP1_Pos);  // 84 döngü örnekleme
  ADC1->CR2 = ADC_CR2_ADON;
  delayMicroseconds(5);  // ADC'nin kararlı hale gelmesi
  // TIM2_TRGO'nun yükselen kenarı (EXTSEL 0110) dönüşüm başlatır; her sonuç DMA'ya, DMA istekleri sürer (DDS).
  ADC1->CR2 = ADC_CR2_ADON | ADC_CR2_DMA | ADC_CR2_DDS | ADC_CR2_EXTEN_0 | ADC_CR2_EXTSEL_2 | ADC_CR2_EXTSEL_1;

  wraps = lastPos = 0;
  TIM2->PSC = 0;
  TIM2->ARR = arr;
  TIM2->CNT = 0;
  TIM2->CR2 = TIM_CR2_MMS_1;  // güncelleme olayı (her ARR + 1 sayımda) → TRGO
  TIM2->EGR = TIM_EGR_UG;     // ilk örnek hemen
  TIM2->SR = 0;
  TIM2->CR1 = TIM_CR1_CEN;
}

void cap_stop() { TIM2->CR1 = 0; }

uint32_t cap_frames() {
  uint32_t pos = RING_LEN - DMA2_Stream0->NDTR;  // DMA'nın sıradaki yazacağı yer
  if (pos < lastPos) wraps++;                    // halka başa döndü
  lastPos = pos;
  return (wraps * RING_LEN + pos) / FRAME_LEN;
}

void cap_frame(uint32_t f, int16_t *out) {
  const uint16_t *a = &ring[(f % RING_FRAMES) * FRAME_LEN];
  for (int i = 0; i < FRAME_LEN; i++) out[i] = to_i16(a[i]);
}

int16_t *cap_window(uint32_t start) {
  std::rotate(ring, ring + (start % RING_FRAMES) * FRAME_LEN, ring + RING_LEN);  // yerinde, ek bellek yok
  int16_t *w = (int16_t *)ring;  // aynı bellek, işaretli okunur (uint16_t ile int16_t birbirinin yerine geçebilir)
  for (int i = 0; i < WIN_LEN; i++) w[i] = to_i16(ring[i]);
  dc_remove(w, WIN_LEN);
  return w;
}
