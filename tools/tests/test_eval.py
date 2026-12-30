import argparse
import csv
from pathlib import Path

import numpy as np

import audio as A
import demo
import eval_device as E
import link
import signals


def res(label, conf=0.9, num=None, dsp=200, nn=10):
    n = A.LABELS.index(label) if num is None and label in A.LABELS and conf >= 0.6 else (-1 if num is None else num)
    return {"label": label, "conf": conf, "num": n, "top": [(label, conf), ("on", 0.05), ("bir", 0.02)],
            "dsp": dsp, "nn": nn}


def test_row_and_summary():
    rows = [E.row("on", res("on")), E.row("on_bir", res("on")), E.row("on_bir", res("on_bir")),
            E.row("unknown", res("on_uc", conf=0.4)), E.row("noise", res("noise", num=-1))]
    assert rows[1]["dogru"] == 0 and rows[3]["led_dogru"] == 1  # unknown söylendi, LED değişmedi: doğru davranış
    s = E.summarize(rows)
    assert "5 deneme: 3 doğru (%60)" in s
    assert "LED'de doğru sonuç: 4 (%80)" in s
    assert "on_bir → on" in s and "eşik altı: 1" in s.lower()  # yalnızca on_uc 0.40; noise 0.90 eşik altı değil
    assert "MFCC 200 ms + NN 10 ms" in s


def test_confusion_matrix_uses_numbers_as_columns():
    s = E.confusion([E.row("on_bir", res("on")), E.row("on_bir", res("on_bir")), E.row("noise", res("noise", num=-1))])
    head = s.splitlines()[0].split()
    assert head == ["10", "11", "N"]  # yalnızca geçen etiketler; sayılar rakamla, noise N, unknown U
    assert s.splitlines()[2].split() == ["on_bir", "1", "1", "."]


class FakeBoard:
    def __init__(self, results):
        self.results, self.cmds, self.windows = list(results), [], []

    def capture(self, cmd="R", on_go=None, timeout=8.0):
        self.cmds.append(cmd)
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        if on_go:
            on_go()
        return (None, None) if r is None else (np.zeros(A.WIN, np.int16), r)

    def classify(self, w):
        self.cmds.append("W")
        self.windows.append(w)
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_live_saves_windows_and_rows(tmp_path, monkeypatch):
    answers = iter(["", "", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    args = argparse.Namespace(speaker="ali", count=1, labels="bir,iki,uc", out=tmp_path, seed=1, mic=False,
                              device=None)
    board = FakeBoard([res("bir"), res("iki"), res("uc")])
    rows = E.live(args, board)
    assert len(rows) == 2 and board.cmds == ["L", "L"]  # üçüncüde q: bitir
    assert all(not Path(r["dosya"]).is_absolute() and (tmp_path / r["dosya"]).exists() for r in rows)


def test_live_retries_after_board_error_and_timeout(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    args = argparse.Namespace(speaker="ali", count=1, labels="bir", out=tmp_path, seed=1, mic=False, device=None)
    board = FakeBoard([link.BoardError("halka tasti"), None, res("bir")])  # hata, ses gelmedi, sonra sonuç
    rows = E.live(args, board)
    assert board.cmds == ["L", "L", "L"] and [r["tahmin"] for r in rows] == ["bir"]


def test_static_reads_labels_from_names(tmp_path):
    for name in ["on.veli_1.wav", "bir.veli_2.wav"]:
        A.save_wav(tmp_path / name.split(".")[0] / name, np.zeros(A.WIN, np.int16))
    A.save_wav(tmp_path / "kisa.wav", np.zeros(100, np.int16))  # 1 sn değil: atlanır
    board = FakeBoard([res("bir"), res("on")])
    rows = E.static(E.wav_files(tmp_path), board)
    assert [(r["beklenen"], r["tahmin"]) for r in rows] == [("bir", "bir"), ("on", "on")]


def test_save_csv(tmp_path):
    path = tmp_path / "s.csv"
    E.save_csv([E.row("on", res("on"), "canli", "on/a.wav")], path)
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = next(csv.DictReader(f))
    assert r["beklenen"] == "on" and r["guven"] == "0.90" and r["dosya"] == "on/a.wav"


def test_demo_format():
    assert demo.format_res(res("on_uc")).startswith("→ 13 (on üç)  LED 1101  güven 0.90")
    assert demo.format_res(res("iki")).startswith("→ 2 (iki)  LED 0010")
    assert demo.format_res(res("unknown", conf=0.7)).startswith("→ LED değişmedi: unknown 0.70")


SILENCE = signals.noise((A.BLANK + A.TIMEOUT + 10) * A.FRAME, 50)  # tetik açıldıktan sonra 3 sn'den uzun sessizlik


def chunks(x):
    return (x[i:i + 5 * A.FRAME] for i in range(0, len(x), 5 * A.FRAME))


def fake_mic(monkeypatch, *signals_):
    """A.mic_blocks yerine sırayla verilen sinyalleri 50 ms'lik bloklarla çalan sahte mikrofon (her dinlemede sıradaki)."""
    queue = iter(signals_)
    monkeypatch.setattr(A, "mic_blocks", lambda device=None: chunks(next(queue)))


def test_mic_capture_cuts_on_pc_and_board_classifies(monkeypatch, capsys):
    x = signals.utterance()
    fake_mic(monkeypatch, x)
    board = FakeBoard([res("iki")])
    w, r = demo.mic_capture(board, None)
    assert board.cmds == ["W"] and r["label"] == "iki" and board.windows[0] is w
    assert np.array_equal(w, A.listen(chunks(x)))  # record.py'nin PC mikrofonu kaydıyla aynı kesim
    assert "● konuş" in capsys.readouterr().out


def test_mic_capture_silence_sends_nothing(monkeypatch):
    fake_mic(monkeypatch, SILENCE)
    board = FakeBoard([])
    assert demo.mic_capture(board, None) == (None, None) and board.cmds == []


def test_demo_mic_loop(tmp_path, monkeypatch, capsys):
    answers = iter(["", "", "", "q"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    loud = signals.utterance(amp=40000)  # kırpılır: kullanıcı mikrofon seviyesini düşürsün diye uyarı
    fake_mic(monkeypatch, loud, loud, SILENCE)
    board = FakeBoard([link.BoardError("mesgul"), res("on_uc")])
    demo.mic_loop(board, None, tmp_path)
    out = capsys.readouterr().out
    assert "kart: mesgul" in out and "→ 13 (on üç)  LED 1101" in out and "ses gelmedi" in out
    assert "uyarı: kırpılma" in out
    assert [p.name.endswith("_on_uc.wav") for p in tmp_path.glob("*.wav")] == [True]  # yalnızca sonuç alınan


def test_live_mic_mode_uses_pc_microphone(tmp_path, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt="": "")
    fake_mic(monkeypatch, SILENCE, signals.utterance())  # önce ses gelmedi: tekrar sorar
    args = argparse.Namespace(speaker="ali", count=1, labels="bir", out=tmp_path, seed=1, mic=True, device=None)
    board = FakeBoard([res("bir")])
    rows = E.live(args, board)
    assert board.cmds == ["W"] and [r["kaynak"] for r in rows] == ["pc"]
    assert (tmp_path / rows[0]["dosya"]).exists()
