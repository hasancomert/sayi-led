"""Kartla USB seri bağlantı: komutlar, satırlar ve çerçeveler (firmware/src/frame.h ile aynı biçim).

  python tools/link.py --list                 COM portlarını listeler
  python tools/link.py --port COM5            kartın bilgi satırları (çip, RAM, model)
  python tools/link.py --port COM5 level      mikrofon seviyesi, Ctrl+C ile çık

Çerçeve: A5 5A | tür (1) | uzunluk (u16 LE) | veri | CRC32 (u32 LE, zlib; tür + uzunluk + veri). Kart → PC metin
satırları: GO (konuş), TIMEOUT, RES ..., ERR ..., OK, mem: ..., seviye ..., merhaba/cip/model (bilgi).
"""
import argparse
import math
import re
import struct
import time
import zlib

import numpy as np

SYNC = b"\xa5\x5a"
BAUD = 115200  # USB CDC'de önemsiz


class BoardError(Exception):
    """Kart hata satırı (ERR ...) yolladı ya da yanıt vermedi."""


class FrameError(BoardError):
    """Çerçevenin CRC'si tutmadı (USB'de veri kaybı): öğe tekrarlanır."""


def encode(kind: bytes, payload: bytes) -> bytes:
    head = kind + struct.pack("<H", len(payload))
    return SYNC + head + payload + struct.pack("<I", zlib.crc32(head + payload))


def parse_res(line: str) -> dict:
    """'RES on_uc 0.91 13 | on 0.05 | uc 0.02 | dsp 210 nn 12' → sözlük (num −1: LED'lere yazılmadı)."""
    parts = [p.split() for p in line[3:].split("|")]
    label, conf, num = parts[0][0], float(parts[0][1]), int(parts[0][2])
    top = [(label, conf)] + [(p[0], float(p[1])) for p in parts[1:3]]
    return {"label": label, "conf": conf, "num": num, "top": top, "dsp": int(parts[3][1]), "nn": int(parts[3][3])}


def level_line(line: str) -> str:
    """'seviye rms=.. tepe=.. dc=..' → çubuk. rms −60…0 dBFS arası 40 karakter; dc ADC sayımından volta."""
    v = {k: int(n) for k, n in re.findall(r"(\w+)=(-?\d+)", line)}
    db = 20 * math.log10(max(v["rms"], 1) / 32768)
    n = max(0, min(40, round(40 * (1 + db / 60))))
    clip = "  KIRPILMA" if "KIRPILMA" in line else ""
    return f"{'#' * n:<40} rms {v['rms']:5d} ({db:5.1f} dBFS)  tepe {v['tepe']:5d}  dc {v['dc'] * 3.3 / 4095:.2f} V{clip}"


class Board:
    """Karta bağlantı. ser: pyserial Serial ya da aynı read/write/in_waiting/reset_input_buffer'ı sunan nesne."""

    def __init__(self, ser):
        self.ser = ser
        self.buf = bytearray()
        self.info: list[str] = []

    @classmethod
    def open(cls, port: str) -> "Board":
        import serial  # yalnızca burada: testler ve diğer araçlar pyserial'sız çalışsın

        try:
            ser = serial.Serial(port, BAUD, timeout=0.05)
        except serial.SerialException as e:
            raise SystemExit(f"{port} açılamadı: {e}\nPortları görmek için: python tools/link.py --list") from e
        board = cls(ser)
        try:
            board.hello()
        except BoardError as e:
            raise SystemExit(f"{port}: {e}") from e
        return board

    def send(self, cmd: str) -> None:
        self.ser.write(cmd.encode("ascii"))

    def drain(self) -> None:
        """Portta bekleyen eski veriyi at (ör. butonla başlamış bir dinlemenin satırları)."""
        self.buf.clear()
        self.ser.reset_input_buffer()

    def _parse(self):
        b = self.buf
        while True:
            if b[:2] == SYNC:
                if len(b) < 5:
                    return None
                n = struct.unpack_from("<H", b, 3)[0]
                if len(b) < 9 + n:
                    return None
                body, crc = bytes(b[2:5 + n]), struct.unpack_from("<I", b, 5 + n)[0]
                del b[:9 + n]
                if zlib.crc32(body) != crc:
                    raise FrameError("çerçeve bozuk (CRC)")
                return chr(body[0]), body[3:]
            if b[:1] == SYNC[:1] and len(b) < 2:
                return None
            i = b.find(b"\n")
            if i < 0:
                return None
            line = bytes(b[:i]).decode("utf-8", "replace").strip()
            del b[:i + 1]
            if line:
                return line

    def read(self, timeout: float):
        """Sıradaki satır (str) ya da çerçeve ((tür, veri)); timeout'ta None."""
        deadline = time.monotonic() + timeout
        while True:
            item = self._parse()
            if item is not None:
                return item
            if time.monotonic() >= deadline:
                return None
            self.buf += self.ser.read(self.ser.in_waiting or 1)

    def _wait(self, timeout: float, want):
        """want(item) True dönene kadar oku; ERR satırında BoardError."""
        deadline = time.monotonic() + timeout
        while True:
            item = self.read(max(0.0, deadline - time.monotonic()))
            if item is None:
                raise BoardError("kart yanıt vermiyor (doğru port mu, firmware yüklü mü?)")
            if isinstance(item, str) and item.startswith("ERR"):
                raise BoardError(item[4:])
            if want(item):
                return item

    def stop(self, timeout: float = 2.0) -> None:
        self.drain()
        self.send("X")
        self._wait(timeout, lambda item: item == "OK")

    def hello(self, timeout: float = 2.0) -> list[str]:
        """Yarım kalmış işi durdurur, bilgi satırlarını (son satır "model:") okur."""
        self.stop(timeout)
        self.send("I")
        lines = []
        self._wait(timeout, lambda item: isinstance(item, str) and (lines.append(item) or item.startswith("model:")))
        self.info = lines
        return lines

    def require_model(self) -> None:
        """Kartta kullanılabilir model yoksa açıklamayla çık (demo ve cihaz testi sınıflandırma ister)."""
        line = next((x for x in self.info if x.startswith("model:")), "model: ?")
        if line.startswith("model: yok") or "kullanilamaz" in line:
            raise SystemExit(f"Kartta kullanılabilir model yok ({line}).\n"
                             "Önce: python tools\\add_model.py <EI zip'i>, sonra derle ve yükle (README, Model).")

    def capture(self, cmd: str = "R", on_go=None, timeout: float = 8.0):
        """R (dinle), L (dinle + sınıflandır) ya da N (tetiksiz 1 sn). (pencere | None, RES sözlüğü | None).

        GO gelince on_go çağrılır (konuşma anı). TIMEOUT'ta (None, None).
        """
        self.drain()
        self.send(cmd)
        got = {}

        def want(item):
            if item == "GO" and on_go:
                on_go()
            elif item == "TIMEOUT":
                return True
            elif isinstance(item, tuple) and item[0] == "W":
                got["w"] = np.frombuffer(item[1], "<i2").astype(np.int16)
                return cmd != "L"
            elif isinstance(item, str) and item.startswith("RES"):
                got["res"] = parse_res(item)
                return True
            return False

        self._wait(timeout, want)
        return got.get("w"), got.get("res")

    def classify(self, w: np.ndarray, timeout: float = 5.0) -> dict:
        """Pencereyi karta gönderir (statik test), kartın sınıflandırmasını döndürür."""
        self.drain()
        self.ser.write(encode(b"W", np.asarray(w, "<i2").tobytes()))
        return parse_res(self._wait(timeout, lambda item: isinstance(item, str) and item.startswith("RES")))


def main() -> None:
    p = argparse.ArgumentParser(description="Kartla bağlantı: bilgi ve mikrofon seviyesi.")
    p.add_argument("--list", action="store_true", help="COM portlarını listele")
    p.add_argument("--port", help="kartın portu (ör. COM5)")
    p.add_argument("cmd", nargs="?", choices=["info", "level"], default="info")
    args = p.parse_args()
    if args.list:
        from serial.tools import list_ports

        for port in list_ports.comports():
            print(f"{port.device:8} {port.description}")
        return
    if not args.port:
        p.error("--port gerekli (portlar: --list)")
    board = Board.open(args.port)
    print("\n".join(board.info))
    if args.cmd == "level":
        print("Konuşurken tepe 3000–25000 arası iyi; KIRPILMA görürsen uzaklaş ya da kazancı düşür (Ctrl+C: çık).")
        board.send("S")
        try:
            while True:
                item = board.read(1.0)
                if isinstance(item, str) and item.startswith("seviye"):
                    print("\r" + level_line(item), end="", flush=True)
        except KeyboardInterrupt:
            print()
        finally:
            board.stop()


if __name__ == "__main__":
    main()
