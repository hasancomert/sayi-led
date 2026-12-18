"""Telefon gibi başka kaynaklardan gelen kayıtları 1 sn'lik etiketli pencerelere böler (aşama 3); veri raporu.

  python tools/prepare_dataset.py split data/phone/ayse --speaker "Ayşe"     sayma kayıtları (sıfır…on beş, n tur)
  python tools/prepare_dataset.py split data/phone/ayse/kelimeler.m4a --speaker "Ayşe" --label unknown
  python tools/prepare_dataset.py split data/phone/veli --speaker Veli --out data/test       test kümesi
  python tools/prepare_dataset.py report

Pencereler audio.py'deki kuralla kesilir (PC mikrofonu ve demo ile aynı). Sayma kaydında bulunan kelime sayısı 16'nın
katı değilse (bir sayı kaçmış ya da bölünmüş) dosya bütünüyle atlanır: etiketler kaymasın. Kalite uyarısı olan
pencereler data/processed_kontrol/<etiket>/'e gider: dinle, iyiyse processed/<etiket>/'e taşı. Kontrol klasörü
processed'in dışında, çünkü Studio klasör yüklerken alt klasörleri de alır.
"""
import argparse
import subprocess
from collections import Counter
from pathlib import Path

import numpy as np

import audio as A

ROOT = Path(__file__).resolve().parents[1]
AUDIO_EXT = {".wav", ".m4a", ".mp3", ".ogg", ".opus", ".aac", ".flac", ".amr", ".3gp", ".mp4", ".webm"}
TWO_WORD = ["on_bir", "on_iki", "on_uc", "on_dort", "on_bes"]


def decode(path: Path) -> np.ndarray:
    """Her türlü ses dosyası → 16 kHz mono int16 (ffmpeg). Okunamazsa ValueError."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(A.SR),
           "-f", "s16le", "-acodec", "pcm_s16le", "-"]
    try:
        out = subprocess.run(cmd, capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise SystemExit("ffmpeg bulunamadı. Kur: winget install -e --id Gyan.FFmpeg, sonra yeni bir PowerShell aç.")
    except subprocess.CalledProcessError as e:
        raise ValueError(f"ffmpeg okuyamadı: {e.stderr.decode(errors='replace').strip()}") from e
    return np.frombuffer(out, "<i2").astype(np.int16)


def split_words(x: np.ndarray) -> list[np.ndarray]:
    """Kayıttaki kelimelerin pencereleri, sırayla.

    Pencere alınınca tetik yeniden kurulur: gürültü tabanı pencerenin son 300 ms'sinden (BLANK) ölçülür, arama
    pencerenin hemen sonundan başlar (sayarken aralar kısa olabilir). 3 sn ses yoksa tetik yeniden kurulup aranmaya
    devam edilir.
    """
    words, p = [], 0
    while True:
        seg = x[p:]
        onset = A.find_onset(seg)
        if onset is not None:
            w = A.window(seg, onset)
            if w is None:
                break  # kayıt pencere dolmadan bitti
            words.append(w)
            p += (onset - A.PREROLL) * A.FRAME + A.WIN - A.BLANK * A.FRAME
        elif A.timed_out(seg):
            p += A.TIMEOUT * A.FRAME
        else:
            break  # kayıt bitti
    return words


def sequence_labels(n: int) -> list[str] | None:
    """Sayma kaydının (sıfır…on beş, bir ya da birkaç tur) etiketleri; n 16'nın katı değilse None."""
    return A.LABELS * (n // len(A.LABELS)) if n and n % len(A.LABELS) == 0 else None


def split_file(path: Path, speaker: str, label: str | None, out: Path) -> int:
    """Bir kaydı böler, pencereleri out/<etiket>/ (uyarılıysa <out>_kontrol/<etiket>/) altına yazar; pencere sayısı."""
    words = split_words(decode(path))
    labels = [label] * len(words) if label else sequence_labels(len(words))
    if labels is None:
        print(f"{path.name}: {len(words)} kelime bulundu, 16'nın katı değil; atlandı")
        return 0
    try:
        source = A.speaker_id(path.stem)  # aynı dosya yeniden bölünürse aynı adlar: kopya oluşmaz
    except ValueError:
        source = "kayit"
    flagged = 0
    for i, (lab, w) in enumerate(zip(labels, words)):
        bad = A.check(w)
        folder = (out.with_name(out.name + "_kontrol") if bad else out) / lab
        A.save_wav(folder / A.wav_name(lab, speaker, f"{source}_{i:03d}"), w)
        flagged += bool(bad)
    print(f"{path.name}: {len(words)} kelime, {flagged} tanesi {out.name}_kontrol'de")
    return len(words)


def counts(folder: Path) -> Counter:
    """folder/<etiket>/*.wav: (etiket, konuşmacı) → adet."""
    names = [p.name.split(".") for p in folder.glob("*/*.wav")]
    return Counter((n[0], n[1].split("_")[0]) for n in names)


def durations(root: Path) -> dict[str, tuple[int, int, int, int]]:
    """İki kelimeli sayılar (root'un bütün alt klasörleri, kontrol dahil): adet, medyan ms, en uzun ms, sona dayanan."""
    result = {}
    for label in TWO_WORD:
        files = list(root.glob(f"*/{label}/*.wav"))
        if files:
            ws = [A.load_wav(p) for p in files]
            ms = [A.word_ms(w) for w in ws]
            cut = sum("sonda ses var" in A.check(w) for w in ws)
            result[label] = (len(ms), int(np.median(ms)), max(ms), cut)
    return result


def report(root: Path) -> None:
    for sub in ("board", "raw", "processed", "test"):  # board: kartın mikrofonu (asıl veri)
        c = counts(root / sub)
        print(f"\n{root / sub}")
        if not c:
            print("  (boş)")
            continue
        speakers = sorted({s for _, s in c})
        print(f"  {'etiket':<8}" + "".join(f"{s[:8]:>9}" for s in speakers) + f"{'toplam':>9}")
        for label in A.SPOKEN:
            row = [c[(label, s)] for s in speakers]
            print(f"  {label:<8}" + "".join(f"{n:>9}" for n in row) + f"{sum(row):>9}")
    waiting = len(list(root.glob("*_kontrol/*/*.wav")))
    if waiting:
        print(f"\nKontrol klasörlerinde {waiting} pencere bekliyor: dinle, iyiyse etiket klasörüne taşı, değilse sil.")
    d = durations(root)
    if d:
        print("\nİki kelimeli sayılar     adet  medyan ms  en uzun ms  sona dayanan")
        for label, (n, median, longest, cut) in d.items():
            print(f"  {label:<20}{n:>6}{median:>11}{longest:>12}{cut:>14}")
        if any(cut for *_, cut in d.values()):
            print("Uyarı (R7): sona dayanan pencereler 1 sn'ye sığmamış olabilir (ya da sonraki kelime erken başlamış). "
                  "Dinle; çoksa pencereyi 1,2–1,5 sn yapmayı RAM'e göre değerlendiririz.")


def main() -> None:
    p = argparse.ArgumentParser(description="Kayıtları 1 sn'lik etiketli pencerelere böl; veri raporu.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split", help="kayıtları böl")
    s.add_argument("source", type=Path, help="ses dosyası ya da klasör")
    s.add_argument("--speaker", type=A.speaker_id, required=True, help="konuşmacı adı")
    s.add_argument("--label", choices=list(A.SPOKEN), help="tek etiketli kayıt (ör. unknown); yoksa sayma kaydı")
    s.add_argument("--out", type=Path, default=ROOT / "data" / "processed", help="çıktı (varsayılan data/processed)")
    r = sub.add_parser("report", help="etiket × konuşmacı sayıları, iki kelimeli sayıların süreleri")
    r.add_argument("--root", type=Path, default=ROOT / "data", help="veri klasörü (varsayılan data)")
    args = p.parse_args()

    if args.cmd == "report":
        report(args.root)
        return
    src = args.source
    files = sorted(f for f in src.iterdir() if f.suffix.lower() in AUDIO_EXT) if src.is_dir() else [src]
    total = 0
    for f in files:
        try:
            total += split_file(f, args.speaker, args.label, args.out)
        except ValueError as e:
            print(f"{f.name}: {e}; atlandı")
    print(f"Toplam {total} pencere → {args.out}")


if __name__ == "__main__":
    main()
