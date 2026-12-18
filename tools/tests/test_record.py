import argparse
import itertools

import audio as A
import link
import record
from signals import noise, utterance


def touch(root, name):
    path = root / name.split(".")[0] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def test_plan_items_resumes(tmp_path):
    for name in ["on.ali_1.wav", "on.ali_2.wav", "on.veli_1.wav", "on.alican_1.wav", "bir.veli_1.wav"]:
        touch(tmp_path, name)
    items = record.plan_items(tmp_path, "ali", ["on", "bir"], 3, seed=1)
    assert sorted(items) == ["bir", "bir", "bir", "on"]  # başka konuşmacının (veli, alican) dosyası sayılmaz
    assert record.plan_items(tmp_path, "ali", ["on"], 2, seed=1) == []


def test_plan_items_shuffles(tmp_path):
    items = record.plan_items(tmp_path, "ali", ["sifir", "bir", "iki"], 10, seed=1)
    assert sorted(items) == sorted(["sifir", "bir", "iki"] * 10)
    assert items != ["sifir"] * 10 + ["bir"] * 10 + ["iki"] * 10  # karışık sıra: aynı sayı art arda bıkkın söylenmesin


def fake_mic(amp=8000):
    """Her açılışta: 0,5 sn gürültü, 0,5 sn kelime, sonra sonsuz gürültü (50 ms'lik bloklar)."""
    def mic(device=None):
        x = utterance(amp=amp)
        for i in range(0, len(x), 800):
            yield x[i:i + 800]
        for i in itertools.count():
            yield noise(800, 50, seed=i)
    return mic


def run_items(tmp_path, monkeypatch, labels, answers, amp=8000, **kw):
    monkeypatch.setattr(record.A, "mic_blocks", fake_mic(amp))
    answers = iter(answers)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    args = argparse.Namespace(out=tmp_path, speaker="ali", device=None, play=False, unknown=False, count=2, noise=None,
                              port=None, board=None)
    vars(args).update(kw)
    return record.record_items(args, labels)


def test_record_items_saves_clean_windows(tmp_path, monkeypatch):
    assert run_items(tmp_path, monkeypatch, ["on"], ["", ""]) == 2  # temiz kayıt sorulmadan kaydedilir
    saved = sorted(tmp_path.glob("on/on.ali_*.wav"))
    assert len(saved) == 2 and len(A.load_wav(saved[0])) == A.WIN
    assert run_items(tmp_path, monkeypatch, ["on"], []) == 0  # tamamlanmış: hiçbir şey sorulmaz


def test_record_items_flagged_asks(tmp_path, monkeypatch):
    # kırpılmış kayıt: önce "t" (tekrar), sonra "a" (atla), sonraki öğede "q" (çık)
    assert run_items(tmp_path, monkeypatch, ["on"], ["", "t", "", "a", "q"], amp=40000) == 0
    assert not list(tmp_path.rglob("*.wav"))


def test_unknown_words_resume(tmp_path, monkeypatch):
    touch(tmp_path, "unknown.ali_20261213-120000-000_onur.wav")
    assert run_items(tmp_path, monkeypatch, ["unknown"], ["", ""], unknown=True, count=3) == 2
    tags = sorted(p.stem.rsplit("_", 1)[1] for p in tmp_path.glob("unknown/*.wav"))
    assert tags == ["bira", "ikiz", "onur"]  # kelimeler kaldığı yerden sürer


def test_record_noise_splits(tmp_path, monkeypatch):
    monkeypatch.setattr(record.A, "mic_blocks", fake_mic())
    args = argparse.Namespace(out=tmp_path, speaker="ali", device=None, noise=3, port=None, board=None)
    assert record.record_noise(args) == 3
    saved = sorted(tmp_path.glob("noise/noise.ali_*.wav"))
    assert len(saved) == 3 and all(len(A.load_wav(p)) == A.WIN for p in saved)


class FakeBoard:
    """Kart: her R/N komutunda temiz bir pencere; istenirse ilk komutta hata (ERR mesgul)."""

    def __init__(self, fail_first=False):
        self.cmds, self.fail = [], fail_first
        x = utterance()
        self.w = A.window(x, A.find_onset(x))

    def capture(self, cmd="R", on_go=None, timeout=8.0):
        self.cmds.append(cmd)
        if self.fail:
            self.fail = False
            raise link.BoardError("mesgul")
        if on_go:
            on_go()
        return self.w.copy(), None


def test_record_items_from_board(tmp_path, monkeypatch, capsys):
    board = FakeBoard()
    assert run_items(tmp_path, monkeypatch, ["on"], ["", ""], port="COM9", board=board) == 2
    assert board.cmds == ["R", "R"] and len(list(tmp_path.glob("on/on.ali_*.wav"))) == 2
    assert capsys.readouterr().out.count("● konuş") == 2  # kartın GO satırında


def test_board_error_retries_item(tmp_path, monkeypatch, capsys):
    board = FakeBoard(fail_first=True)
    assert run_items(tmp_path, monkeypatch, ["on"], ["", ""], port="COM9", board=board, count=1) == 1
    assert "mesgul" in capsys.readouterr().out and board.cmds == ["R", "R"]


def test_record_noise_from_board(tmp_path):
    board = FakeBoard()
    args = argparse.Namespace(out=tmp_path, speaker="ali", device=None, noise=3, port="COM9", board=board)
    assert record.record_noise(args) == 3
    assert board.cmds == ["N"] * 3 and len(list(tmp_path.glob("noise/noise.ali_*.wav"))) == 3
