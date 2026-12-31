"""Unit and API tests for Oscilloscope Probe Calibration / Compensation Assistant."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from openscope_pclink.probe_cal import analyze_probe_compensation
from openscope_pclink.server import create_app


def _synth_square(
    sr: float = 250_000.0,
    n: int = 1024,
    freq: float = 1000.0,
    vpp: float = 3.0,
    mode: str = "optimal",
) -> np.ndarray:
    t = np.arange(n) / sr
    period = 1.0 / freq
    phase = (t % period) / period
    out = np.zeros(n, dtype=np.float64)
    tau = 0.09 * (period * 0.5)
    for i, p in enumerate(phase):
        if p < 0.5:
            dt = p * period
            if mode == "optimal":
                out[i] = vpp
            elif mode == "under":
                # RC low-pass rounded rising edge
                out[i] = vpp * (1.0 - 0.35 * np.exp(-dt / tau))
            elif mode == "over":
                # Capacitive peaking spike on rising edge
                out[i] = vpp * (1.0 + 0.32 * np.exp(-dt / (tau * 0.8)))
        else:
            dt = (p - 0.5) * period
            if mode == "optimal":
                out[i] = 0.0
            elif mode == "under":
                out[i] = vpp * (0.35 * np.exp(-dt / tau))
            elif mode == "over":
                out[i] = -vpp * (0.32 * np.exp(-dt / (tau * 0.8)))
    return out


def test_probe_compensation_optimal_under_over() -> None:
    opt = analyze_probe_compensation(_synth_square(mode="optimal"), 250_000.0)
    assert opt["valid"] is True
    assert opt["status"] == "optimal"
    assert opt["overshoot_pct"] < 2.0
    assert opt["undershoot_pct"] < 2.0
    assert opt["freq_hz"] == pytest.approx(1000.0, rel=0.05)
    assert len(opt["corner_preview"]) == 64

    und = analyze_probe_compensation(_synth_square(mode="under"), 250_000.0)
    assert und["valid"] is True
    assert und["status"] == "under"
    assert und["undershoot_pct"] > 8.0

    ovr = analyze_probe_compensation(_synth_square(mode="over"), 250_000.0)
    assert ovr["valid"] is True
    assert ovr["status"] == "over"
    assert ovr["overshoot_pct"] > 10.0


def test_probe_attenuation_mismatch_and_no_signal() -> None:
    # 10x probe switch while scope is set to 1x -> 0.30 Vpp instead of 3.0 Vpp
    m1 = analyze_probe_compensation(_synth_square(vpp=0.30, mode="optimal"), 250_000.0, expected_vpp=3.0)
    assert m1["status"] == "mismatch_10x_on_1x"

    # 1x probe switch while scope is set to 10x -> 30 Vpp instead of 3.0 Vpp
    m2 = analyze_probe_compensation(_synth_square(vpp=30.0, mode="optimal"), 250_000.0, expected_vpp=3.0)
    assert m2["status"] == "mismatch_1x_on_10x"

    # Flat noise -> no_signal
    flat = np.zeros(1024, dtype=np.float64)
    ns = analyze_probe_compensation(flat, 250_000.0)
    assert ns["status"] == "no_signal"


def test_probe_cal_api_lifecycle(tmp_path: Path) -> None:
    app = create_app(sessions_dir=tmp_path / "sessions", demo_mode=True)
    with TestClient(app) as client:
        time.sleep(0.2)
        r_start = client.post("/api/probe-cal/start", json={"channel": 1, "probe_10x": True})
        assert r_start.status_code == 200
        d = r_start.json()
        assert d["active"] is True
        assert d["channel"] == 1
        assert d["probe_10x"] is True

        r_zero = client.post("/api/probe-cal/zero", json={"channel": 1})
        assert r_zero.status_code == 200
        assert r_zero.json()["valid"] is True

        r_st = client.get("/api/probe-cal/status")
        assert r_st.status_code == 200
        assert r_st.json()["active"] is True

        r_stop = client.post("/api/probe-cal/stop", json={"restore": True})
        assert r_stop.status_code == 200
        assert r_stop.json()["active"] is False
