# Edge Impulse kontrol listesi (aşama 4)

Studio adımlarını sen tarayıcıda yaparsın. Menü ve düğme adları 2026-12-13'te okunan EI belgelerinden alındı; Studio
değişmişse en yakın adı seç ve bana yaz. Köşeli parantezdeki numaralar sondaki kaynaklar.

## 0. Veriyi hazırla (PowerShell, kökte `.venv` etkin)

Asıl veri kartın mikrofonundan (`--port`, `data\board`): pencereyi kart keser, demoyla aynı yoldan geçer. Komutlar ve
ipuçları `README.md`'de ("Veri toplama"). PC mikrofonu ve telefon kayıtları ek veridir.

Telefon kayıtlarını bölmek için ffmpeg gerekir: `winget install -e --id Gyan.FFmpeg`, sonra yeni bir PowerShell
aç [11].

```powershell
python tools\record.py --port COM5 --speaker "Hasan"      # kartın mikrofonu: 16 sayı × 30 → data\board
python tools\record.py --speaker "Hasan"                  # PC mikrofonu: 16 sayı × 30, "● konuş" görününce söyle
python tools\record.py --speaker "Hasan" --unknown        # sayı olmayan kelimeler (unknown)
python tools\record.py --speaker "Hasan" --labels noise   # kelime olmayan, tetikleyen sesler: alkış, vurma, öksürük
python tools\record.py --speaker "Hasan" --noise 120      # 2 dk tetiksiz oda sesi → 120 noise penceresi
```

Arkadaşların kayıtları `data\phone\<ad>\` altına. Sayma kayıtları klasörce, kelime listesi kaydı tek dosya olarak:

```powershell
python tools\prepare_dataset.py split data\phone\ayse --speaker "Ayşe"
python tools\prepare_dataset.py split data\phone\ayse\kelimeler.m4a --speaker "Ayşe" --label unknown
python tools\prepare_dataset.py split data\phone\veli --speaker "Veli" --out data\test   # test kümesi: bir kişi
python tools\prepare_dataset.py report
```

- Kelime sayısı 16'nın katı çıkmayan sayma kaydı atlanır (etiketler kaymasın); ekranda yazar.
- Uyarılı pencereler `data\processed_kontrol\` ve `data\test_kontrol\` altında: dinle, iyiyse etiket klasörüne taşı,
  değilse sil. Bu klasörler yüklenmez.
- `report` iki kelimeli sayılarda "sona dayanan" gösterirse (kelime 1 sn'ye sığmamış olabilir, R7) bana yaz.
- Test kümesi neden tek bir kişi: model o kişiyi hiç duymamış olur; demoda hocanın konuşmasına en yakın ölçü budur.
  Rastgele bölme aynı kişiyi iki tarafa da koyar ve sonucu iyimser gösterir.

## 1. Proje oluştur

- [ ] Studio'da yeni proje, adı **`sayi_led`**. Arduino kütüphanesinin adı proje adından gelir; beklenen başlık
  `sayi_led_inferencing.h` (aşama 5'te zip'ten doğrularız).
- [ ] Proje **özel** (private) kalsın: veride arkadaşlarının sesi var [8].
- [ ] Dashboard: etiketleme yöntemi tek etiket (one label per data item) [8]. Hedef cihaz (target device) gecikme ve
  bellek tahminlerini belirler [8]: listede Cortex-M4F 80 MHz varsa onu seç (EI'nin anahtar kelime eğitimindeki
  tahminler bu işlemci için [1]; F401 84 MHz'te çalışıyor).

## 2. Veri yükle

- [ ] Data acquisition → yükleme (Upload) simgesi [2].
- [ ] Upload mode **Select a folder** (alt klasörleriyle birlikte alır [2]):
  - `data\board` → kategori **Training** (kartın mikrofonu)
  - `data\raw` → kategori **Training**
  - `data\processed` → **Training**
  - `data\test` → **Test**
- [ ] Etiket yazma: etiket verilmezse dosya adından `^[a-zA-Z0-9\s-_]+` ile çıkarılır [2]. Bizim adlar
  `on_bir.ali_….wav` biçiminde, etiket `on_bir` olur.
- [ ] Yüklemeden sonra etiket listesinde yalnızca 18 etiket olmalı: `sifir` … `on_bes`, `noise`, `unknown`.

## 3. `noise` ve `unknown`

- [ ] `noise`: kendi kayıtların (oda sesi + tetikleyen sesler) ve EI'nin hazır anahtar kelime veri setindeki noise
  örnekleri [3]. Veri seti sayfasındaki indirme bağlantısından zip'i al, **yalnızca noise** örneklerini yükle. EI'nin
  eğitiminde bu dosyalar yüklenirken kendiliğinden etiketleniyor [1]; yükledikten sonra etiketin `noise` olduğunu
  kontrol et. Diğer sınıflar kadar örnek seç: dengeli veri daha iyi çalışır [1]. (Veri setinin noise'ı Microsoft
  MS-SNSD'den, lisansı BSD 3-Clause Clear [3].)
- [ ] `unknown`: yalnızca bizim Türkçe kelimelerimiz. EI'nin `unknown`'ı İngilizce Speech Commands kelimelerinden [3];
  "on" gibi sayılarımıza benzeyen kelimeler içerdiği için **yüklenmez**.

## 4. Impulse

- [ ] Create impulse: **Time series data** (Window size **1000 ms**; Frequency örneklerden hesaplanır, **16000 Hz**
  görünmeli; Zero-pad data açık [4]) → **Audio (MFCC)** → **Classification**. Save Impulse [1].
- [ ] MFCC (insan sesi için referans blok [9]): parametreler varsayılan. **Generate features** → özellik haritasında (feature explorer) sınıflar
  ayrışıyor mu bak; başka kümeye düşen örneği tıklayıp dinle, etiketi yanlışsa düzelt [1]. Sayfanın altındaki işleme
  süresini not et (Cortex-M4F 80 MHz'te 1 sn ses için [1]).
- [ ] Classifier: ağ varsayılan, **Data augmentation açık**: eğitimde örneklere gürültü eklenir, zaman ve frekans
  bantları maskelenir, zaman ekseni bükülür; overfitting'e karşı [1]. Eğitim verisinin %20'si doğrulamaya ayrılır [1].
  Ücretsiz planda iş başına 60 dk hesaplama süresi var [10]; bu veriyle yeter.

## 5. Karışıklık matrisi

- [ ] Eğitim sonunda karışıklık matrisi (confusion matrix) [1]. Özellikle bak:
  - `on` ↔ `on_bir` … `on_bes`: iki kelimeli sayı "on" ile başlar.
  - `bir` ↔ `on_bir`, `iki` ↔ `on_iki`, `uc` ↔ `on_uc`, `dort` ↔ `on_dort`, `bes` ↔ `on_bes`: ikinci kelime tek başına
    bir sayı.
- [ ] Model testing → hepsini sınıflandır (test kümesi = ayrılan arkadaş). Yanlış sınıflanan örnekte `⋮` → Show
  classification ile dinle: etiket mi yanlış, model mi [1].

## 6. Deployment

- [ ] Deployment → **Arduino library** [6].
- [ ] Model optimizations: **Quantized (int8)** + **EON Compiler** [6]. "EON Compiler (RAM optimized)" yalnızca
  Enterprise planında [7]; seçme.
- [ ] Build → zip iner (sonradan Latest build'den de alınır [6]). Kur, derle, yükle (README, "Model"):
  `python tools\add_model.py <zip>`, sonra `firmware\.venv\Scripts\pio run -d firmware -e f401 -t upload`.

## 7. Not al ve bana yaz

- [ ] MFCC işleme süresi (ms) ve gösteriliyorsa RAM.
- [ ] Classifier, int8 + EON: çıkarım süresi (ms), **peak RAM**, **flash** (Dashboard'daki hedefe göre tahmin [5]).
- [ ] Doğrulama ve test doğruluğu; karışıklık matrislerinin ekran görüntüsü (rapor için).

RAM bütçesi (F401CC'de 64 KB): statik 38 KB (33 KB'si ses halkası); DSP, model ve yığına ~27 KB kalır. Sığmazsa
önce model küçültülür (çip F411 ise `-e f411`, 128 KB), en son seçenek 8 kHz (o zaman veri ve model de 8 kHz olur).

## Kaynaklar

1. Edge Impulse, "Keyword spotting" (uçtan uca eğitim): https://docs.edgeimpulse.com/tutorials/end-to-end/keyword-spotting
2. Edge Impulse, "Uploader": https://docs.edgeimpulse.com/studio/projects/data-acquisition/dataset/uploader
3. Edge Impulse, "Keyword spotting" veri seti: https://docs.edgeimpulse.com/datasets/audio/keyword-spotting
4. Edge Impulse, "Impulse design": https://docs.edgeimpulse.com/studio/projects/impulse-design
5. Edge Impulse, "Classification" bloğu: https://docs.edgeimpulse.com/studio/projects/learning-blocks/blocks/classification
6. Edge Impulse, "Deployment": https://docs.edgeimpulse.com/studio/projects/deployment
7. Edge Impulse, "EON Compiler": https://docs.edgeimpulse.com/studio/projects/deployment/eon-compiler
8. Edge Impulse, "Dashboard": https://docs.edgeimpulse.com/studio/projects/dashboard
9. Edge Impulse, "Audio MFCC": https://docs.edgeimpulse.com/studio/projects/processing-blocks/blocks/audio-mfcc
10. Edge Impulse, fiyatlandırma: https://edgeimpulse.com/pricing
11. FFmpeg winget paketi: https://winstall.app/apps/Gyan.FFmpeg ve derlemeler: https://www.gyan.dev/ffmpeg/builds/
