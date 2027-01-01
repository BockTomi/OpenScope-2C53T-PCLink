"""FastAPI + WebSocket server for OpenScope-2C53T PC-Link Cockpit."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import socket
import sys
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .amp_bench import AmpBenchController
from .decoders import decode_protocol
from .dsp import compute_fft, compute_math, compute_measurements, counts_to_volts
from .fw_updater import FirmwareUpdater
from .poller import DeviceHub
from .probe_cal import ProbeCalController
from .protocol_ext import (
    ACQ_MODE_NAMES,
    METER_SUBMODE_NAMES,
    SIGGEN_WAVE_NAMES,
    TIMEBASE_LABELS,
    TRIG_MODE_NAMES,
    TRIG_STATE_NAMES,
    VDIV_LABELS,
)
from .recorder import SessionRecorder

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _default_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "OpenScope-2C53T-PCLink"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "OpenScope-2C53T-PCLink"
    return Path.home() / ".local" / "share" / "openscope-pclink"


DEFAULT_SESSIONS_DIR = _default_data_dir() / "sessions"


class ParamWrite(BaseModel):
    key: str
    value: Any


class ModeWrite(BaseModel):
    mode: int


class ActionWrite(BaseModel):
    action: int
    arg: int = 0


class ButtonWrite(BaseModel):
    button: str


class RecordStart(BaseModel):
    label: str = ""


class DspPatch(BaseModel):
    patch: dict[str, Any]


class DemoToggle(BaseModel):
    enabled: bool


class AmpConfigPatch(BaseModel):
    patch: dict[str, Any]


class BodeStart(BaseModel):
    f_start: float = 20.0
    f_stop: float = 20000.0
    points: int = 24
    gen_vpp: float = 1.0
    settle_s: float = 0.25


class PowerSweepStart(BaseModel):
    freq_hz: float = 1000.0
    vpp_start: float = 0.2
    vpp_stop: float = 2.5
    steps: int = 12
    settle_s: float = 0.3


class SlewStart(BaseModel):
    freq_hz: float = 1000.0
    gen_vpp: float = 1.0


class ProbeCalStart(BaseModel):
    channel: int = 1
    probe_10x: bool = True
    freq_hz: float = 1000.0
    vpp: float = 3.0


class ProbeCalStop(BaseModel):
    restore: bool = True


class ProbeCalZero(BaseModel):
    channel: int | None = None


class LanToggle(BaseModel):
    enabled: bool


class FwFlashRequest(BaseModel):
    source: str = "github"
    variant: str = "ownfpga"
    port: str | None = None


_LOCAL_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})


def _is_local_host(host: str | None) -> bool:
    return (host or "") in _LOCAL_HOSTS


class LanShareManager:
    """Dynamically opens/closes a secondary LAN Uvicorn listener without restarting."""

    def __init__(self, app: FastAPI, listen_port: int, cli_bound_all: bool) -> None:
        self._app = app
        self._listen_port = listen_port
        self._cli_bound_all = cli_bound_all
        self._lock = asyncio.Lock()
        self._server: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self.enabled: bool = cli_bound_all
        self.lan_ip: str = _local_lan_ip()
        self.bound_port: int = listen_port
        self.last_error: str | None = None

    def status(self, is_local: bool = True) -> dict[str, Any]:
        ip = _local_lan_ip() if not self.enabled else self.lan_ip
        url = f"http://{ip}:{self.bound_port}" if self.enabled else None
        return {
            "enabled": self.enabled,
            "lan_url": url,
            "lan_ip": ip,
            "port": self.bound_port,
            "can_toggle": is_local,
            "error": self.last_error,
        }

    async def _spawn_server(self, host: str, port: int) -> tuple[uvicorn.Server, asyncio.Task[None]]:
        cfg = uvicorn.Config(
            self._app,
            host=host,
            port=port,
            lifespan="off",
            log_level="warning",
            access_log=False,
        )
        srv = uvicorn.Server(cfg)
        srv.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        task: asyncio.Task[None] = asyncio.create_task(srv.serve())
        for _ in range(40):
            if srv.started:
                return srv, task
            if task.done():
                exc = task.exception() if not task.cancelled() else None
                raise OSError(str(exc or f"Failed to bind {host}:{port}"))
            await asyncio.sleep(0.05)
        if not srv.started:
            srv.should_exit = True
            task.cancel()
            raise OSError(f"Timed out binding {host}:{port}")
        return srv, task

    async def set_enabled(self, enabled: bool) -> dict[str, Any]:
        async with self._lock:
            self.last_error = None
            if enabled:
                self.lan_ip = _local_lan_ip()
                if self._cli_bound_all:
                    self.bound_port = self._listen_port
                    self.enabled = True
                    return self.status(True)
                if self._server is not None and self._task is not None and not self._task.done():
                    self.enabled = True
                    return self.status(True)

                # Prefer binding directly to detected LAN IP on the exact same port
                # (127.0.0.1:port and <lan_ip>:port coexist cleanly on Linux/macOS/Windows)
                candidates: list[tuple[str, int]] = []
                if self.lan_ip and self.lan_ip != "127.0.0.1":
                    candidates.append((self.lan_ip, self._listen_port))
                candidates.append(("0.0.0.0", self._listen_port + 1))

                last_err: str | None = None
                for host, port in candidates:
                    try:
                        srv, task = await self._spawn_server(host, port)
                        self._server = srv
                        self._task = task
                        self.bound_port = port
                        self.enabled = True
                        return self.status(True)
                    except OSError as exc:
                        last_err = str(exc)

                self.enabled = False
                self.last_error = last_err or "Could not open LAN port"
                return self.status(True)

            # Disable LAN sharing and close secondary listening socket immediately
            self.enabled = False
            await self._stop_secondary()
            return self.status(True)

    async def _stop_secondary(self) -> None:
        srv = self._server
        task = self._task
        self._server = None
        self._task = None
        if srv is not None:
            srv.should_exit = True
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(task, timeout=3.0)
            except (TimeoutError, asyncio.CancelledError, OSError, RuntimeError):
                task.cancel()

    async def stop(self) -> None:
        async with self._lock:
            self.enabled = False
            await self._stop_secondary()


def _local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def create_app(
    sessions_dir: Path | None = None,
    demo_mode: bool = False,
    port: str | None = None,
    lan_enabled: bool = False,
    listen_port: int = 8765,
) -> FastAPI:
    recorder = SessionRecorder(sessions_dir or DEFAULT_SESSIONS_DIR)
    ws_clients: set[WebSocket] = set()
    main_loop: asyncio.AbstractEventLoop | None = None

    def broadcast(msg: dict[str, Any]) -> None:
        if main_loop is None or not ws_clients:
            return
        text = json.dumps(msg, separators=(",", ":"))

        async def _send_all() -> None:
            dead: list[WebSocket] = []
            for ws in list(ws_clients):
                try:
                    await ws.send_text(text)
                except (WebSocketDisconnect, RuntimeError, OSError):
                    dead.append(ws)
            for ws in dead:
                ws_clients.discard(ws)

        main_loop.call_soon_threadsafe(lambda: asyncio.create_task(_send_all()))

    hub = DeviceHub(recorder=recorder, on_broadcast=broadcast, demo_mode=demo_mode, port=port)
    reports_dir = (sessions_dir.parent / "reports") if sessions_dir else (DEFAULT_SESSIONS_DIR.parent / "reports")
    fw_cache_dir = (sessions_dir.parent / "firmware_cache") if sessions_dir else (DEFAULT_SESSIONS_DIR.parent / "firmware_cache")
    amp_bench = AmpBenchController(hub=hub, reports_dir=reports_dir)
    probe_cal = ProbeCalController(hub=hub)
    fw_updater = FirmwareUpdater(hub=hub, cache_dir=fw_cache_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        nonlocal main_loop
        main_loop = asyncio.get_running_loop()
        hub.start()
        try:
            yield
        finally:
            await lan_manager.stop()
            hub.stop()

    app = FastAPI(title="OpenScope-2C53T PC-Link Cockpit", version="0.4.0-rc2", lifespan=lifespan)
    lan_manager = LanShareManager(app=app, listen_port=listen_port, cli_bound_all=lan_enabled)
    app.state.hub = hub
    app.state.recorder = recorder
    app.state.amp_bench = amp_bench
    app.state.probe_cal = probe_cal
    app.state.fw_updater = fw_updater
    app.state.lan_manager = lan_manager

    @app.middleware("http")
    async def lan_access_guard(request: Request, call_next):
        client_host = request.client.host if request.client else None
        if not _is_local_host(client_host) and not lan_manager.enabled:
            return JSONResponse({"detail": "WiFi / LAN sharing is disabled"}, status_code=403)
        return await call_next(request)

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/meta")
    async def api_meta(request: Request) -> dict[str, Any]:
        is_local = _is_local_host(request.client.host if request.client else None)
        lst = lan_manager.status(is_local=is_local)
        return {
            "version": "0.4.0-rc2",
            "meter_submodes": METER_SUBMODE_NAMES,
            "siggen_waves": SIGGEN_WAVE_NAMES,
            "acq_modes": ACQ_MODE_NAMES,
            "trig_modes": TRIG_MODE_NAMES,
            "trig_states": TRIG_STATE_NAMES,
            "vdiv_labels": VDIV_LABELS,
            "timebase_labels": TIMEBASE_LABELS,
            "lan_enabled": lst["enabled"],
            "lan_url": lst["lan_url"],
            "lan_can_toggle": lst["can_toggle"],
        }

    @app.get("/api/lan/status")
    async def api_lan_status(request: Request) -> dict[str, Any]:
        is_local = _is_local_host(request.client.host if request.client else None)
        return lan_manager.status(is_local=is_local)

    @app.post("/api/lan/toggle")
    async def api_lan_toggle(body: LanToggle, request: Request) -> dict[str, Any]:
        client_host = request.client.host if request.client else None
        if not _is_local_host(client_host):
            raise HTTPException(status_code=403, detail="WiFi / LAN sharing can only be toggled from the host PC")
        st = await lan_manager.set_enabled(body.enabled)
        if not st["enabled"]:
            for remote_ws in list(ws_clients):
                rhost = remote_ws.client.host if remote_ws.client else None
                if not _is_local_host(rhost):
                    with suppress(WebSocketDisconnect, RuntimeError, OSError):
                        await remote_ws.close(code=1008)
                    ws_clients.discard(remote_ws)
        broadcast({"type": "lan", "lan": st})
        return st

    @app.get("/api/snapshot")
    async def api_snapshot() -> dict[str, Any]:
        return hub.snapshot()

    @app.post("/api/param")
    async def api_set_param(body: ParamWrite) -> dict[str, Any]:
        ok, res, err = hub.send_command("set_param", body.key, body.value)
        if not ok:
            raise HTTPException(status_code=400, detail=err or "failed")
        return {"ok": True, "state": res}

    @app.post("/api/mode")
    async def api_set_mode(body: ModeWrite) -> dict[str, Any]:
        ok, res, err = hub.send_command("set_mode", body.mode)
        if not ok:
            raise HTTPException(status_code=400, detail=err or "failed")
        return {"ok": True, "state": res}

    @app.post("/api/action")
    async def api_action(body: ActionWrite) -> dict[str, Any]:
        ok, res, err = hub.send_command("action", body.action, body.arg)
        if not ok:
            raise HTTPException(status_code=400, detail=err or "failed")
        return {"ok": True, "result": res}

    @app.post("/api/button")
    async def api_button(body: ButtonWrite) -> dict[str, Any]:
        ok, res, err = hub.send_command("press", body.button)
        if not ok:
            raise HTTPException(status_code=400, detail=err or "failed")
        return {"ok": True, "result": res}

    @app.post("/api/reconnect")
    async def api_reconnect() -> dict[str, Any]:
        ok, res, err = hub.send_command("reconnect")
        return {"ok": ok, "result": res, "error": err}

    @app.post("/api/dsp")
    async def api_dsp(body: DspPatch) -> dict[str, Any]:
        return {"ok": True, "dsp_cfg": hub.update_dsp_cfg(body.patch)}

    @app.post("/api/demo")
    async def api_demo(body: DemoToggle) -> dict[str, Any]:
        return hub.set_demo_mode(body.enabled)

    # ── Session Recording & Offline Playback ──
    @app.post("/api/record/start")
    async def api_rec_start(body: RecordStart) -> dict[str, Any]:
        st = recorder.start(body.label)
        broadcast({"type": "recorder", "recorder": st})
        return st

    @app.post("/api/record/stop")
    async def api_rec_stop() -> dict[str, Any]:
        res = recorder.stop()
        broadcast({"type": "recorder", "recorder": recorder.status()})
        return res

    @app.get("/api/sessions")
    async def api_sessions() -> dict[str, Any]:
        return {"sessions": recorder.list_sessions()}

    @app.get("/api/sessions/{session_id}")
    async def api_session_detail(session_id: str) -> dict[str, Any]:
        try:
            return recorder.load_session(session_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

    @app.get("/api/sessions/{session_id}/frame/{index}")
    async def api_session_frame(session_id: str, index: int) -> dict[str, Any]:
        try:
            raw = recorder.load_frame(session_id, index)
        except (FileNotFoundError, IndexError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None

        fm = raw["meta"]
        sr = float(fm["sample_rate_hz"] or 0)
        p1 = 10.0 if fm["ch1_probe"] else 1.0
        p2 = 10.0 if fm["ch2_probe"] else 1.0
        ch1_v = (
            counts_to_volts(
                np.array(raw["ch1_counts"], dtype=np.uint8),
                fm["ch1_uv_per_div"],
                fm["counts_per_div"],
                fm["ch1_zero"],
                p1,
                fm["head_skip"],
            )
            if raw["ch1_counts"] is not None
            else None
        )
        ch2_v = (
            counts_to_volts(
                np.array(raw["ch2_counts"], dtype=np.uint8),
                fm["ch2_uv_per_div"],
                fm["counts_per_div"],
                fm["ch2_zero"],
                p2,
                fm["head_skip"],
            )
            if raw["ch2_counts"] is not None
            else None
        )
        cfg = hub.dsp_cfg
        math_op = str(cfg.get("math_op", "off"))
        math_v = compute_math(ch1_v, ch2_v, math_op) if (math_op != "off" and ch1_v is not None and ch2_v is not None) else None
        fft_res = None
        if cfg.get("fft_enabled"):
            src = int(cfg.get("fft_channel", 1))
            tgt = math_v if src == 0 else (ch1_v if src == 1 else ch2_v)
            if tgt is not None and len(tgt) >= 16:
                fft_res = compute_fft(tgt, sr, window=str(cfg.get("fft_window", "hann")))
        dec_res = None
        if cfg.get("decoder_enabled"):
            dec_res = decode_protocol(
                str(cfg.get("decoder_protocol", "can")),
                ch1_v,
                ch2_v,
                sr,
                cfg.get("decoder_params"),
            )

        return {
            "index": index,
            "total_frames": raw["total_frames"],
            "meta": fm,
            "dmm": raw["dmm"],
            "scope": {
                "ts": fm["ts"],
                "frame_id": fm["frame_id"],
                "sample_rate_hz": sr,
                "timebase_idx": fm["timebase_idx"],
                "counts_per_div": fm["counts_per_div"],
                "ch1": [round(float(v), 5) for v in ch1_v] if ch1_v is not None else None,
                "ch2": [round(float(v), 5) for v in ch2_v] if ch2_v is not None else None,
                "math": [round(float(v), 5) for v in math_v] if math_v is not None else None,
                "math_op": math_op,
                "ch1_v_per_div": round(fm["ch1_uv_per_div"] * p1 / 1e6, 5) if fm["ch1_uv_per_div"] else None,
                "ch2_v_per_div": round(fm["ch2_uv_per_div"] * p2 / 1e6, 5) if fm["ch2_uv_per_div"] else None,
                "meas_ch1": compute_measurements(ch1_v, sr) if ch1_v is not None else None,
                "meas_ch2": compute_measurements(ch2_v, sr) if ch2_v is not None else None,
                "meas_math": compute_measurements(math_v, sr) if math_v is not None else None,
                "fft": fft_res,
                "decoder": dec_res,
            },
        }

    @app.get("/api/sessions/{session_id}/export/csv/{index}")
    async def api_export_csv(session_id: str, index: int) -> PlainTextResponse:
        try:
            text = recorder.export_frame_csv(session_id, index)
        except (FileNotFoundError, IndexError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        return PlainTextResponse(
            content=text,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{session_id}_f{index}.csv"'},
        )

    @app.get("/api/sessions/{session_id}/export/npz")
    async def api_export_npz(session_id: str) -> FileResponse:
        try:
            path = recorder.npz_path(session_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        return FileResponse(path, filename=f"{session_id}_frames.npz")

    @app.get("/api/sessions/{session_id}/export/dmm")
    async def api_export_dmm(session_id: str) -> FileResponse:
        try:
            path = recorder.dmm_csv_path(session_id)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None
        return FileResponse(path, filename=f"{session_id}_dmm.csv")

    # ── Phase 3: Amplifier Benchmark Suite ──
    @app.get("/api/amp/status")
    async def api_amp_status() -> dict[str, Any]:
        return amp_bench.live_snapshot()

    @app.post("/api/amp/config")
    async def api_amp_config(body: AmpConfigPatch) -> dict[str, Any]:
        return {"ok": True, "config": amp_bench.update_config(body.patch)}

    @app.post("/api/amp/bode")
    async def api_amp_bode(body: BodeStart) -> dict[str, Any]:
        try:
            return amp_bench.start_bode_sweep(
                f_start=body.f_start,
                f_stop=body.f_stop,
                points=body.points,
                gen_vpp=body.gen_vpp,
                settle_s=body.settle_s,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None

    @app.post("/api/amp/power-sweep")
    async def api_amp_power_sweep(body: PowerSweepStart) -> dict[str, Any]:
        try:
            return amp_bench.start_power_sweep(
                freq_hz=body.freq_hz,
                vpp_start=body.vpp_start,
                vpp_stop=body.vpp_stop,
                steps=body.steps,
                settle_s=body.settle_s,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None

    @app.post("/api/amp/dc-offset")
    async def api_amp_dc_offset() -> dict[str, Any]:
        return amp_bench.run_dc_offset()

    @app.post("/api/amp/slew")
    async def api_amp_slew(body: SlewStart) -> dict[str, Any]:
        return amp_bench.run_slew_rate(freq_hz=body.freq_hz, gen_vpp=body.gen_vpp)

    @app.post("/api/amp/cancel")
    async def api_amp_cancel() -> dict[str, Any]:
        return amp_bench.cancel_task()

    @app.get("/api/amp/report")
    async def api_amp_report() -> HTMLResponse:
        doc, path = amp_bench.generate_html_report()
        return HTMLResponse(
            content=doc,
            headers={"X-Report-Path": str(path)},
        )

    # ── Probe Calibration / Compensation Assistant ──
    @app.get("/api/probe-cal/status")
    async def api_probe_cal_status() -> dict[str, Any]:
        return probe_cal.live_status()

    @app.post("/api/probe-cal/start")
    async def api_probe_cal_start(body: ProbeCalStart) -> dict[str, Any]:
        return probe_cal.start(
            channel=body.channel,
            probe_10x=body.probe_10x,
            freq_hz=body.freq_hz,
            vpp=body.vpp,
        )

    @app.post("/api/probe-cal/stop")
    async def api_probe_cal_stop(body: ProbeCalStop) -> dict[str, Any]:
        return probe_cal.stop(restore=body.restore)

    @app.post("/api/probe-cal/zero")
    async def api_probe_cal_zero(body: ProbeCalZero) -> dict[str, Any]:
        return probe_cal.measure_zero(channel=body.channel)

    # ── In-UI Firmware Updater (localhost-only) ──
    def _require_local_fw(request: Request) -> None:
        client_host = request.client.host if request.client else None
        if not _is_local_host(client_host):
            raise HTTPException(status_code=403, detail="Firmware update is only allowed from the host PC")

    @app.get("/api/fw/status")
    async def api_fw_status(request: Request) -> dict[str, Any]:
        _require_local_fw(request)
        return fw_updater.status()

    @app.post("/api/fw/check")
    async def api_fw_check(request: Request) -> dict[str, Any]:
        _require_local_fw(request)
        return await asyncio.to_thread(fw_updater.check_github)

    @app.post("/api/fw/upload")
    async def api_fw_upload(request: Request, filename: str = "custom.bin") -> dict[str, Any]:
        _require_local_fw(request)
        data = await request.body()
        res = fw_updater.stage_custom_upload(filename, data)
        if not res["ok"]:
            raise HTTPException(status_code=400, detail=res.get("error", "Invalid firmware binary"))
        return res

    @app.post("/api/fw/flash")
    async def api_fw_flash(body: FwFlashRequest, request: Request) -> dict[str, Any]:
        _require_local_fw(request)
        try:
            return fw_updater.start_flash(source=body.source, variant=body.variant, port=body.port)
        except (RuntimeError, ValueError) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        client_host = ws.client.host if ws.client else None
        if not _is_local_host(client_host) and not lan_manager.enabled:
            await ws.close(code=1008)
            return
        await ws.accept()
        ws_clients.add(ws)
        try:
            await ws.send_text(json.dumps(hub.snapshot(), separators=(",", ":")))
            while True:
                raw = await ws.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                kind = msg.get("cmd")
                if kind == "set_param":
                    ok, _, err = hub.send_command("set_param", msg.get("key"), msg.get("value"))
                    if not ok:
                        await ws.send_text(json.dumps({"type": "error", "error": err}))
                elif kind == "set_mode":
                    ok, _, err = hub.send_command("set_mode", int(msg.get("mode", 0)))
                    if not ok:
                        await ws.send_text(json.dumps({"type": "error", "error": err}))
                elif kind == "action":
                    ok, _, err = hub.send_command("action", int(msg.get("action", 0)), int(msg.get("arg", 0)))
                    if not ok:
                        await ws.send_text(json.dumps({"type": "error", "error": err}))
                elif kind == "press":
                    hub.send_command("press", msg.get("button"))
                elif kind == "dsp":
                    hub.update_dsp_cfg(msg.get("patch", {}))
        except WebSocketDisconnect:
            pass
        finally:
            ws_clients.discard(ws)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenScope-2C53T PC-Link Cockpit Server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (use 0.0.0.0 for LAN/WiFi access)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP/WebSocket port")
    parser.add_argument("--lan", action="store_true", help="Expose on 0.0.0.0 for tablet/phone viewing over LAN")
    parser.add_argument("--serial", default=None, help="Explicit serial port (auto-detects 2e3c:5740 by default)")
    parser.add_argument("--demo", action="store_true", help="Start in Demo Simulator mode (no hardware required)")
    parser.add_argument("--sessions-dir", type=Path, default=DEFAULT_SESSIONS_DIR, help="Directory for recorded sessions")
    args = parser.parse_args()

    host = "0.0.0.0" if args.lan else args.host
    lan_enabled = args.lan or host == "0.0.0.0"
    app = create_app(
        sessions_dir=args.sessions_dir,
        demo_mode=args.demo,
        port=args.serial,
        lan_enabled=lan_enabled,
        listen_port=args.port,
    )
    uvicorn.run(app, host=host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
