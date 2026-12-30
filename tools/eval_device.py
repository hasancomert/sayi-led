"""Cihaz testi (aşama 6): kartın tanıdığını beklenenle karşılaştırır; CSV, sınıf başına doğruluk, karışıklık matrisi.

  python tools/eval_device.py --port COM5 --speaker "Hasan"             canlı: her sayı 3 kez, karışık sırayla
  python tools/eval_device.py --port COM5 --speaker ali --count 5 --labels on,on_bir,bir,unknown
  python tools/eval_device.py --port COM5 --wav data/test               statik: WAV'lar karta gönderilir
  python tools/eval_device.py --port COM5 --speaker ali --mic --device 3   yedek mod: kulaklık/PC mikrofonu

Canlı testte duyulan pencereler data/eval/<etiket>/'e (yedek modda data/eval_pc/) kaydedilir (etiketli yeni veri;
EI'ye test olarak da yüklenebilir). Sonuçlar aynı klasörde <canli|pc|wav>-<zaman>.csv.
"""
import argparse
import csv
import itertools
import random
from collections import Counter
from datetime import datetime
from pathlib import Path

import audio as A
import demo
import link
import record

ROOT = Path(__file__).resolve().parents[1]
COLUMNS = ["zaman", "kaynak", "beklenen", "tahmin", "guven", "sayi", "dogru", "led_dogru", "ikinci", "ikinci_guven",
           "ucuncu", "ucuncu_guven", "dsp_ms", "nn_ms", "dosya"]


def row(expected: str, r: dict, source: str = "canli", file: str = "") -> dict:
    """led_dogru: LED'lerde görünen doğru mu (sayıysa o sayı; noise/unknown ise LED değişmemeli)."""
    want = A.LABELS.index(expected) if expected in A.LABELS else -1
    (l2, c2), (l3, c3) = r["top"][1], r["top"][2]
    return {"zaman": datetime.now().isoformat(timespec="seconds"), "kaynak": source, "beklenen": expected,
            "tahmin": r["label"], "guven": f"{r['conf']:.2f}", "sayi": r["num"], "dogru": int(r["label"] == expected),
            "led_dogru": int(r["num"] == want), "ikinci": l2, "ikinci_guven": f"{c2:.2f}", "ucuncu": l3,
            "ucuncu_guven": f"{c3:.2f}", "dsp_ms": r["dsp"], "nn_ms": r["nn"], "dosya": str(file)}


def order(labels) -> list[str]:
    known = list(A.SPOKEN)
    return sorted(set(labels), key=lambda x: (known.index(x) if x in known else len(known), x))


def code(label: str) -> str:
    return str(A.LABELS.index(label)) if label in A.LABELS else {"noise": "N", "unknown": "U"}.get(label, label[:3])


def confusion(rows: list[dict]) -> str:
    """Satır: beklenen, sütun: tahmin (sayılar rakamla, noise N, unknown U)."""
    labels = order([r["beklenen"] for r in rows] + [r["tahmin"] for r in rows])
    c = Counter((r["beklenen"], r["tahmin"]) for r in rows)
    lines = [" " * 9 + "".join(f"{code(t):>4}" for t in labels)]
    for b in labels:
        lines.append(f"{b:<9}" + "".join(f"{c[(b, t)] or '.':>4}" for t in labels))
    return "\n".join(lines)


def summarize(rows: list[dict]) -> str:
    n = len(rows)
    ok, led = sum(r["dogru"] for r in rows), sum(r["led_dogru"] for r in rows)
    low = sum(r["sayi"] == -1 and r["tahmin"] in A.LABELS for r in rows)
    dsp, nn = (sum(int(r[k]) for r in rows) / n for k in ("dsp_ms", "nn_ms"))
    out = [f"{n} deneme: {ok} doğru (%{100 * ok / n:.0f}). LED'de doğru sonuç: {led} (%{100 * led / n:.0f}).",
           f"Eşik altı: {low} (sayı tahmin edildi ama güven düşük, LED değişmedi).",
           f"Ortalama süre: MFCC {dsp:.0f} ms + NN {nn:.0f} ms.", "", "Sınıf       n  doğru     %"]
    for label in order(r["beklenen"] for r in rows):
        rs = [r for r in rows if r["beklenen"] == label]
        k = sum(r["dogru"] for r in rs)
        out.append(f"{label:<9}{len(rs):>4}{k:>7}{100 * k / len(rs):>6.0f}")
    pairs = Counter((r["beklenen"], r["tahmin"]) for r in rows if not r["dogru"]).most_common(8)
    if pairs:
        out += ["", "En sık karışanlar (beklenen → tahmin):"] + [f"  {b} → {t}: {k}" for (b, t), k in pairs]
    return "\n".join(out + ["", "Karışıklık matrisi (satır: beklenen, sütun: tahmin):", confusion(rows)])


def live(args, board) -> list[dict]:
    """Canlı test; args.mic: PC mikrofonu dinler (demo.mic_capture), yoksa kartın mikrofonu (L)."""
    source = "pc" if args.mic else "canli"
    items = args.labels.split(",") * args.count
    random.Random(args.seed).shuffle(items)
    words = itertools.cycle(A.UNKNOWN_WORDS)
    rows = []
    try:
        for i, label in enumerate(items, 1):
            text = next(words) if label == "unknown" else A.SPOKEN[label]
            while True:
                answer = input(f"[{i}/{len(items)}] «{text}»: Enter'a bas, ● görünce söyle (a=atla, q=bitir) ")
                if answer.strip().lower() == "q":
                    return rows
                if answer.strip().lower() == "a":
                    break
                try:
                    if args.mic:
                        w, r = demo.mic_capture(board, args.device)
                    else:
                        w, r = board.capture("L", on_go=lambda: print("  ● konuş", flush=True))
                except link.BoardError as e:
                    print(f"  kart: {e}; tekrar")
                    continue
                if w is None or r is None:
                    print("  ses gelmedi, tekrar")
                    continue
                rel = Path(label) / A.wav_name(label, args.speaker, record.stamp())
                A.save_wav(args.out / rel, w)
                rows.append(row(label, r, source, rel.as_posix()))
                print(f"  {'✓' if r['label'] == label else '✗'} {demo.format_res(r)}")
                break
    except KeyboardInterrupt:
        print("\nYarıda kesildi; o ana kadarki sonuçlar yazılıyor.")
    return rows


def wav_files(path: Path) -> list[Path]:
    return [path] if path.is_file() else sorted(path.rglob("*.wav"))


def static(paths: list[Path], board) -> list[dict]:
    rows = []
    for p in paths:
        try:
            w = A.load_wav(p)
        except ValueError as e:
            print(f"{e}; atlandı")
            continue
        if len(w) != A.WIN:
            print(f"{p.name}: 1 sn değil; atlandı")
            continue
        try:
            r = board.classify(w)
        except link.BoardError as e:
            print(f"{p.name}: kart: {e}")
            continue
        rows.append(row(p.name.split(".")[0], r, "wav", str(p)))
        print(f"{'✓' if rows[-1]['dogru'] else '✗'} {p.name}: {demo.format_res(r)}")
    return rows


def save_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:  # utf-8-sig: Excel Türkçe karakterleri doğru açar
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    p = argparse.ArgumentParser(description="Cihaz testi: doğruluk, karışıklık matrisi, CSV.")
    p.add_argument("--port", required=True, help="kartın COM portu (ör. COM5)")
    p.add_argument("--speaker", type=A.speaker_id, help="konuşmacı (canlı test)")
    p.add_argument("--count", type=int, default=3, help="etiket başına deneme (varsayılan 3)")
    p.add_argument("--labels", default=",".join(A.LABELS), help="virgülle etiketler (varsayılan: 16 sayı)")
    p.add_argument("--wav", type=Path, help="statik test: WAV dosyası ya da klasör (ör. data/test)")
    p.add_argument("--mic", action="store_true", help="yedek mod: PC/kulaklık mikrofonu dinler, kart sınıflandırır")
    p.add_argument("--device", type=int, help="--mic ile mikrofon numarası (python tools/record.py --list-devices)")
    p.add_argument("--out", type=Path, help="çıktı klasörü (varsayılan data/eval, --mic ile data/eval_pc)")
    args = p.parse_args()
    args.seed = None
    args.out = args.out or ROOT / "data" / ("eval_pc" if args.mic else "eval")
    if not args.wav and not args.speaker:
        p.error("canlı test için --speaker gerekli (ya da --wav)")
    if args.wav and args.mic:
        p.error("--wav ile --mic birlikte olmaz")
    bad = [label for label in args.labels.split(",") if label not in A.SPOKEN]
    if bad:
        p.error(f"bilinmeyen etiket: {', '.join(bad)}")
    board = link.Board.open(args.port)
    print("\n".join(board.info))
    board.require_model()
    rows = static(wav_files(args.wav), board) if args.wav else live(args, board)
    if not rows:
        print("Sonuç yok.")
        return
    path = args.out / f"{'wav' if args.wav else 'pc' if args.mic else 'canli'}-{record.stamp()}.csv"
    save_csv(rows, path)
    print("\n" + summarize(rows) + f"\n\nCSV: {path}")


if __name__ == "__main__":
    main()
