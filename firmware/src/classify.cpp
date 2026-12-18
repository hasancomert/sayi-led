#include "classify.h"

#include <stdio.h>
#include <string.h>

#include "config.h"

// Sayı = dizideki yer. Edge Impulse etiketleri alfabetik sıralayabilir: sınıf indeksine değil ada bakılır.
static const char *const NUMBERS[16] = {"sifir", "bir", "iki", "uc", "dort", "bes", "alti", "yedi",
                                        "sekiz", "dokuz", "on", "on_bir", "on_iki", "on_uc", "on_dort", "on_bes"};

int label_number(const char *label) {
  for (int i = 0; i < 16; i++)
    if (strcmp(label, NUMBERS[i]) == 0) return i;
  return -1;
}

// model.h'yi tools/add_model.py yazar: içinde EI kütüphanesinin başlığı (#include <<proje>_inferencing.h>). PlatformIO'nun
// kütüphane bulucusu (lib_ldf_mode = chain) #if'e bakmadan include zincirini izler, kütüphane varsa derlemeye ekler.
#if __has_include("model.h")
#include "model.h"

static const int16_t *g_win;

// EI sinyali parça parça ister: int16 pencereden float'a o an çevrilir, ikinci (64 KB'lik) bir tampon tutulmaz.
static int get_data(size_t offset, size_t length, float *out) {
  numpy::int16_to_float(g_win + offset, out, length);
  return 0;
}

bool model_present() { return true; }

bool model_ready() {
  return EI_CLASSIFIER_RAW_SAMPLE_COUNT == WIN_FRAMES * FRAME_LEN && EI_CLASSIFIER_FREQUENCY == SAMPLE_RATE &&
         EI_CLASSIFIER_RAW_SAMPLES_PER_FRAME == 1;
}

const char *model_name() {
#ifdef EI_CLASSIFIER_PROJECT_NAME
  return EI_CLASSIFIER_PROJECT_NAME;
#else
  return "edge-impulse";
#endif
}

int model_labels() { return EI_CLASSIFIER_LABEL_COUNT; }

bool classify(const int16_t *w, Result *r) {
  static char err[40];
  if (!model_ready()) {
    r->err = "model 1 sn / 16 kHz degil";
    return false;
  }
  g_win = w;
  signal_t signal;
  signal.total_length = EI_CLASSIFIER_RAW_SAMPLE_COUNT;
  signal.get_data = &get_data;
  ei_impulse_result_t res = {0};
  EI_IMPULSE_ERROR e = run_classifier(&signal, &res, false);
  if (e != EI_IMPULSE_OK) {
    snprintf(err, sizeof err, "run_classifier %d", (int)e);
    r->err = err;
    return false;
  }
  int top[3] = {-1, -1, -1};  // en olası 3 sınıfın indeksi
  for (int i = 0; i < (int)EI_CLASSIFIER_LABEL_COUNT; i++) {
    float v = res.classification[i].value;
    for (int k = 0; k < 3; k++) {
      if (top[k] < 0 || v > res.classification[top[k]].value) {
        for (int j = 2; j > k; j--) top[j] = top[j - 1];
        top[k] = i;
        break;
      }
    }
  }
  for (int k = 0; k < 3; k++) {
    r->label[k] = top[k] < 0 ? "-" : res.classification[top[k]].label;
    r->conf[k] = top[k] < 0 ? 0 : res.classification[top[k]].value;
  }
  int n = label_number(r->label[0]);
  r->num = n >= 0 && r->conf[0] >= CONF_MIN ? n : -1;
  r->dsp_ms = res.timing.dsp;
  r->nn_ms = res.timing.classification;
  return true;
}

#else

bool model_present() { return false; }
bool model_ready() { return false; }
const char *model_name() { return "yok"; }
int model_labels() { return 0; }
bool classify(const int16_t *, Result *r) {
  r->err = "model yok";
  return false;
}

#endif
