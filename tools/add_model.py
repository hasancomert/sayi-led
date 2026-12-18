"""Edge Impulse'tan inen Arduino kütüphanesini (zip) firmware/lib/'e kurar, firmware/src/model.h'yi yazar.

  python tools/add_model.py ei-sayi_led-arduino-1.0.1.zip

Firmware modeli model.h üzerinden bulur (classify.cpp): EI proje adı ne olursa olsun başlık doğru eklenir. Önceki model
(firmware/lib/*_inferencing) silinir. Sonra derleyip yükle (README, "Model").
"""
import argparse
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]


def install(zip_path: Path, lib_root: Path = ROOT / "firmware" / "lib",
            model_h: Path = ROOT / "firmware" / "src" / "model.h") -> str:
    """Kütüphaneyi lib_root/<proje>_inferencing/ altına açar (zip'te üst klasör olsa da olmasa da); adını döndürür."""
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        heads = [n for n in names if re.fullmatch(r"([^/]+/)?src/[^/]+_inferencing\.h", n)]
        if len(heads) != 1:
            raise SystemExit(f"{zip_path}: içinde tek bir src/<proje>_inferencing.h olmalı ({len(heads)} var). "
                             "Edge Impulse → Deployment → Arduino library ile indirilen zip mi?")
        prefix = heads[0][:heads[0].index("src/")]
        name = PurePosixPath(heads[0]).stem
        dest = Path(lib_root) / name
        files = {}  # hedef yol → zip'teki ad; önce hepsi denetlenir, sonra yazılır (reddedilen zip hiçbir şeyi bozmaz)
        for n in names:
            if n.startswith(prefix) and not n.endswith("/"):
                target = dest / n[len(prefix):]
                if not target.resolve().is_relative_to(dest.resolve()):  # "..", "/..." ve Windows'ta "C:/..." dışarı yazamaz
                    raise SystemExit(f"zip'te güvensiz yol: {n}")
                files[target] = n
        for old in Path(lib_root).glob("*_inferencing"):
            shutil.rmtree(old)
        for target, n in files.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(n))
    model_h = Path(model_h)
    model_h.parent.mkdir(parents=True, exist_ok=True)
    model_h.write_text(f"// tools/add_model.py yazdı ({Path(zip_path).name}): Edge Impulse kütüphanesi\n"
                       f"#include <{name}.h>\n", encoding="utf-8")
    return name


def main() -> None:
    p = argparse.ArgumentParser(description="Edge Impulse Arduino kütüphanesini firmware'e ekle.")
    p.add_argument("zip", type=Path, help="EI'den inen zip (Deployment → Arduino library)")
    args = p.parse_args()
    name = install(args.zip)
    print(f"Kuruldu: firmware/lib/{name}/, firmware/src/model.h yazıldı.\n"
          "Derle ve yükle (DFU modunda): firmware\\.venv\\Scripts\\pio run -d firmware -e f401 -t upload")


if __name__ == "__main__":
    main()
