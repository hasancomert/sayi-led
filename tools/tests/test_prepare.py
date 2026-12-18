import shutil
import wave

import numpy as np
import pytest

import audio as A
import prepare_dataset as P
from signals import burst, noise, place, sequence

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg yok")


def word_start(w):
    return int(np.argmax(np.abs(w.astype(np.int32)) > 1000))


def test_split_sequence():
    x, _ = sequence(32)  # 400 ms kelime, 1,2 sn ara
    words = P.split_words(x)
    assert len(words) == 32
    assert all(abs(word_start(w) - A.PREROLL * A.FRAME) <= A.FRAME and A.check(w) == [] for w in words)


def test_split_tight_gaps():
    # 0,5 sn ara: sonraki kelime önceki pencere biter bitmez başlar; tetik hemen pencere sonunda kurulmalı
    x, _ = sequence(32, gap=8000)
    assert len(P.split_words(x)) == 32


def test_long_pause():
    x = np.concatenate([noise(8000, 50), burst(6400, 8000), noise(5 * A.SR, 50, seed=1), burst(6400, 8000),
                        noise(A.SR, 50, seed=2)])
    assert len(P.split_words(x)) == 2  # 3 sn'lik zaman aşımından sonra arama sürer


def test_sequence_labels():
    assert P.sequence_labels(16) == A.LABELS
    assert P.sequence_labels(32) == A.LABELS * 2
    assert P.sequence_labels(31) is None
    assert P.sequence_labels(0) is None


@needs_ffmpeg
def test_decode_resamples(tmp_path):
    path = tmp_path / "stereo.wav"
    t = np.arange(2 * 44100) / 44100
    left = np.round(8000 * np.sin(2 * np.pi * 440 * t)).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(44100)
        f.writeframes(np.stack([left, left], axis=1).tobytes())
    x = P.decode(path)
    assert x.dtype == np.int16 and abs(len(x) - 2 * A.SR) <= 50
    assert 4000 < np.abs(x).max() < 12000


@needs_ffmpeg
def test_decode_rejects_garbage(tmp_path):
    path = tmp_path / "bozuk.m4a"
    path.write_bytes(b"bu ses degil")
    with pytest.raises(ValueError):
        P.decode(path)


@needs_ffmpeg
def test_split_file_labels_in_order(tmp_path):
    x, starts = sequence(16)
    x = place(x, starts[3], burst(6400, 40000))  # "üç" kırpılmış → _kontrol
    src = tmp_path / "Sayma 1.wav"
    A.save_wav(src, x)
    out = tmp_path / "processed"
    P.split_file(src, "ali", None, out)
    names = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.wav") if p != src)
    expected = [f"processed/{lab}/{lab}.ali_sayma1_{i:03d}.wav" for i, lab in enumerate(A.LABELS)]
    expected[3] = "processed_kontrol/uc/uc.ali_sayma1_003.wav"  # klasörle yüklenen processed'in dışında
    assert names == sorted(expected)


@needs_ffmpeg
def test_split_file_skips_wrong_count(tmp_path, capsys):
    x, _ = sequence(15)
    src = tmp_path / "eksik.wav"
    A.save_wav(src, x)
    P.split_file(src, "ali", None, tmp_path / "processed")
    assert not list(tmp_path.glob("processed*/**/*.wav"))
    assert "16'nın katı değil" in capsys.readouterr().out


@needs_ffmpeg
def test_split_file_single_label(tmp_path):
    x, _ = sequence(5)
    src = tmp_path / "kelimeler.wav"
    A.save_wav(src, x)
    P.split_file(src, "ali", "unknown", tmp_path / "processed")
    assert len(list((tmp_path / "processed" / "unknown").glob("unknown.ali_kelimeler_*.wav"))) == 5


def test_counts_and_durations(tmp_path):
    def save(rel, ms):
        A.save_wav(tmp_path / rel, place(noise(A.WIN, 50), A.PREROLL * A.FRAME, burst(ms * A.SR // 1000, 8000)))

    save("raw/on_bir/on_bir.ali_1.wav", 950)  # pencereye sığmıyor: sona dayanır
    save("raw/on_bir/on_bir.ali_2.wav", 600)
    save("processed_kontrol/on_bir/on_bir.ayse_s_000.wav", 950)
    save("processed/bir/bir.veli_s_001.wav", 400)
    assert P.counts(tmp_path / "raw") == {("on_bir", "ali"): 2}
    assert P.counts(tmp_path / "processed") == {("bir", "veli"): 1}
    n, median, longest, cut = P.durations(tmp_path)["on_bir"]
    assert (n, cut) == (3, 2) and 590 <= median <= 890 and longest >= 860


def test_report_includes_board(tmp_path, capsys):
    A.save_wav(tmp_path / "board" / "on" / "on.ali_1.wav", np.zeros(A.WIN, np.int16))
    P.report(tmp_path)
    out = capsys.readouterr().out
    board = out.split(str(tmp_path / "board"))[1].split(str(tmp_path / "raw"))[0]
    assert "ali" in board and "  on " in board
