# data/

Bu klasör git'e girmez (arkadaşlarının ses kayıtları kişisel veri; ayrıca boyut). Yalnızca bu dosya repoda.

- `raw/<etiket>/<etiket>.<konuşmacı>_<zaman>.wav`: `tools/record.py` çıktısı (PC mikrofonu, 1 sn, 16 kHz, mono, 16 bit).
- `phone/<konuşmacı>/`: arkadaşlarından gelen ham telefon kayıtları (m4a, opus, wav...).
- `processed/<etiket>/<etiket>.<konuşmacı>_<kaynak>_<n>.wav`: `tools/prepare_dataset.py` çıktısı.

Edge Impulse'a `raw/` ve `processed/` altındaki WAV'lar yüklenir; etiket dosya adından çıkar.
