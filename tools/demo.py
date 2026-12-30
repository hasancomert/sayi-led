"""Canlı demo: Enter'a bas ya da karttaki butona bas → kart dinler, tanır, LED'lere yazar; bu araç sonucu yazar.

  python tools/demo.py --port COM5
  python tools/demo.py --port COM5 --save data/demo     duyulan pencereleri de kaydet (tahmin adıyla)
  python tools/demo.py --port COM5 --mic --device 3     yedek mod: kulaklık/PC mikrofonu dinler, kart tanır

Kart PC'siz de çalışır (USB'den güç alması yeter); bu araç yalnızca izlemek için.

Yedek mod (--mic): pencereyi PC keser (record.py'nin PC mikrofonu kaydıyla aynı kural), karta yollar; MFCC + model
yine kartta, sonuç yine kartın LED'lerinde. Model aynı mikrofonla toplanmış veriyle eğitilmeli (README, Yedek mod).
"""
import argparse
import threading
from pathlib import Path

import numpy as np

import audio as A
import link
import record


def format_res(r: dict) -> str:
    rest = " | ".join(f"{label} {conf:.2f}" for label, conf in r["top"][1:])
    times = f"MFCC {r['dsp']} ms + NN {r['nn']} ms"
    if r["num"] >= 0:
        return f"→ {r['num']} ({A.SPOKEN[r['label']]})  LED {r['num']:04b}  güven {r['conf']:.2f}  | {rest} | {times}"
    return f"→ LED değişmedi: {r['label']} {r['conf']:.2f}  | {rest} | {times}"


def keep(folder: Path | None, label: str, w) -> None:
    """--save: duyulan pencere, tahmin adıyla (mikrosaniyeli zaman: önceki çalıştırmanın dosyalarını ezmesin)."""
    if folder and w is not None:
        A.save_wav(folder / f"demo_{record.stamp()}_{label}.wav", np.asarray(w, np.int16))


def mic_capture(board, device: int | None):
    """Yedek mod: PC mikrofonu dinler, kelimeyi keser, kart sınıflandırır. (pencere | None, RES | None)."""
    w = A.listen(record.cued(A.mic_blocks(device)))
    return (None, None) if w is None else (w, board.classify(w))


def mic_loop(board, device: int | None, save: Path | None) -> None:
    print("Yedek mod: kulaklık/PC mikrofonu. Enter: dinle, ● görünce söyle; q + Enter: çık. Karttaki butona basma.")
    while input().strip().lower() != "q":
        try:
            w, r = mic_capture(board, device)
        except link.BoardError as e:
            print(f"kart: {e}; tekrar dene", flush=True)
            continue
        if r is None:
            print("ses gelmedi", flush=True)
            continue
        flags = A.check(w)
        if flags:
            print("uyarı:", ", ".join(flags), flush=True)  # kırpılma: Windows'ta mikrofon seviyesini düşür
        print(format_res(r), flush=True)
        keep(save, r["label"], w)


def main() -> None:
    p = argparse.ArgumentParser(description="Canlı demo: kart dinler, tanır, sonuç burada yazar.")
    p.add_argument("--port", required=True, help="kartın COM portu (ör. COM5)")
    p.add_argument("--save", type=Path, help="duyulan pencereleri bu klasöre kaydet")
    p.add_argument("--mic", action="store_true", help="yedek mod: PC/kulaklık mikrofonu dinler, kart sınıflandırır")
    p.add_argument("--device", type=int, help="--mic ile mikrofon numarası (python tools/record.py --list-devices)")
    args = p.parse_args()
    board = link.Board.open(args.port)
    print("\n".join(board.info))
    board.require_model()
    if args.mic:
        try:
            mic_loop(board, args.device, args.save)
        except (KeyboardInterrupt, EOFError):
            pass
        return
    stop = threading.Event()

    def reader():
        last = None
        while not stop.is_set():
            try:
                item = board.read(0.2)
            except link.FrameError:
                continue
            if item == "GO":
                print("● konuş", flush=True)
            elif item == "TIMEOUT":
                print("ses gelmedi", flush=True)
            elif isinstance(item, tuple) and item[0] == "W":
                last = item[1]
            elif isinstance(item, str) and item.startswith("RES"):
                r = link.parse_res(item)
                print(format_res(r), flush=True)
                keep(args.save, r["label"], None if last is None else np.frombuffer(last, "<i2"))
            elif isinstance(item, str) and item.startswith("ERR"):
                print("kart:", item[4:], flush=True)

    t = threading.Thread(target=reader, daemon=True)
    t.start()
    print("Enter: dinle (karttaki buton da olur), q + Enter: çık")
    try:
        while input().strip().lower() != "q":
            board.send("L")
    except (KeyboardInterrupt, EOFError):
        pass
    stop.set()
    t.join(1)


if __name__ == "__main__":
    main()
