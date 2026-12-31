"""Unit tests for DSP scaling, measurements, math channels, and FFT."""
from __future__ import annotations

import math

import numpy as np
import pytest

from openscope_pclink.dsp import (
    compute_fft,
    compute_math,
    compute_measurements,
    counts_to_volts,
)


def test_counts_to_volts_scaling() -> None:
    # 1 V/div, 25 counts/div -> 0.04 V/count; zero=128; head_skip=1
    samples = bytes([0, 128, 153, 103])
    v = counts_to_volts(samples, uv_per_div=1_000_000, counts_per_div=25, zero_count=128.0, probe_mult=1.0, head_skip=1)
    assert len(v) == 3
    assert v[0] == pytest.approx(0.0, abs=1e-6)
    assert v[1] == pytest.approx(1.0, abs=1e-6)
    assert v[2] == pytest.approx(-1.0, abs=1e-6)


def test_measurements_sine_and_square() -> None:
    sr = 100_000.0
    t = np.arange(1000) / sr
    sine = 2.0 * np.sin(2.0 * math.pi * 1000.0 * t)
    m = compute_measurements(sine, sr)
    assert m["vpp"] == pytest.approx(4.0, rel=0.02)
    assert m["vrms"] == pytest.approx(2.0 / math.sqrt(2.0), rel=0.02)
    assert m["freq_hz"] == pytest.approx(1000.0, rel=0.01)
    assert m["duty_pct"] == pytest.approx(50.0, abs=1.5)

    # 25% duty cycle pulse at 2 kHz
    phase = (t * 2000.0) % 1.0
    pulse = np.where(phase < 0.25, 3.3, 0.0)
    mp = compute_measurements(pulse, sr)
    assert mp["freq_hz"] == pytest.approx(2000.0, rel=0.01)
    assert mp["duty_pct"] == pytest.approx(25.0, abs=2.5)


def test_math_channels() -> None:
    a = np.array([3.0, 2.0, -1.0])
    b = np.array([1.0, -2.0, 4.0])
    assert np.allclose(compute_math(a, b, "sub"), [2.0, 4.0, -5.0])
    assert np.allclose(compute_math(a, b, "add"), [4.0, 0.0, 3.0])
    assert np.allclose(compute_math(a, b, "mul"), [3.0, -4.0, -4.0])


def test_fft_peak_and_thd() -> None:
    sr = 100_000.0
    n = 1024
    t = np.arange(n) / sr
    # 2 kHz fundamental (1 Vrms = sqrt(2) Vpk) + 10% 3rd harmonic at 6 kHz
    sig = math.sqrt(2.0) * (np.sin(2.0 * math.pi * 2000.0 * t) + 0.10 * np.sin(2.0 * math.pi * 6000.0 * t))
    res = compute_fft(sig, sr, window="hann")
    assert res["peak_freq_hz"] == pytest.approx(2000.0, rel=0.02)
    assert res["peak_dbv"] == pytest.approx(0.0, abs=1.0)
    assert res["thd_pct"] == pytest.approx(10.0, abs=1.5)
