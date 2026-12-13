"""Testler için sentetik ses: gürültü, 1 kHz "kelime", yerleştirme."""
import numpy as np

import audio as A


def noise(n, rms, seed=0):
    return np.round(np.random.default_rng(seed).normal(0, rms, n)).astype(np.int16)


def burst(n, amp):
    t = np.arange(n) / A.SR
    return np.clip(np.round(amp * np.sin(2 * np.pi * 1000 * t)), -32768, 32767).astype(np.int16)


def place(x, at, part):
    """part'ı x'e at'tan itibaren ekler (int16'da taşmasın diye doyarak)."""
    y = x.astype(np.int32)
    seg = y[at:at + len(part)]  # x'in sonunu aşan kısım kesilir
    seg += part[:len(seg)]
    return np.clip(y, -32768, 32767).astype(np.int16)


def sequence(n_words, word_len=6400, gap=19200, lead=8000, amp=8000):
    """Sayma kaydı benzeri: lead gürültü, sonra n kelime (word_len) ve aralarında gap gürültü. (sinyal, başlangıçlar)"""
    starts = [lead + i * (word_len + gap) for i in range(n_words)]
    x = noise(lead + n_words * (word_len + gap) + A.SR, 50)
    for s in starts:
        x = place(x, s, burst(word_len, amp))
    return x, starts


def utterance(word_at=8000, word_len=8000, total=40000, amp=8000):
    return place(noise(total, 50), word_at, burst(word_len, amp))
