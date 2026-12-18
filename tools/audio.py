"""Ortak ses işleme: tetik + ön tamponla 1 sn'lik pencere, kalite denetimi, WAV ve dosya adları.

record.py (PC mikrofonu), prepare_dataset.py (telefon kayıtları) ve demo.py aynı fonksiyonlardan geçer: eğitim verisi
ile çıkarımın penceresi aynı kuralla kesilir. Tetik nedenseldir (her karar yalnızca o ana kadarki örneklere bakar),
bu yüzden canlı akışta ve kayıtlı dosyada aynı sonucu verir.
"""
import re
import unicodedata
import wave
from pathlib import Path
from typing import Iterable, Iterator

import numpy as np

SR = 16000          # örnekleme hızı (Hz)
WIN = 16000         # pencere: 1 sn
FRAME = 160         # çerçeve: 10 ms
PREROLL = 12        # ön tampon: tetikten önceki 120 ms de pencereye girer (kelimenin yumuşak başı kesilmesin)
BLANK = 30          # ilk 300 ms tetik kapalı, gürültü tabanı bu çerçevelerden ölçülür (Enter'ın tıkırtısı sayılmaz)
TIMEOUT = 300       # tetik açıldıktan sonra 3 sn ses gelmezse vazgeç
K = 8.0             # eşik = K × gürültü tabanı (enerji oranı; ≈ 9 dB)
MIN_RMS = 100       # eşiğin alt sınırı (RMS): çok sessiz odada fan ya da nefes tetiklemesin
CONSEC = 3          # eşiği art arda aşması gereken çerçeve sayısı (tek bir çıtırtı tetiklemesin)
NOISE_ALPHA = 0.05  # eşiği aşmayan çerçevelerle gürültü tabanı bu oranla güncellenir

LABELS = ["sifir", "bir", "iki", "uc", "dort", "bes", "alti", "yedi", "sekiz", "dokuz",
          "on", "on_bir", "on_iki", "on_uc", "on_dort", "on_bes"]
SPOKEN = {  # etiket → ekranda okunacak metin
    "sifir": "sıfır", "bir": "bir", "iki": "iki", "uc": "üç", "dort": "dört", "bes": "beş", "alti": "altı",
    "yedi": "yedi", "sekiz": "sekiz", "dokuz": "dokuz", "on": "on", "on_bir": "on bir", "on_iki": "on iki",
    "on_uc": "on üç", "on_dort": "on dört", "on_bes": "on beş",
    "noise": "(kelime değil: alkış, masaya vurma, öksürük…)", "unknown": "(sayı olmayan bir kelime)",
}
UNKNOWN_WORDS = [  # unknown sınıfı: önce sayılara benzeyenler (model bunları reddetmeyi öğrensin), sonra sıradanlar
    "onur", "bira", "ikiz", "üçgen", "beşik", "altın", "yedek", "sekme", "dokunmak", "sıfat",
    "merhaba", "evet", "hayır", "masa", "kalem", "kitap", "deniz", "araba",
]


def frame_energy(x: np.ndarray) -> np.ndarray:
    """Tam 10 ms'lik çerçevelerin enerjisi: ortalaması çıkarılmış ortalama kare (DC kayması enerji sayılmaz).

    Kartın C kodundaki gibi tamsayıyla, (n·Σx² − (Σx)²) / n²: iki taraf bit bit aynı sonucu verir.
    """
    n = len(x) // FRAME
    f = np.asarray(x[:n * FRAME], dtype=np.int64).reshape(n, FRAME)
    return (FRAME * (f * f).sum(axis=1) - f.sum(axis=1) ** 2) / float(FRAME * FRAME)


def find_onset(x: np.ndarray) -> int | None:
    """Kelimenin başladığı çerçeve; x tetiğin kurulduğu andan başlar. Bulunamazsa (ya da henüz yoksa) None.

    Gürültü tabanı ilk BLANK çerçevenin medyanıdır (tek bir tıkırtı medyanı oynatmaz). Sonraki TIMEOUT çerçevede
    enerjisi max(K × taban, MIN_RMS²)'yi CONSEC kez art arda aşan ilk çerçeve döner. Eşiği aşmayan çerçeveler tabanı
    yavaşça günceller: otomatik kazanç sessizlikte gürültüyü büyütebilir.
    """
    return first_onset(frame_energy(x))


def first_onset(e: np.ndarray) -> int | None:
    """find_onset'in çerçeve enerjileri üzerinden çalışan çekirdeği (kartta firmware/src/trigger.c'deki trig_feed)."""
    if len(e) <= BLANK:
        return None
    floor = float(np.median(e[:BLANK]))
    run = 0
    for i in range(BLANK, min(len(e), BLANK + TIMEOUT)):
        if e[i] > max(K * floor, MIN_RMS ** 2):
            run += 1
            if run == CONSEC:
                return i - CONSEC + 1
        else:
            run = 0
            floor += NOISE_ALPHA * (e[i] - floor)
    return None


def timed_out(x: np.ndarray) -> bool:
    """Tetik kurulalı 3,3 sn (BLANK + TIMEOUT) geçti ve kelime yok."""
    return len(x) >= (BLANK + TIMEOUT) * FRAME and find_onset(x) is None


def window(x: np.ndarray, onset: int) -> np.ndarray | None:
    """Tetikten PREROLL çerçeve önce başlayan 1 sn'lik pencere, DC'si (pencere ortalaması) çıkarılmış. Örnek yetmezse None."""
    w = np.asarray(x[(onset - PREROLL) * FRAME:][:WIN], dtype=np.int32)
    if len(w) < WIN:
        return None
    return np.clip(w - int(round(w.mean())), -32768, 32767).astype(np.int16)


def listen(blocks: Iterable[np.ndarray]) -> np.ndarray | None:
    """Canlı akıştaki ilk kelimenin penceresi; pencere dolar dolmaz döner. Zaman aşımında None."""
    buf = np.zeros(0, np.int16)
    for block in blocks:
        buf = np.concatenate([buf, np.asarray(block, np.int16).reshape(-1)])
        onset = find_onset(buf)
        if onset is not None:
            w = window(buf, onset)
            if w is not None:
                return w
        elif timed_out(buf):
            return None
    return None


def check(w: np.ndarray) -> list[str]:
    """Pencerenin kalite sorunları; boş liste = temiz."""
    e = frame_energy(w)
    flags = []
    if np.count_nonzero(np.abs(w.astype(np.int32)) >= 32000) >= 5:
        flags.append("kırpılma")
    if e.max() < (2 * MIN_RMS) ** 2:
        flags.append("çok sessiz")
    if e[-5:].mean() > max(0.1 * e.max(), MIN_RMS ** 2):
        flags.append("sonda ses var")  # kelime pencereye sığmadı ya da sonraki kelime başladı
    return flags


def word_ms(w: np.ndarray) -> int:
    """Penceredeki sesin süresi (ms). Taban ön tamponun başından (PREROLL-2 çerçeve), eşik tetikteki gibi."""
    e = frame_energy(w)
    loud = np.flatnonzero(e > max(K * float(np.median(e[:PREROLL - 2])), MIN_RMS ** 2))
    return int(loud[-1] - loud[0] + 1) * FRAME * 1000 // SR if len(loud) else 0


def speaker_id(name: str) -> str:
    """Konuşmacı adı → dosya adına girecek küçük harf ASCII ("Ayşe Nur" → "aysenur")."""
    ascii_name = unicodedata.normalize("NFKD", name.replace("ı", "i")).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]", "", ascii_name.lower())
    if not s:
        raise ValueError(f"adda harf ya da rakam yok: {name!r}")
    return s


def wav_name(label: str, speaker: str, tag: str) -> str:
    """Edge Impulse etiketi dosya adının noktaya kadarki kısmından alır: "on_bir.ali_x1.wav" → on_bir."""
    return f"{label}.{speaker}_{tag}.wav"


def save_wav(path: Path, w: np.ndarray) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(np.asarray(w, "<i2").tobytes())


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (1, 2, SR):
            raise ValueError(f"{path}: 16 kHz mono 16 bit değil")
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.int16)


def mic_blocks(device: int | None = None) -> Iterator[np.ndarray]:
    """PC mikrofonundan 50 ms'lik int16 bloklar, sonsuz. Üretici kapanınca (listen dönünce) mikrofon da kapanır."""
    import sounddevice as sd  # yalnızca burada: testler ve prepare_dataset mikrofonsuz çalışsın

    try:
        stream = sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=5 * FRAME, device=device)
        stream.start()
    except Exception as e:  # PortAudio hataları farklı türlerde gelir
        raise SystemExit(f"Mikrofon {SR} Hz mono açılamadı: {e}\n"
                         "Aygıtları görmek için --list-devices, birini seçmek için --device N.") from e
    try:
        while True:
            data, _ = stream.read(5 * FRAME)
            yield data[:, 0].copy()
    finally:
        stream.close()
