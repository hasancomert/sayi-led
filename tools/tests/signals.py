"""Testler için sentetik ses: gürültü, 1 kHz "kelime", yerleştirme."""
import numpy as np

import audio as A


def noise(n, rms, seed=0):
    return np.round(np.random.default_rng(seed).normal(0, rms, n)).astype(np.int16)


def burst(n, amp):
    t = np.arange(n) / A.SR
    return np.clip(np.round(amp * np.sin(2 * np.pi * 1000 * t)), -32768, 32767).astype(np.int16)


def place(x, at, part):
    x = x.copy()
    x[at:at + len(part)] += part
    return x


def utterance(word_at=8000, word_len=8000, total=40000, amp=8000):
    return place(noise(total, 50), word_at, burst(word_len, amp))
