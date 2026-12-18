// Firmware'in bütün sayıları. Tetik sayıları tools/audio.py ile aynı olmalı (tools/tests/test_firmware_c.py denetler):
// eğitim verisinin penceresi ile kartın canlı penceresi aynı kuralla kesilir.
#pragma once

#define SAMPLE_RATE 16000     // Hz
#define FRAME_LEN 160         // örnek: 10 ms'lik çerçeve
#define WIN_FRAMES 100        // pencere: 1 sn
#define PREROLL_FRAMES 12     // ön tampon: tetikten önceki 120 ms de pencereye girer
#define BLANK_FRAMES 30       // ilk 300 ms tetik kapalı; gürültü tabanı bu çerçevelerin medyanı
#define TIMEOUT_FRAMES 300    // tetik kurulduktan sonra 3 sn kelime yoksa vazgeç
#define CONSEC_FRAMES 3       // eşiği art arda aşması gereken çerçeve (tek çıtırtı tetiklemesin)
#define TRIG_K 8.0            // eşik = K × gürültü tabanı (enerji oranı, ≈ 9 dB)
#define MIN_RMS 100           // eşiğin alt sınırı (RMS)
#define NOISE_ALPHA 0.05      // eşiği aşmayan çerçeveler tabanı bu oranla günceller
#define RING_FRAMES 103       // dairesel tampon: pencere + 3 çerçeve pay (pencere bitince timer durana kadar)

#define CONF_MIN 0.6f         // LED'lere yazmak için gereken en düşük güven
#define DEBOUNCE_MS 30        // buton sıçraması bu süreden kısa
#define BLINK_MS 80           // "anlaşılmadı": PC13 bu aralıkla yanıp söner
#define BLINK_TIMES 6         // ... bu kadar kez (3 yanma)
#define RX_IDLE_MS 300        // yarım kalan çerçeve bu kadar sessizlikten sonra atılır
