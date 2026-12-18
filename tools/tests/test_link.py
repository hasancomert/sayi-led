import struct
import zlib

import numpy as np
import pytest

import audio as A
import link


class FakeBoard:
    """Seri port yerine: yazılan komuta göre karttan gelecek baytları sıraya koyar. read() boşken hemen döner."""

    def __init__(self, replies=None, pending=b""):
        self.replies = {k: list(v) for k, v in (replies or {}).items()}  # komut → sırayla yanıtlar
        self.out = bytearray(pending)  # portta bekleyen eski veri (ör. butonla başlamış dinleme)
        self.written = bytearray()

    def write(self, data):
        self.written += data
        key = data[:1].decode("latin-1")
        if self.replies.get(key):
            self.out += self.replies[key].pop(0)

    def read(self, n=1):
        chunk, self.out[:n] = bytes(self.out[:n]), b""
        return chunk

    @property
    def in_waiting(self):
        return len(self.out)

    def reset_input_buffer(self):
        self.out.clear()


def frame(kind, payload):
    head = kind + struct.pack("<H", len(payload))
    return b"\xa5\x5a" + head + payload + struct.pack("<I", zlib.crc32(head + payload))


def win(seed=0):
    return np.random.default_rng(seed).integers(-3000, 3000, A.WIN).astype(np.int16)


RES = b"RES on_uc 0.91 13 | on 0.05 | uc 0.02 | dsp 210 nn 12\r\n"


def test_encode_is_firmware_frame():
    assert link.encode(b"W", b"ab") == frame(b"W", b"ab")


def test_parse_res():
    r = link.parse_res(RES.decode().strip())
    assert r == {"label": "on_uc", "conf": 0.91, "num": 13, "top": [("on_uc", 0.91), ("on", 0.05), ("uc", 0.02)],
                 "dsp": 210, "nn": 12}
    assert link.parse_res("RES unknown 0.40 -1 | on 0.30 | bir 0.10 | dsp 9 nn 1")["num"] == -1


def test_capture_record():
    w = win()
    b = link.Board(FakeBoard({"R": [b"GO\r\n" + frame(b"W", w.tobytes())]}))
    calls = []
    got, res = b.capture("R", on_go=lambda: calls.append("go"))
    assert np.array_equal(got, w) and res is None and calls == ["go"]


def test_capture_classify_returns_window_and_result():
    w = win(1)
    b = link.Board(FakeBoard({"L": [b"GO\r\n" + frame(b"W", w.tobytes()) + b"mem: x\r\n" + RES]}))
    got, res = b.capture("L")
    assert np.array_equal(got, w) and res["label"] == "on_uc"


def test_capture_timeout_and_error():
    b = link.Board(FakeBoard({"R": [b"GO\r\nTIMEOUT\r\n", b"ERR mesgul\r\n"]}))
    assert b.capture("R") == (None, None)
    with pytest.raises(link.BoardError, match="mesgul"):
        b.capture("R")


def test_capture_drops_stale_input():
    # butonla başlamış eski bir dinlemenin GO'su ve penceresi portta bekliyor: yeni kayda karışmamalı
    old, new = win(2), win(3)
    stale = b"GO\r\n" + frame(b"W", old.tobytes()) + RES
    b = link.Board(FakeBoard({"R": [b"GO\r\n" + frame(b"W", new.tobytes())]}, pending=stale))
    got, _ = b.capture("R")
    assert np.array_equal(got, new)


def test_bad_crc_raises_frame_error():
    bad = bytearray(frame(b"W", win().tobytes()))
    bad[100] ^= 0xFF
    b = link.Board(FakeBoard({"R": [b"GO\r\n" + bytes(bad)]}))
    with pytest.raises(link.FrameError):
        b.capture("R")


def test_silent_board_raises():
    b = link.Board(FakeBoard())
    with pytest.raises(link.BoardError, match="yanıt"):
        b.capture("R", timeout=0.2)


def test_classify_sends_frame():
    w = win(4)
    fake = FakeBoard({"\xa5": [RES]})
    res = link.Board(fake).classify(w)
    assert bytes(fake.written) == frame(b"W", w.astype("<i2").tobytes()) and res["num"] == 13


def test_hello_reads_info_after_stop():
    fake = FakeBoard({"X": [b"merhaba: eski\r\nOK\r\n"],
                      "I": [b"merhaba: sayi-led, F401\r\ncip: DEV_ID=0x423\r\nmem: ...\r\nmodel: yok\r\n"]})
    b = link.Board(fake)
    assert b.hello() == ["merhaba: sayi-led, F401", "cip: DEV_ID=0x423", "mem: ...", "model: yok"]
    assert bytes(fake.written) == b"XI"


def test_level_line():
    assert link.level_line("seviye rms=3277 tepe=16000 dc=1551").startswith("#")
    s = link.level_line("seviye rms=100 tepe=500 dc=1551 KIRPILMA")
    assert "KIRPILMA" in s and "1.25 V" in s


def test_require_model_stops_without_usable_model():
    b = link.Board(None)
    b.info = ["merhaba: sayi-led", "model: sayi_led, 18 etiket, esik 0.60"]
    b.require_model()  # model var: sessiz geçer
    for line in ["model: yok (EI zip'ini tools/add_model.py ile ekle, yeniden derle)",
                 "model: x, AMA pencere 1 sn / 16 kHz degil: kullanilamaz"]:
        b.info = ["merhaba: sayi-led", line]
        with pytest.raises(SystemExit, match="add_model"):
            b.require_model()
