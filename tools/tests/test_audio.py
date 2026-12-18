import numpy as np
import pytest

import audio as A
from signals import burst, noise, place, utterance


def blocks_of(x, size=800, counter=None):
    for i in range(0, len(x), size):
        if counter is not None:
            counter.append(i)
        yield x[i:i + size]


def test_onset_and_preroll():
    x = utterance()  # 0,5 sn gürültü + 0,5 sn kelime + 1,5 sn gürültü
    onset = A.find_onset(x)
    assert abs(onset - 50) <= 1
    w = A.window(x, onset)
    assert len(w) == A.WIN and w.dtype == np.int16
    start = int(np.argmax(np.abs(w.astype(np.int32)) > 1000))
    assert abs(start - A.PREROLL * A.FRAME) <= A.FRAME  # kelime 120 ms'de başlar


def test_window_needs_enough_samples():
    x = utterance(total=20000)
    assert A.window(x, A.find_onset(x)) is None


def test_click_in_blank_ignored():
    click = burst(640, 20000)  # 50 ms'de 40 ms'lik tıkırtı (Enter, masaya vurma): CONSEC'ten uzun
    x = place(noise((A.BLANK + A.TIMEOUT) * A.FRAME, 50), 800, click)
    assert A.find_onset(x) is None
    assert A.timed_out(x)
    # tıkırtı gürültü tabanını bozmaz (medyan): 450 ms'de başlayan kelime yine yakalanır
    y = place(x, 7200, burst(6400, 8000))
    assert abs(A.find_onset(y) - 45) <= 1


def test_digital_silence_no_trigger():
    x = np.zeros(4 * A.SR, np.int16)
    assert A.find_onset(x) is None
    assert A.timed_out(x)
    # çok sessiz ortamda biraz artan gürültü (fan) MIN_RMS sayesinde tetiklemez
    y = np.concatenate([noise(A.SR, 5), noise(3 * A.SR, 60, seed=1)])
    assert A.find_onset(y) is None


def test_floor_follows_rising_noise():
    # otomatik kazanç sessizlikte gürültüyü yavaşça büyütür: taban izler, tetik olmaz; sonraki kelime yine yakalanır
    ramp = (np.random.default_rng(2).normal(0, 1, 2 * A.SR) * np.linspace(50, 300, 2 * A.SR)).astype(np.int16)
    x = np.concatenate([noise(A.BLANK * A.FRAME, 50), ramp, noise(A.SR, 300, seed=3)])  # 0,3 + 2 + 1 sn
    assert A.find_onset(x) is None
    y = place(x, A.BLANK * A.FRAME + 2 * A.SR + 1600, burst(6400, 8000))
    assert abs(A.find_onset(y) - 240) <= 1


def test_not_timed_out_before_deadline():
    x = noise((A.BLANK + A.TIMEOUT) * A.FRAME - 1, 50)
    assert not A.timed_out(x)


def test_streaming_equals_offline():
    x = utterance()
    used = []
    w = A.listen(blocks_of(x, counter=used))
    assert np.array_equal(w, A.window(x, A.find_onset(x)))
    assert len(used) == 28  # pencere dolunca durur: (50-12)*160 + 16000 = 22080 örnek = 28 blok


def test_listen_times_out_on_endless_noise():
    def endless():
        for i in range(10_000):
            used.append(i)
            yield noise(800, 50, seed=i)

    used = []
    assert A.listen(endless()) is None
    assert len(used) == (A.BLANK + A.TIMEOUT) * A.FRAME // 800  # 3,3 sn = 66 blok


def test_check_flags():
    base = noise(A.WIN, 50)
    clean = place(base, 1920, burst(6400, 8000))
    assert A.check(clean) == []
    assert "kırpılma" in A.check(place(base, 1920, burst(6400, 40000)))
    assert "sonda ses var" in A.check(place(base, 14000, burst(2000, 8000)))
    assert "çok sessiz" in A.check(place(base, 1920, burst(6400, 150)))


def test_word_ms():
    w = place(noise(A.WIN, 50), 1920, burst(11200, 8000))  # 700 ms
    assert 690 <= A.word_ms(w) <= 720


def test_names(tmp_path):
    assert A.speaker_id("Ayşe Nur") == "aysenur"
    assert A.speaker_id("İLKER") == "ilker"
    assert A.speaker_id("Çağrı Öz-Şükrü") == "cagriozsukru"
    with pytest.raises(ValueError):
        A.speaker_id("—")
    assert A.wav_name("on_bir", "ali", "x1") == "on_bir.ali_x1.wav"
    w = noise(A.WIN, 3000)
    path = tmp_path / "on" / "on.ali_1.wav"
    A.save_wav(path, w)
    back = A.load_wav(path)
    assert back.dtype == np.int16 and np.array_equal(back, w)


def test_labels():
    assert A.LABELS[0] == "sifir" and A.LABELS[15] == "on_bes" and len(A.LABELS) == 16
    assert set(A.SPOKEN) == set(A.LABELS) | {"noise", "unknown"}
    assert A.SPOKEN["on_uc"] == "on üç"
    assert len(A.UNKNOWN_WORDS) == 18 and "dokunmak" in A.UNKNOWN_WORDS


def test_frame_energy_is_exact_integer_formula():
    # kartın C kodu enerjiyi tamsayıyla hesaplar: (n·Σx² − (Σx)²) / n²; Python birebir aynısını vermeli
    x = np.random.default_rng(7).integers(-32768, 32768, 160 * 400).astype(np.int16)
    f = x.astype(np.int64).reshape(-1, 160)
    ref = (160 * (f * f).sum(1) - f.sum(1) ** 2) / 25600.0
    assert np.array_equal(A.frame_energy(x), ref)


def test_first_onset_matches_find_onset():
    x = utterance()
    assert A.first_onset(A.frame_energy(x)) == A.find_onset(x)
    e = np.full(40, 1000.0)  # taban 1000 → K × taban = 8000 < MIN_RMS², eşik 10000
    e[35:38] = 10000.0  # eşik tam 10000 (MIN_RMS²): eşit olan aşmış sayılmaz
    assert A.first_onset(e) is None
    e[35:38] = np.nextafter(10000.0, 1e9)
    assert A.first_onset(e) == 35
