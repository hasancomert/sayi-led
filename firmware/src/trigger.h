// Tetik ve ön işleme (saf C: bilgisayarda da derlenip tools/audio.py ile karşılaştırılır).
#pragma once
#include <stdint.h>

#include "config.h"

#ifdef __cplusplus
extern "C" {
#endif

enum { TRIG_WAIT = 0, TRIG_GO = 1, TRIG_ONSET = 2, TRIG_TIMEOUT = 3 };

typedef struct {
  double blank[BLANK_FRAMES];  // ilk 300 ms'nin çerçeve enerjileri (medyan için)
  double floor;                // gürültü tabanı
  int frames;                  // şimdiye kadar verilen çerçeve
  int run;                     // eşiği art arda aşan çerçeve sayısı
  int onset;                   // TRIG_ONSET'te kelimenin başladığı çerçeve
} trig_t;

// Çerçevenin (FRAME_LEN örnek) enerjisi: ortalaması çıkarılmış ortalama kare, (n·Σx² − (Σx)²) / n².
double frame_energy(const int16_t *x);

void trig_reset(trig_t *t);

// Sıradaki çerçevenin enerjisini verir. TRIG_GO: ilk 300 ms doldu (bir kez, "konuş"). TRIG_ONSET: kelime bulundu
// (t->onset). TRIG_TIMEOUT: 3 sn'de kelime yok. Diğer çerçevelerde TRIG_WAIT.
int trig_feed(trig_t *t, double e);

// Pencere ortalamasını (yarım değerler çifte yuvarlanır, Python'un round'u gibi) çıkarır, int16'ya kırpar.
void dc_remove(int16_t *w, int n);

#ifdef __cplusplus
}
#endif
