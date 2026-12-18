"""Kartın saf C kodu (firmware/src/trigger.c, frame.c) bilgisayarda gcc ile derlenip Python'la karşılaştırılır.

Eğitim penceresi ile kartın canlı penceresi aynı kuralla kesilmeli: tetik kararları, enerji, DC çıkarma ve CRC bit bit
aynı olmalı. gcc yoksa (ör. Windows) testler atlanır.
"""
import ctypes
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np
import pytest

import audio as A
from signals import burst, noise, place

SRC = Path(__file__).resolve().parents[2] / "firmware" / "src"
WAIT, GO, ONSET, TIMEOUT = 0, 1, 2, 3
FR_NONE, FR_BYTE, FR_DONE, FR_ERR = 0, 1, 2, 3


class Trig(ctypes.Structure):
    _fields_ = [("blank", ctypes.c_double * A.BLANK), ("floor", ctypes.c_double),
                ("frames", ctypes.c_int), ("run", ctypes.c_int), ("onset", ctypes.c_int)]


class FrameRx(ctypes.Structure):
    _fields_ = [("buf", ctypes.c_void_p), ("cap", ctypes.c_uint16), ("len", ctypes.c_uint16),
                ("got", ctypes.c_uint16), ("state", ctypes.c_uint8), ("type", ctypes.c_uint8),
                ("crc", ctypes.c_uint32), ("rx", ctypes.c_uint32)]


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    if not shutil.which("gcc") or sys.platform == "win32":  # Windows'ta .so/-fPIC yok; testler bulutta koşuyor
        pytest.skip("gcc yok")
    so = tmp_path_factory.mktemp("fw") / "libfw.so"
    cmd = ["gcc", "-std=c99", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", str(so),
           str(SRC / "trigger.c"), str(SRC / "frame.c")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        pytest.fail("derlenemedi:\n" + r.stderr)
    lib = ctypes.CDLL(str(so))
    lib.frame_energy.restype = ctypes.c_double
    lib.frame_energy.argtypes = [ctypes.c_void_p]
    lib.trig_feed.argtypes = [ctypes.POINTER(Trig), ctypes.c_double]
    lib.dc_remove.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.crc32_update.restype = ctypes.c_uint32
    lib.crc32_update.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
    lib.frame_rx_init.argtypes = [ctypes.POINTER(FrameRx), ctypes.c_void_p, ctypes.c_uint16]
    lib.frame_rx_feed.argtypes = [ctypes.POINTER(FrameRx), ctypes.c_uint8]
    return lib


def config():
    text = (SRC / "config.h").read_text()
    return {k: float(v) for k, v in re.findall(r"#define\s+(\w+)\s+([0-9.]+)f?\b", text)}


def test_config_matches_audio_py():
    c = config()
    assert c["SAMPLE_RATE"] == A.SR and c["FRAME_LEN"] == A.FRAME and c["WIN_FRAMES"] * c["FRAME_LEN"] == A.WIN
    assert (c["PREROLL_FRAMES"], c["BLANK_FRAMES"], c["TIMEOUT_FRAMES"], c["CONSEC_FRAMES"]) == \
        (A.PREROLL, A.BLANK, A.TIMEOUT, A.CONSEC)
    assert (c["TRIG_K"], c["MIN_RMS"], c["NOISE_ALPHA"]) == (A.K, A.MIN_RMS, A.NOISE_ALPHA)
    assert c["RING_FRAMES"] >= c["WIN_FRAMES"] + 2  # pencere bitince timer durdurulana kadar pay


def run_c(lib, x):
    """Kartın döngüsü gibi: çerçeve çerçeve enerji + tetik. (olaylar [(çerçeve, olay)], onset, enerjiler)"""
    t, events, energies = Trig(), [], []
    lib.trig_reset(ctypes.byref(t))
    x = np.ascontiguousarray(x, np.int16)
    for f in range(len(x) // A.FRAME):
        e = lib.frame_energy(x[f * A.FRAME:].ctypes.data)
        energies.append(e)
        r = lib.trig_feed(ctypes.byref(t), e)
        if r != WAIT:
            events.append((f, r))
        if r in (ONSET, TIMEOUT):
            return events, (t.onset if r == ONSET else None), energies
    return events, None, energies


def random_signal(rng):
    n = int(rng.integers(20, 420)) * A.FRAME
    rms = float(rng.choice([0, 3, 30, 100, 300, 1000]))
    x = noise(n, rms, seed=int(rng.integers(1 << 30))) if rms else np.zeros(n, np.int16)
    if rng.random() < 0.3:  # yükselen gürültü (otomatik kazanç)
        x = np.clip(x * np.linspace(1, rng.uniform(1, 6), n), -32768, 32767).astype(np.int16)
    for _ in range(int(rng.integers(0, 4))):
        length = int(rng.integers(1, 80)) * A.FRAME // 2
        amp = max(rms, 40) * rng.uniform(1.5, 7)  # eşiğin çevresinde
        x = place(x, int(rng.integers(0, n)), burst(length, amp))
    return x


def test_energy_and_trigger_match_python(lib):
    rng = np.random.default_rng(1)
    seen = set()
    for _ in range(300):
        x = random_signal(rng)
        events, onset, energies = run_c(lib, x)
        assert np.array_equal(np.array(energies), A.frame_energy(x)[:len(energies)])
        assert onset == A.find_onset(x)
        if len(x) // A.FRAME >= A.BLANK:
            assert events[0] == (A.BLANK - 1, GO)  # "konuş": ilk 300 ms dolunca, bir kez
        last = events[-1] if events else None
        if onset is not None:
            assert last == (onset + A.CONSEC - 1, ONSET)
            seen.add("onset")
        elif A.timed_out(x):
            assert last == (A.BLANK + A.TIMEOUT - 1, TIMEOUT)
            seen.add("timeout")
        else:
            assert [r for _, r in events] in ([], [GO])
            seen.add("short")
    assert seen == {"onset", "timeout", "short"}


def test_trigger_edge_cases_on_energies(lib):
    """Eşiğe tam eşit enerji, zaman aşımı sınırında biten koşu, taban güncellemesi: first_onset ile aynı."""
    rng = np.random.default_rng(2)
    for _ in range(500):
        n = int(rng.integers(A.BLANK + 1, A.BLANK + A.TIMEOUT + 5))
        floor = float(rng.choice([0.0, 500.0, 1250.0, 2000.0]))
        thr = max(A.K * floor, A.MIN_RMS ** 2)
        choices = [0.0, floor, thr, np.nextafter(thr, np.inf), thr * 2, thr / 2]
        e = rng.choice(choices, n)
        e[:A.BLANK] = floor
        if rng.random() < 0.3:  # koşu tam zaman aşımı sınırında biter
            e[A.BLANK + A.TIMEOUT - 3:A.BLANK + A.TIMEOUT] = thr * 2
        t = Trig()
        lib.trig_reset(ctypes.byref(t))
        onset = None
        for i, v in enumerate(e):
            r = lib.trig_feed(ctypes.byref(t), float(v))
            if i == A.BLANK - 1:
                assert r == GO and t.floor == float(np.median(e[:A.BLANK]))
            if r == ONSET:
                onset = t.onset
                break
            if r == TIMEOUT:
                assert i == A.BLANK + A.TIMEOUT - 1
                break
        assert onset == A.first_onset(e)


def test_floor_is_numpy_median(lib):
    rng = np.random.default_rng(3)
    for _ in range(200):
        e = rng.integers(0, 1 << 40, A.BLANK) / 25600.0
        t = Trig()
        lib.trig_reset(ctypes.byref(t))
        for v in e:
            lib.trig_feed(ctypes.byref(t), float(v))
        assert t.floor == float(np.median(e))


def test_dc_remove_matches_window(lib):
    rng = np.random.default_rng(4)
    cases = [rng.integers(-32768, 32753, A.WIN) for _ in range(20)]
    for mean in (2.5, 3.5, -2.5, -3.5, 0.5, -0.5):  # .5 eşitlikleri: Python round'u çifte yuvarlar
        w = np.zeros(A.WIN, np.int64)
        w[:2] = int(mean * A.WIN / 2)  # toplam = ortalama × WIN
        cases.append(w)
    clip = np.full(A.WIN, 32752)  # ADC'nin üst ucu
    clip[0] = -32768  # DC çıkınca int16'ya sığmaz: kırpılır
    cases.append(clip)
    for w in cases:
        w = np.asarray(w, np.int16)
        c = np.ascontiguousarray(w.copy())
        lib.dc_remove(c.ctypes.data, A.WIN)
        assert np.array_equal(c, A.window(w, A.PREROLL))


def encode(kind, payload):
    head = bytes([kind]) + struct.pack("<H", len(payload))
    return b"\xa5\x5a" + head + payload + struct.pack("<I", zlib.crc32(head + payload))


def test_crc32_matches_zlib(lib):
    data = np.random.default_rng(5).integers(0, 256, 5000).astype(np.uint8).tobytes()
    assert lib.crc32_update(0, data, len(data)) == zlib.crc32(data)
    assert lib.crc32_update(lib.crc32_update(0, data[:77], 77), data[77:], len(data) - 77) == zlib.crc32(data)
    assert lib.crc32_update(0, b"", 0) == 0


def feed(lib, data, cap=64):
    buf = ctypes.create_string_buffer(max(cap, 1))
    rx = FrameRx()
    lib.frame_rx_init(ctypes.byref(rx), buf, cap)
    out = []
    for i, c in enumerate(data):
        r = lib.frame_rx_feed(ctypes.byref(rx), c)
        if r == FR_BYTE:
            out.append(chr(c))
        elif r == FR_DONE:
            out.append((chr(rx.type), buf.raw[:rx.len]))
        elif r == FR_ERR:
            out.append("ERR")
    return out


def test_frame_parser(lib):
    payload = bytes(range(40)) + b"\xa5\x5aRL\n"  # veride senkron baytları ve komut harfleri de var
    good = encode(ord("W"), payload)
    assert feed(lib, b"R" + good + b"L") == ["R", ("W", payload), "L"]
    bad = bytearray(good)
    bad[10] ^= 1
    assert feed(lib, b"I" + bytes(bad) + b"X") == ["I", "ERR", "X"]
    assert feed(lib, encode(ord("W"), bytes(100)) + b"X", cap=64) == ["ERR", "X"]  # büyük: verisi komut sanılmaz
    assert feed(lib, b"\xa5R" + encode(ord("W"), b"") + b"\xa5\xa5\x5a" + encode(ord("W"), b"ab")[2:]) == \
        ["R", ("W", b""), ("W", b"ab")]


def test_label_to_number_table_matches_labels():
    # etiket → sayı tablosu (classify.cpp) sınıf sırasına değil ada dayanır; sırası audio.LABELS ile aynı olmalı
    text = (SRC / "classify.cpp").read_text()
    table = re.search(r"NUMBERS\[16\] = \{(.*?)\};", text, re.S).group(1)
    assert re.findall(r'"(\w+)"', table) == A.LABELS
