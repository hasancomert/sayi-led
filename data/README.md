# data/

Bu klasör git'e girmez (arkadaşlarının ses kayıtları kişisel veri; ayrıca boyut). Yalnızca bu dosya repoda.

- `board/<etiket>/<etiket>.<konuşmacı>_<zaman>.wav`: `tools/record.py --port` çıktısı (kartın mikrofonu, asıl veri;
  pencereyi kart keser).
- `raw/<etiket>/<etiket>.<konuşmacı>_<zaman>.wav`: `tools/record.py` çıktısı (PC mikrofonu).
- `phone/<konuşmacı>/`: arkadaşlarından gelen ham telefon kayıtları (m4a, opus, wav...).
- `processed/<etiket>/<etiket>.<konuşmacı>_<kaynak>_<n>.wav`: `tools/prepare_dataset.py` çıktısı.
- `test/<etiket>/`: test kümesi (eğitimde olmayan bir kişi).
- `eval/`: `tools/eval_device.py` çıktısı (canlı test pencereleri ve CSV'ler).
- `demo/`: `tools/demo.py --save` çıktısı. Adda tahmin edilen etiket var, gerçeği değil: eğitime yüklenmez.

Hepsi 1 sn, 16 kHz, mono, 16 bit. Edge Impulse'a `board/`, `raw/` ve `processed/` Training, `test/` Test olarak
yüklenir; etiket dosya adından çıkar.
