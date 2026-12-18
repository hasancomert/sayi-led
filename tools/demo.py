"""Canlı demo: Enter'a bas ya da karttaki butona bas → kart dinler, tanır, LED'lere yazar; bu araç sonucu yazar.

  python tools/demo.py --port COM5
  python tools/demo.py --port COM5 --save data/demo     duyulan pencereleri de kaydet (tahmin adıyla)

Kart PC'siz de çalışır (USB'den güç alması yeter); bu araç yalnızca izlemek için.
"""
import argparse
import threading
from pathlib import Path

import audio as A
import link


def format_res(r: dict) -> str:
    rest = " | ".join(f"{label} {conf:.2f}" for label, conf in r["top"][1:])
    times = f"MFCC {r['dsp']} ms + NN {r['nn']} ms"
    if r["num"] >= 0:
        return f"→ {r['num']} ({A.SPOKEN[r['label']]})  LED {r['num']:04b}  güven {r['conf']:.2f}  | {rest} | {times}"
    return f"→ LED değişmedi: {r['label']} {r['conf']:.2f}  | {rest} | {times}"


def main() -> None:
    p = argparse.ArgumentParser(description="Canlı demo: kart dinler, tanır, sonuç burada yazar.")
    p.add_argument("--port", required=True, help="kartın COM portu (ör. COM5)")
    p.add_argument("--save", type=Path, help="duyulan pencereleri bu klasöre kaydet")
    args = p.parse_args()
    board = link.Board.open(args.port)
    print("\n".join(board.info))
    board.require_model()
    stop = threading.Event()

    def reader():
        last, n = None, 0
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
                if args.save and last is not None:
                    n += 1
                    import numpy as np

                    A.save_wav(args.save / f"demo_{n:03d}_{r['label']}.wav", np.frombuffer(last, "<i2"))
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
