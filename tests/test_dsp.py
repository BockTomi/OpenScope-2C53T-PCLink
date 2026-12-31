"""Unit tests for DSP scaling, measurements, math channels, and FFT."""
from __future__ import annotations

import math

import numpy as np
import pytest

from openscope_pclink.dsp import (
    MeasurementSmoother,
    apply_noise_filter,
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


def test_noise_filter_and_measurement_smoother() -> None:
    rng = np.random.default_rng(42)
    sr = 250_000.0
    t = np.arange(1024) / sr
    clean = 2.0 * np.sin(2.0 * math.pi * 1000.0 * t)
    noisy = clean + rng.normal(0.0, 0.25, size=clean.size)

    raw_err = float(np.std(noisy - clean))
    med_err = float(np.std(apply_noise_filter(noisy, "medium") - clean))
    str_err = float(np.std(apply_noise_filter(noisy, "strong") - clean))
    assert med_err < raw_err * 0.65
    assert str_err < raw_err * 0.50

    # Measurement smoother calms tiny noise jitter and snaps instantly on real step jumps
    sm = MeasurementSmoother(alpha=0.25)
    m0 = sm.update("ch1", {"vpp": 3.00, "vrms": 1.06, "vavg": 0.0, "vmin": -1.5, "vmax": 1.5, "freq_hz": 1000.0, "duty_pct": 50.0})
    m1 = sm.update("ch1", {"vpp": 3.20, "vrms": 1.10, "vavg": 0.0, "vmin": -1.6, "vmax": 1.6, "freq_hz": 1005.0, "duty_pct": 50.0})
    assert m0 is not None and m1 is not None
    assert 3.02 < m1["vpp"] < 3.10  # Smoothed instead of jumping full +0.20 V

    # Real large jump (3 V -> 10 V) snaps immediately with zero lag
    m2 = sm.update("ch1", {"vpp": 10.0, "vrms": 3.53, "vavg": 0.0, "vmin": -5.0, "vmax": 5.0, "freq_hz": 1000.0, "duty_pct": 50.0})
    assert m2 is not None and m2["vpp"] == pytest.approx(10.0, abs=0.01)


def test_adc_rail_clipping_227_and_3() -> None:
    """2C53T FPGA stores (ADC - 28), so top rail is 227 and bottom rail is <= 3."""
    volts = np.zeros(128, dtype=np.float64)
    assert compute_measurements(volts, 100_000.0, raw_counts=np.full(128, 227, dtype=np.uint8))["clipped"] is True
    assert compute_measurements(volts, 100_000.0, raw_counts=np.full(128, 3, dtype=np.uint8))["clipped"] is True
    assert compute_measurements(volts, 100_000.0, raw_counts=np.full(128, 128, dtype=np.uint8))["clipped"] is False
