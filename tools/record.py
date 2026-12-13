"""PC mikrofonuyla etiketli 1 sn'lik kayıt (aşama 2'). Pencere audio.listen ile kesilir: demodakiyle aynı kural.

  python tools/record.py --speaker "Ayşe Nur"           16 sayı × 30, karışık sırayla
  python tools/record.py --speaker ali --labels on,on_bir --count 40
  python tools/record.py --speaker ali --unknown        sayı olmayan kelimeler (etiket unknown)
  python tools/record.py --speaker ali --labels noise   alkış, vurma gibi tetikleyen sesler (etiket noise)
  python tools/record.py --speaker ali --noise 120      120 sn ortam sesi, tetiksiz 1 sn'lik parçalar

Yarıda bırakılırsa aynı komut kaldığı yerden sürer (klasördeki dosyalar sayılır).
"""
import argparse
import itertools
import random
from datetime import datetime
from pathlib import Path

import numpy as np

import audio as A

ROOT = Path(__file__).resolve().parents[1]


def plan_items(root: Path, speaker: str, labels: list[str], count: int, seed: int | None = None) -> list[str]:
    """Her etiketi bu konuşmacının mevcut dosyalarıyla count'a tamamlayacak kadar etiket, karışık sırada."""
    items = []
    for label in labels:
        have = len(list((Path(root) / label).glob(f"{label}.{speaker}_*.wav")))
        items += [label] * max(0, count - have)
    random.Random(seed).shuffle(items)
    return items


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]


def cued(blocks):
    """Tetik açılınca (ilk 300 ms dolunca) "konuş" yazar: daha erken başlayan kelime gürültü tabanına karışırdı."""
    got = 0
    for block in blocks:
        got += len(block)
        if got - len(block) < A.BLANK * A.FRAME <= got:
            print("  ● konuş", flush=True)
        yield block


def play(w: np.ndarray) -> None:
    import sounddevice as sd

    sd.play(w, A.SR)
    sd.wait()


def record_items(args, labels: list[str]) -> int:
    items = plan_items(args.out, args.speaker, labels, args.count)
    words = itertools.cycle(A.UNKNOWN_WORDS)
    if args.unknown:  # kelimeler sırayla döner, yarıda kalan oturum kaldığı kelimeden sürer
        words = itertools.islice(words, args.count - len(items), None)
    print(f"Konuşmacı {args.speaker}: {len(items)} kayıt kaldı → {args.out}")
    saved = 0
    for i, label in enumerate(items, 1):
        word = next(words) if args.unknown else None
        text = word or A.SPOKEN[label]
        while True:
            if input(f"[{i}/{len(items)}] «{text}»: Enter'a bas, ● görünce söyle (q=çık) ").strip().lower() == "q":
                return saved
            w = A.listen(cued(A.mic_blocks(args.device)))
            if w is None:
                print("  ses gelmedi, tekrar")
                continue
            flags = A.check(w)
            if flags:
                print("  uyarı:", ", ".join(flags))
            if args.play:
                play(w)
            if flags or args.play:
                answer = input("  Enter=kaydet  t=tekrar  a=atla  q=çık ").strip().lower()
                if answer == "q":
                    return saved
                if answer == "a":
                    break
                if answer:
                    continue
            tag = stamp() + (f"_{A.speaker_id(word)}" if word else "")
            A.save_wav(args.out / label / A.wav_name(label, args.speaker, tag), w)
            saved += 1
            break
    return saved


def record_noise(args) -> int:
    """Tetiksiz ortam sesi: kesintisiz kayıt 1 sn'lik parçalara bölünür (etiket noise)."""
    print(f"{args.noise} sn ortam sesi kaydediliyor: konuşma, oda olduğu gibi kalsın (fan, klavye, uzak sesler).")
    buf, saved, tag = np.zeros(0, np.int16), 0, stamp()
    for block in A.mic_blocks(args.device):
        buf = np.concatenate([buf, block])
        while len(buf) >= A.WIN and saved < args.noise:
            w = A.window(buf[:A.WIN], A.PREROLL)  # tetik yok: parçanın kendisi, DC'si çıkarılmış
            A.save_wav(args.out / "noise" / A.wav_name("noise", args.speaker, f"{tag}_{saved:03d}"), w)
            buf, saved = buf[A.WIN:], saved + 1
        if saved >= args.noise:
            return saved
    return saved


def main() -> None:
    p = argparse.ArgumentParser(description="PC mikrofonuyla etiketli 1 sn'lik kayıt.")
    p.add_argument("--speaker", type=A.speaker_id, help="konuşmacı adı (dosya adına ASCII olarak girer)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--labels", default=",".join(A.LABELS), help="virgülle etiketler (varsayılan: 16 sayı)")
    mode.add_argument("--unknown", action="store_true", help="sayı olmayan kelimeler (etiket unknown)")
    mode.add_argument("--noise", type=int, metavar="SANİYE", help="tetiksiz ortam sesi (etiket noise)")
    p.add_argument("--count", type=int, default=30, help="etiket başına kayıt (varsayılan 30)")
    p.add_argument("--no-play", dest="play", action="store_false", help="kaydı dinletme")
    p.add_argument("--device", type=int, help="mikrofon numarası (--list-devices)")
    p.add_argument("--list-devices", action="store_true", help="ses aygıtlarını listele")
    p.add_argument("--out", type=Path, default=ROOT / "data" / "raw", help="kayıt klasörü (varsayılan data/raw)")
    args = p.parse_args()

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return
    if not args.speaker:
        p.error("--speaker gerekli")
    labels = ["unknown"] if args.unknown else args.labels.split(",")
    unknown_labels = [label for label in labels if label not in A.SPOKEN]
    if unknown_labels:
        p.error(f"bilinmeyen etiket: {', '.join(unknown_labels)} (geçerli: {', '.join(A.SPOKEN)})")
    try:
        saved = record_noise(args) if args.noise else record_items(args, labels)
    except KeyboardInterrupt:
        print("\nYarıda kesildi; kaydedilenler duruyor, aynı komutla kaldığın yerden sürer.")
        return
    print(f"Bitti: {saved} kayıt.")


if __name__ == "__main__":
    main()
