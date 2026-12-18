// Edge Impulse sınıflandırıcısı. Kütüphane firmware/lib/ altında yoksa firmware yine derlenir (model yok).
#pragma once
#include <stdint.h>

struct Result {
  const char *label[3];  // en olası 3 sınıf
  float conf[3];
  int num;               // LED'lere yazılacak sayı; −1: gösterilmez (noise, unknown ya da güven < CONF_MIN)
  int dsp_ms, nn_ms;     // MFCC ve sinir ağı süresi
  const char *err;       // classify false dönünce
};

bool model_present();     // kütüphane derlendi mi
bool model_ready();       // ve 1 sn / 16 kHz / tek kanal mı
const char *model_name();
int model_labels();
int label_number(const char *label);  // "on_uc" → 13; sayı değilse −1 (etiket adıyla, sınıf indeksine güvenmeden)
bool classify(const int16_t *w, Result *r);
