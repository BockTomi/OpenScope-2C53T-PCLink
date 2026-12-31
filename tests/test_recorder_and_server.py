"""Tests for session recorder, replay, exports, and FastAPI/WebSocket server."""
from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from openscope_pclink.recorder import (
    RecordedDmmSample,
    RecordedScopeFrame,
    SessionRecorder,
)
from openscope_pclink.server import create_app


def test_recorder_roundtrip_and_exports(tmp_path: Path) -> None:
    rec = SessionRecorder(tmp_path)
    st = rec.start("bench")
    assert st["recording"] is True
    sid = st["session_id"]

    t0 = time.time()
    rec.add_scope_frame(
        RecordedScopeFrame(
            ts=t0,
            frame_id=2,
            sample_rate_hz=250_000,
            timebase_idx=8,
            counts_per_div=25,
            head_skip=1,
            ch1_samples=bytes([128 + (i % 20) for i in range(1024)]),
            ch1_uv_per_div=1_000_000,
            ch1_probe=0,
            ch1_zero=128.0,
            ch2_samples=bytes([128 - (i % 10) for i in range(1024)]),
            ch2_uv_per_div=1_000_000,
            ch2_probe=0,
            ch2_zero=128.0,
        )
    )
    rec.add_dmm_sample(
        RecordedDmmSample(
            ts=t0 + 0.05,
            update_count=1,
            value=14.23,
            display="14.230",
            unit="V",
            submode=0,
            submode_name="DC V",
            flags=4,
        )
    )
    saved = rec.stop()
    assert saved["saved"] is True
    assert saved["scope_frames"] == 1
    assert saved["dmm_samples"] == 1

    sessions = rec.list_sessions()
    assert len(sessions) == 1
    assert sessions[0]["session_id"] == sid

    fr = rec.load_frame(sid, 0)
    assert fr["total_frames"] == 1
    assert len(fr["ch1_counts"]) == 1024
    assert fr["dmm"]["display"] == "14.230"

    csv_text = rec.export_frame_csv(sid, 0)
    assert "ch1_volts" in csv_text
    assert rec.npz_path(sid).exists()
    assert rec.dmm_csv_path(sid).exists()


def test_fastapi_server_demo_rest_and_websocket(tmp_path: Path) -> None:
    app = create_app(sessions_dir=tmp_path, demo_mode=True)
    with TestClient(app) as client:
        r_meta = client.get("/api/meta")
        assert r_meta.status_code == 200
        assert "DC V" in r_meta.json()["meter_submodes"]

        r_idx = client.get("/")
        assert r_idx.status_code == 200
        assert "OpenScope-2C53T" in r_idx.text

        # Set param in demo mode
        r_p = client.post("/api/param", json={"key": "sg_freq", "value": 2500.0})
        assert r_p.status_code == 200
        assert r_p.json()["state"]["sg_freq"] == 2500.0

        # Record a few demo frames -> stop -> list -> replay -> export CSV
        assert client.post("/api/record/start", json={"label": "demo"}).status_code == 200
        time.sleep(0.4)
        stop_res = client.post("/api/record/stop").json()
        assert stop_res["saved"] is True
        assert stop_res["scope_frames"] >= 1
        assert stop_res["dmm_samples"] >= 1
        sid = stop_res["session_id"]

        r_fr = client.get(f"/api/sessions/{sid}/frame/0")
        assert r_fr.status_code == 200
        assert len(r_fr.json()["scope"]["ch1"]) > 100

        r_csv = client.get(f"/api/sessions/{sid}/export/csv/0")
        assert r_csv.status_code == 200
        assert "sample_idx" in r_csv.text

        # WebSocket receives initial snapshot and handles DSP patch
        with client.websocket_connect("/ws") as ws:
            snap = ws.receive_json()
            assert snap["type"] == "snapshot"
            assert snap["demo_mode"] is True
            ws.send_json({"cmd": "dsp", "patch": {"math_op": "sub", "fft_enabled": True}})
            # Drain until we see updated dsp_cfg or scope with math/fft
            saw_update = False
            for _ in range(10):
                msg = ws.receive_json()
                if msg.get("type") == "dsp_cfg" and msg["dsp_cfg"]["fft_enabled"] is True:
                    saw_update = True
                    break
            assert saw_update

        # Live WiFi / LAN toggle ON -> verify URL -> toggle OFF cleanly
        r_lan0 = client.get("/api/lan/status")
        assert r_lan0.status_code == 200
        assert r_lan0.json()["enabled"] is False
        assert r_lan0.json()["can_toggle"] is True

        r_lan_on = client.post("/api/lan/toggle", json={"enabled": True})
        assert r_lan_on.status_code == 200
        assert r_lan_on.json()["enabled"] is True
        assert r_lan_on.json()["lan_url"] is not None

        r_lan_off = client.post("/api/lan/toggle", json={"enabled": False})
        assert r_lan_off.status_code == 200
        assert r_lan_off.json()["enabled"] is False
        assert r_lan_off.json()["lan_url"] is None
