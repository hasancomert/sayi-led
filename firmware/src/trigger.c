// Tetik: tools/audio.py'deki find_onset/first_onset ve window'un DC çıkarmasının C karşılığı (bit bit aynı).
#include "trigger.h"

double frame_energy(const int16_t *x) {
  int32_t sum = 0;  // en fazla 160 × 32768: int32'ye sığar
  int64_t sq = 0;
  for (int i = 0; i < FRAME_LEN; i++) {
    sum += x[i];
    sq += (int32_t)x[i] * x[i];
  }
  // Tamsayıda kesin; double'a çevirme ve bölme IEEE'de Python'la aynı yuvarlanır.
  return (double)((int64_t)FRAME_LEN * sq - (int64_t)sum * sum) / ((double)FRAME_LEN * FRAME_LEN);
}

void trig_reset(trig_t *t) {
  t->frames = t->run = t->onset = 0;
  t->floor = 0;
}

static double median_blank(const double *e) {
  double s[BLANK_FRAMES];
  for (int i = 0; i < BLANK_FRAMES; i++) {  // eklemeli sıralama: 30 eleman
    double v = e[i];
    int j = i;
    for (; j > 0 && s[j - 1] > v; j--) s[j] = s[j - 1];
    s[j] = v;
  }
  return (s[BLANK_FRAMES / 2 - 1] + s[BLANK_FRAMES / 2]) / 2;  // çift sayıda: ortadaki ikisinin ortalaması (numpy)
}

int trig_feed(trig_t *t, double e) {
  int i = t->frames++;
  if (i < BLANK_FRAMES) {
    t->blank[i] = e;
    if (i < BLANK_FRAMES - 1) return TRIG_WAIT;
    t->floor = median_blank(t->blank);
    return TRIG_GO;
  }
  if (i >= BLANK_FRAMES + TIMEOUT_FRAMES) return TRIG_TIMEOUT;
  double thr = TRIG_K * t->floor;
  if (thr < (double)MIN_RMS * MIN_RMS) thr = (double)MIN_RMS * MIN_RMS;
  if (e > thr) {
    if (++t->run == CONSEC_FRAMES) {
      t->onset = i - CONSEC_FRAMES + 1;
      return TRIG_ONSET;
    }
  } else {
    t->run = 0;
    t->floor += NOISE_ALPHA * (e - t->floor);  // yalnızca eşiği aşmayan çerçeveler tabanı günceller
  }
  return i == BLANK_FRAMES + TIMEOUT_FRAMES - 1 ? TRIG_TIMEOUT : TRIG_WAIT;
}

void dc_remove(int16_t *w, int n) {
  int64_t sum = 0;
  for (int i = 0; i < n; i++) sum += w[i];
  int64_t q = sum / n, r = sum % n;  // C sıfıra doğru keser: aşağı yuvarlamaya çevir
  if (r < 0) {
    r += n;
    q -= 1;
  }
  if (2 * r > n || (2 * r == n && (q & 1))) q += 1;  // en yakın tamsayı, eşitlikte çift olan
  for (int i = 0; i < n; i++) {
    int32_t v = (int32_t)(w[i] - q);
    w[i] = (int16_t)(v > 32767 ? 32767 : v < -32768 ? -32768 : v);
  }
}
