"""Unit and API integration tests for Phase 3 Car Amplifier Benchmark Suite."""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from openscope_pclink.amp_bench import (
    choose_timebase_for_freq,
    classify_dc_offset,
    compute_bode_summary,
    compute_power_metrics,
    compute_slew_and_overshoot,
    extract_amp_signal,
)
from openscope_pclink.server import create_app


def test_timebase_picker_across_audio_band() -> None:
    for f in (20.0, 50.0, 200.0, 1000.0, 5000.0, 20000.0):
        code = choose_timebase_for_freq(f)
        assert 4 <= code <= 20


def test_power_clipping_and_efficiency_btl() -> None:
    sr = 100_000.0
    t = np.arange(1024) / sr
    # BTL: CH1 = +10 Vpk sine, CH2 = -10 Vpk sine -> differential = 20 Vpk (14.142 Vrms)
    # Into 4 Ohm -> P_rms = (14.142^2)/4 = 50.0 W
    ch1 = 10.0 * np.sin(2.0 * math.pi * 1000.0 * t)
    ch2 = -10.0 * np.sin(2.0 * math.pi * 1000.0 * t)
    sc = {
        "sample_rate_hz": sr,
        "ch1": ch1.tolist(),
        "ch2": ch2.tolist(),
        "meas_ch1": {"clipped": False},
        "meas_ch2": {"clipped": False},
    }
    sig, out_sr, clipped = extract_amp_signal(sc, "btl")
    assert sig is not None
    assert out_sr == sr
    assert not clipped

    pm = compute_power_metrics(sig, sr, load_ohm=4.0, v_supply=14.4, i_supply=5.0)
    assert pm["valid"] is True
    assert pm["p_rms_w"] == pytest.approx(50.0, rel=0.02)
    assert pm["clip_status"] == "clean"
    assert pm["p_in_w"] == pytest.approx(72.0, rel=0.01)
    assert pm["efficiency_pct"] == pytest.approx(69.4, abs=1.5)

    # Hard-clipped waveform -> triggers hard_clip (>10% THD)
    clipped_wave = np.clip(25.0 * np.sin(2.0 * math.pi * 1000.0 * t), -14.0, 14.0)
    pm_clip = compute_power_metrics(clipped_wave, sr, load_ohm=4.0)
    assert pm_clip["thd_pct"] is not None and pm_clip["thd_pct"] > 10.0
    assert pm_clip["clip_status"] == "hard_clip"


def test_bode_3db_cutoff_interpolation() -> None:
    # Synthetic 1st-order bandpass: HPF @ 30 Hz, LPF @ 15 kHz
    freqs = np.geomspace(10.0, 25000.0, 40)
    pts = []
    for f in freqs:
        hp = (f / 30.0) / math.sqrt(1.0 + (f / 30.0) ** 2)
        lp = 1.0 / math.sqrt(1.0 + (f / 15000.0) ** 2)
        pts.append({"freq_hz": float(f), "vrms": 10.0 * hp * lp})
    summary = compute_bode_summary(pts, ref_freq_hz=1000.0)
    assert summary["f_low_3db"] == pytest.approx(30.0, rel=0.08)
    assert summary["f_high_3db"] == pytest.approx(15000.0, rel=0.08)
    assert summary["flatness_db"] is not None and summary["flatness_db"] < 1.5


def test_slew_rate_and_dc_offset_classification() -> None:
    sr = 1_000_000.0  # 1 MS/s -> 1 us per sample
    # Square wave transitioning from -10V to +10V linearly over 4 us -> 20V / 4us = 5.0 V/us
    # 10%-90% is 16V over 3.2 us -> slew rate = 5.0 V/us
    low = np.full(100, -10.0)
    ramp = np.linspace(-10.0, 10.0, 5)  # 4 us span
    high = np.full(100, 10.0)
    high[0] = 12.0  # 10% overshoot (2V over 20V span)
    wave = np.concatenate([low, ramp, high, low, ramp, high])
    res = compute_slew_and_overshoot(wave, sr)
    assert res["valid"] is True
    assert res["slew_rate_v_us"] == pytest.approx(5.0, rel=0.15)
    assert res["overshoot_pct"] == pytest.approx(10.0, abs=1.5)

    assert classify_dc_offset(5.0) == "ok"
    assert classify_dc_offset(-35.0) == "warn"
    assert classify_dc_offset(80.0) == "danger"


def test_amp_bench_api_sweeps_and_report(tmp_path: Path) -> None:
    app = create_app(sessions_dir=tmp_path / "sessions", demo_mode=True)
    with TestClient(app) as client:
        time.sleep(0.25)
        r_cfg = client.post("/api/amp/config", json={"patch": {"amp_name": "TestAmp 200W", "load_ohm": 4.0, "topology": "se"}})
        assert r_cfg.status_code == 200
        assert r_cfg.json()["config"]["amp_name"] == "TestAmp 200W"

        # Fast 6-point Bode sweep in demo mode
        r_bode = client.post("/api/amp/bode", json={"f_start": 20, "f_stop": 20000, "points": 6, "gen_vpp": 1.0, "settle_s": 0.05})
        assert r_bode.status_code == 200
        for _ in range(40):
            st = client.get("/api/amp/status").json()
            if not st["task"]["running"]:
                break
            time.sleep(0.1)
        st = client.get("/api/amp/status").json()
        assert st["task"]["running"] is False
        assert st["results"]["bode"] is not None
        assert len(st["results"]["bode"]["points"]) == 6

        # DC offset + Slew rate + HTML Report
        assert client.post("/api/amp/dc-offset").status_code == 200
        assert client.post("/api/amp/slew", json={"freq_hz": 1000, "gen_vpp": 1.0}).status_code == 200

        r_rep = client.get("/api/amp/report")
        assert r_rep.status_code == 200
        assert "TestAmp 200W" in r_rep.text
        assert "<svg" in r_rep.text
