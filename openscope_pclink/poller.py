"""Background worker polling the OpenScope-2C53T (or demo simulator) with 2-way sync."""
from __future__ import annotations

import logging
import math
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from openscope import proto
from openscope.device import DeviceError, Nak, Timeout
from openscope.link import NoDevice, candidate_ports

from .decoders import decode_protocol
from .dsp import (
    MeasurementSmoother,
    apply_noise_filter,
    compute_fft,
    compute_math,
    compute_measurements,
    counts_to_volts,
)
from .protocol_ext import (
    METER_SUBMODE_NAMES,
    ExtendedDevice,
    nak_code_name,
)
from .recorder import RecordedDmmSample, RecordedScopeFrame, SessionRecorder

LOG = logging.getLogger(__name__)


@dataclass
class _CmdRequest:
    kind: str  # "set_param", "set_mode", "action", "press", "reconnect"
    args: tuple[Any, ...]
    done: threading.Event
    result: Any = None
    error: str | None = None


class DeviceHub:
    """Manages live USB CDC connection to 2C53T, DSP processing, DMM trend, and recording."""

    def __init__(
        self,
        recorder: SessionRecorder,
        on_broadcast: Callable[[dict[str, Any]], None] | None = None,
        demo_mode: bool = False,
        port: str | None = None,
    ) -> None:
        self.recorder = recorder
        self.on_broadcast = on_broadcast
        self.demo_mode = demo_mode
        self.port = port

        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._serial_suspended = threading.Event()
        self._serial_released = threading.Event()
        self._serial_released.set()
        self._thread: threading.Thread | None = None
        self._cmd_q: queue.Queue[_CmdRequest] = queue.Queue()

        self._dev: ExtendedDevice | None = None
        self.connected: bool = False
        self.last_error: str | None = None
        self.status_info: dict[str, Any] = {}
        self.device_state: dict[str, Any] = self._default_state()
        self.latest_scope: dict[str, Any] | None = None
        self.latest_raw_scope_v: dict[str, Any] | None = None
        self.latest_dmm: dict[str, Any] | None = None
        self.dmm_trend: deque[dict[str, Any]] = deque(maxlen=600)
        self._meas_smoother = MeasurementSmoother(alpha=0.22)
        self._avg_buf_ch1: deque[np.ndarray] = deque(maxlen=16)
        self._avg_buf_ch2: deque[np.ndarray] = deque(maxlen=16)
        self._avg_sig: tuple[Any, ...] | None = None

        # PC-side processing config (live editable via WebSocket/REST)
        self.dsp_cfg: dict[str, Any] = {
            "math_op": "off",        # off | sub | add | mul | sub_rev
            "noise_filter": "light", # off | light | medium | strong
            "frame_avg": 1,          # 1 | 4 | 8 | 16
            "meas_smooth": True,
            "fft_enabled": False,
            "fft_channel": 1,        # 1 | 2 | 0 (math)
            "fft_window": "hann",
            "decoder_enabled": False,
            "decoder_protocol": "can",
            "decoder_params": {"bitrate": 500000, "baud": 115200, "channel": 1},
            "ch1_probe_mult": 1.0,
            "ch2_probe_mult": 1.0,
        }

        self._last_frame_id: int = -1
        self._last_dmm_count: int = -1
        self._demo_tick: int = 0
        self._demo_t0: float = time.time()

    def _default_state(self) -> dict[str, Any]:
        return {
            "mode": 0,
            "running": 1,
            "timebase": 8,
            "sample_rate": 250000,
            "counts_per_div": 25,
            "trig_mode": 0,
            "trig_edge": 0,
            "trig_source": 0,
            "trig_level": 0,
            "trig_x": 125,
            "trig_state": 1,
            "ch1_enabled": 1,
            "ch1_vdiv": 6,
            "ch1_coupling": 0,
            "ch1_probe": 0,
            "ch1_uv_per_div": 1000000,
            "ch1_zero": 128.0,
            "ch2_enabled": 1,
            "ch2_vdiv": 6,
            "ch2_coupling": 0,
            "ch2_probe": 0,
            "ch2_uv_per_div": 1000000,
            "ch2_zero": 128.0,
            "meter_function": 0,
            "meter_rel": 0,
            "meter_hold": 0,
            "sg_wave": 0,
            "sg_freq": 1000.0,
            "sg_amp": 2.0,
            "sg_offset": 0.0,
            "sg_duty": 50,
            "sg_output": 1,
            "sg_freq_actual": 1000.0,
            "dual_dmm": 1,
            "acq_mode": 0,
            "acq_active": 0,
            "own_fpga": 1,
        }

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="openscope-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        self._close_dev()

    def _close_dev(self) -> None:
        if self._dev is not None:
            try:
                self._dev.close()
            except (OSError, DeviceError) as exc:
                LOG.debug("Ignoring close error: %s", exc)
            self._dev = None
        self.connected = False

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "type": "snapshot",
                "connected": self.connected,
                "demo_mode": self.demo_mode,
                "last_error": self.last_error,
                "ports": candidate_ports(),
                "status": dict(self.status_info),
                "state": dict(self.device_state),
                "dsp_cfg": dict(self.dsp_cfg),
                "scope": self.latest_scope,
                "dmm": self.latest_dmm,
                "dmm_trend": list(self.dmm_trend)[-200:],
                "recorder": self.recorder.status(),
            }

    def _reset_filters(self) -> None:
        self._avg_buf_ch1.clear()
        self._avg_buf_ch2.clear()
        self._meas_smoother.reset()

    def update_dsp_cfg(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            reset_needed = False
            for k, v in patch.items():
                if k in self.dsp_cfg:
                    if k == "decoder_params" and isinstance(v, dict):
                        self.dsp_cfg[k] = {**self.dsp_cfg[k], **v}
                    else:
                        if k in ("noise_filter", "frame_avg", "meas_smooth", "math_op"):
                            reset_needed = True
                        self.dsp_cfg[k] = v
            if reset_needed:
                self._reset_filters()
            cfg = dict(self.dsp_cfg)
        self._emit({"type": "dsp_cfg", "dsp_cfg": cfg})
        return cfg

    def set_demo_mode(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self.demo_mode = bool(enabled)
            if self.demo_mode:
                self.last_error = None
                self.device_state = self._default_state()
                self.status_info = {
                    "fw_version": "DEMO Simulator (no hardware connected)",
                    "proto_version": 1,
                    "battery_pct": 100,
                    "battery_mv": 4180,
                    "charging": True,
                    "mode": "scope",
                }
            else:
                self._last_frame_id = -1
        if not enabled:
            self.send_command("reconnect")
        self._emit(self.snapshot())
        return {"demo_mode": self.demo_mode}

    def send_command(self, kind: str, *args: Any, timeout: float = 4.0) -> tuple[bool, Any, str | None]:
        if self.demo_mode and kind != "reconnect":
            return self._handle_demo_command(kind, *args)
        req = _CmdRequest(kind=kind, args=args, done=threading.Event())
        self._cmd_q.put(req)
        if not req.done.wait(timeout=timeout):
            return False, None, "command timeout"
        return req.error is None, req.result, req.error

    def _handle_demo_command(self, kind: str, *args: Any) -> tuple[bool, Any, str | None]:
        with self._lock:
            st = self.device_state
            if kind == "set_mode":
                st["mode"] = int(args[0])
            elif kind == "set_param":
                key, val = str(args[0]), args[1]
                st[key] = val
                if key == "sg_freq":
                    st["sg_freq_actual"] = float(val) if st.get("sg_output") else 0.0
                elif key == "sg_output":
                    st["sg_freq_actual"] = float(st.get("sg_freq", 1000.0)) if int(val) else 0.0
                elif key == "acq_mode":
                    st["acq_active"] = int(val)
            elif kind == "action":
                if int(args[0]) == 1:
                    self.dmm_trend.clear()
            elif kind == "press":
                pass
            out = dict(st)
        self._emit({"type": "state", "state": out})
        return True, out, None

    def _emit(self, msg: dict[str, Any]) -> None:
        if self.on_broadcast is not None:
            try:
                self.on_broadcast(msg)
            except (RuntimeError, ValueError, OSError) as exc:
                LOG.debug("Broadcast callback failed: %s", exc)

    def suspend_serial(self, timeout: float = 3.0) -> None:
        """Pause polling and close USB serial port cleanly (e.g. before cdc_flash.py)."""
        self._serial_suspended.set()
        if self._thread is not None and self._thread.is_alive():
            self._serial_released.wait(timeout=timeout)
        else:
            self._close_dev()

    def resume_serial(self) -> None:
        """Resume polling and reconnect to the 2C53T after flashing."""
        with self._lock:
            self._last_frame_id = -1
        self._serial_suspended.clear()

    def _loop(self) -> None:
        last_state_t = 0.0
        last_dmm_t = 0.0
        last_connect_try = 0.0

        while not self._stop.is_set():
            if self._serial_suspended.is_set():
                if self._dev is not None:
                    self._close_dev()
                    self._emit({"type": "connection", "connected": False})
                self._serial_released.set()
                self._stop.wait(0.08)
                continue
            self._serial_released.clear()

            if self.demo_mode:
                self._step_demo()
                self._stop.wait(0.08)
                continue

            # Drain any pending user commands even while disconnected (reconnect)
            self._drain_commands()

            now = time.monotonic()
            if self._dev is None:
                if now - last_connect_try >= 1.5:
                    last_connect_try = now
                    self._try_connect()
                self._stop.wait(0.05)
                continue

            try:
                # 1. Refresh state periodically (~4 Hz) so physical button presses stay in sync
                if now - last_state_t >= 0.25:
                    last_state_t = now
                    st_frame = self._dev.status()
                    state = self._dev.get_state()
                    with self._lock:
                        self.status_info = {
                            "fw_version": st_frame.fw_version,
                            "proto_version": st_frame.proto_version,
                            "battery_pct": st_frame.battery_pct,
                            "battery_mv": st_frame.battery_mv,
                            "charging": st_frame.charging,
                            "mode": st_frame.mode_name,
                            "usb_tx_stalls": st_frame.usb_tx_stalls,
                            "usb_heals": st_frame.usb_heals,
                        }
                        self.device_state = state
                        self.last_error = None
                    self._emit({"type": "state", "state": state, "status": self.status_info})

                # 2. Scope waveform acquisition when in scope mode
                mode = self.device_state.get("mode", 0)
                if mode == 0:
                    ch1_on = bool(self.device_state.get("ch1_enabled", 1))
                    ch2_on = bool(self.device_state.get("ch2_enabled", 0))
                    mask = (1 if ch1_on else 0) | (2 if ch2_on else 0)
                    if mask:
                        try:
                            waves = self._dev.waveform(mask)
                            if waves and waves[0].frame_id != self._last_frame_id:
                                self._last_frame_id = waves[0].frame_id
                                self._process_live_waves(waves)
                        except Nak as e:
                            # NO_CAPTURE_DATA / NOT_READY / UNSUPPORTED_IN_MODE are normal transient states
                            if e.code not in (0x07, 0x0B, 0x0C):
                                self.last_error = nak_code_name(e)

                # 3. Multimeter polling in meter mode OR simultaneous dual_dmm scope mode
                dual = bool(self.device_state.get("dual_dmm", 0))
                if (mode == 1 or (mode == 0 and dual)) and (now - last_dmm_t >= 0.22):
                    last_dmm_t = now
                    try:
                        mr = self._dev.meter()
                        if mr.update_count != self._last_dmm_count:
                            self._last_dmm_count = mr.update_count
                            self._process_dmm(mr)
                    except Nak as e:
                        if e.code not in (0x07, 0x0C):
                            self.last_error = nak_code_name(e)

            except (DeviceError, Timeout, OSError) as exc:
                self.last_error = str(exc)
                self._close_dev()
                self._emit({"type": "connection", "connected": False, "error": self.last_error})

            self._stop.wait(0.025)

    def _try_connect(self) -> None:
        try:
            dev = ExtendedDevice.open(port=self.port, timeout=1.5)
            st_frame = dev.status()
            state = dev.get_state()
            self._dev = dev
            with self._lock:
                self.connected = True
                self.last_error = None
                self._last_frame_id = -1
                self._last_dmm_count = -1
                self.status_info = {
                    "fw_version": st_frame.fw_version,
                    "proto_version": st_frame.proto_version,
                    "battery_pct": st_frame.battery_pct,
                    "battery_mv": st_frame.battery_mv,
                    "charging": st_frame.charging,
                    "mode": st_frame.mode_name,
                    "usb_tx_stalls": st_frame.usb_tx_stalls,
                    "usb_heals": st_frame.usb_heals,
                }
                self.device_state = state
            self._emit(self.snapshot())
        except (NoDevice, DeviceError, Timeout, OSError) as exc:
            self.last_error = str(exc)

    def _drain_commands(self) -> None:
        while True:
            try:
                req = self._cmd_q.get_nowait()
            except queue.Empty:
                return
            try:
                if req.kind == "reconnect":
                    self._close_dev()
                    self._try_connect()
                    req.result = {"connected": self.connected}
                elif self._dev is None:
                    req.error = "device_not_connected"
                elif req.kind == "set_mode":
                    st = self._dev.set_mode(int(req.args[0]))
                    with self._lock:
                        self.device_state = st
                    req.result = st
                    self._emit({"type": "state", "state": st})
                elif req.kind == "set_param":
                    st = self._dev.set_param(req.args[0], req.args[1])
                    with self._lock:
                        self.device_state = st
                    req.result = st
                    self._emit({"type": "state", "state": st})
                elif req.kind == "action":
                    self._dev.action(int(req.args[0]), int(req.args[1]) if len(req.args) > 1 else 0)
                    if int(req.args[0]) == 1:
                        with self._lock:
                            self.dmm_trend.clear()
                    req.result = {"ok": True}
                elif req.kind == "press":
                    self._dev.press(req.args[0])
                    req.result = {"ok": True}
                else:
                    req.error = f"unknown command {req.kind}"
            except Nak as exc:
                req.error = f"NAK:{nak_code_name(exc)}"
            except (DeviceError, Timeout, OSError, ValueError) as exc:
                req.error = str(exc)
            finally:
                req.done.set()

    def _process_live_waves(self, waves: list[proto.Waveform]) -> None:
        ts = time.time()
        with self._lock:
            st = dict(self.device_state)
            cfg = dict(self.dsp_cfg)

        w1 = next((w for w in waves if w.channel == 0), None)
        w2 = next((w for w in waves if w.channel == 1), None)
        ref = w1 or w2
        assert ref is not None

        sr = float(ref.sample_rate_hz or st.get("sample_rate") or 0)
        z1 = float(st.get("ch1_zero", 128.0))
        z2 = float(st.get("ch2_zero", 128.0))
        p1 = 10.0 if st.get("ch1_probe", 0) else 1.0
        p2 = 10.0 if st.get("ch2_probe", 0) else 1.0
        p1 *= float(cfg.get("ch1_probe_mult", 1.0))
        p2 *= float(cfg.get("ch2_probe_mult", 1.0))

        ch1_v = counts_to_volts(w1.samples, w1.uv_per_div, w1.counts_per_div, z1, p1, w1.head_skip) if w1 else None
        ch2_v = counts_to_volts(w2.samples, w2.uv_per_div, w2.counts_per_div, z2, p2, w2.head_skip) if w2 else None

        self.recorder.add_scope_frame(
            RecordedScopeFrame(
                ts=ts,
                frame_id=ref.frame_id,
                sample_rate_hz=ref.sample_rate_hz,
                timebase_idx=ref.timebase_idx,
                counts_per_div=ref.counts_per_div,
                head_skip=ref.head_skip,
                ch1_samples=w1.samples if w1 else None,
                ch1_uv_per_div=w1.uv_per_div if w1 else 0,
                ch1_probe=int(st.get("ch1_probe", 0)),
                ch1_zero=z1,
                ch2_samples=w2.samples if w2 else None,
                ch2_uv_per_div=w2.uv_per_div if w2 else 0,
                ch2_probe=int(st.get("ch2_probe", 0)),
                ch2_zero=z2,
            )
        )

        payload = self._build_scope_payload(
            ts=ts,
            frame_id=ref.frame_id,
            sample_rate_hz=sr,
            timebase_idx=ref.timebase_idx,
            counts_per_div=ref.counts_per_div,
            ch1_v=ch1_v,
            ch2_v=ch2_v,
            ch1_raw=np.frombuffer(w1.body, dtype=np.uint8) if w1 else None,
            ch2_raw=np.frombuffer(w2.body, dtype=np.uint8) if w2 else None,
            ch1_uv_per_div=int((w1.uv_per_div if w1 else 0) * p1),
            ch2_uv_per_div=int((w2.uv_per_div if w2 else 0) * p2),
            cfg=cfg,
        )
        with self._lock:
            self.latest_scope = payload
        self._emit({"type": "scope", "scope": payload, "recorder": self.recorder.status()})

    def _build_scope_payload(
        self,
        *,
        ts: float,
        frame_id: int,
        sample_rate_hz: float,
        timebase_idx: int,
        counts_per_div: int,
        ch1_v: np.ndarray | None,
        ch2_v: np.ndarray | None,
        ch1_raw: np.ndarray | None,
        ch2_raw: np.ndarray | None,
        ch1_uv_per_div: int,
        ch2_uv_per_div: int,
        cfg: dict[str, Any],
    ) -> dict[str, Any]:
        # Preserve true unfiltered voltage arrays & raw ADC min/max for Probe Cal & Amp Bench
        self.latest_raw_scope_v = {
            "frame_id": frame_id,
            "sample_rate_hz": sample_rate_hz,
            "ch1": ch1_v.copy() if ch1_v is not None else None,
            "ch2": ch2_v.copy() if ch2_v is not None else None,
            "ch1_raw_min": int(np.min(ch1_raw)) if ch1_raw is not None and len(ch1_raw) > 0 else None,
            "ch1_raw_max": int(np.max(ch1_raw)) if ch1_raw is not None and len(ch1_raw) > 0 else None,
            "ch2_raw_min": int(np.min(ch2_raw)) if ch2_raw is not None and len(ch2_raw) > 0 else None,
            "ch2_raw_max": int(np.max(ch2_raw)) if ch2_raw is not None and len(ch2_raw) > 0 else None,
        }

        # Reset PC-side frame averager & measurement smoother on scale/timebase change
        sig = (
            sample_rate_hz,
            timebase_idx,
            ch1_uv_per_div,
            ch2_uv_per_div,
            len(ch1_v) if ch1_v is not None else 0,
            len(ch2_v) if ch2_v is not None else 0,
        )
        if sig != self._avg_sig:
            self._avg_sig = sig
            self._reset_filters()

        # Optional PC-side multi-frame averaging (silky smooth periodic signals, drops noise by sqrt(N))
        frame_avg = max(1, min(16, int(cfg.get("frame_avg", 1))))
        if frame_avg > 1:
            if ch1_v is not None:
                self._avg_buf_ch1.append(ch1_v)
                while len(self._avg_buf_ch1) > frame_avg:
                    self._avg_buf_ch1.popleft()
                ch1_v = np.mean(np.stack(self._avg_buf_ch1, axis=0), axis=0)
            if ch2_v is not None:
                self._avg_buf_ch2.append(ch2_v)
                while len(self._avg_buf_ch2) > frame_avg:
                    self._avg_buf_ch2.popleft()
                ch2_v = np.mean(np.stack(self._avg_buf_ch2, axis=0), axis=0)

        # Optional zero-phase spatial low-pass noise filter (off | light | medium | strong)
        nf = str(cfg.get("noise_filter", "off"))
        if nf != "off":
            if ch1_v is not None:
                ch1_v = apply_noise_filter(ch1_v, nf)
            if ch2_v is not None:
                ch2_v = apply_noise_filter(ch2_v, nf)

        math_op = str(cfg.get("math_op", "off"))
        math_v: np.ndarray | None = None
        if math_op != "off" and ch1_v is not None and ch2_v is not None:
            math_v = compute_math(ch1_v, ch2_v, math_op)

        fft_res = None
        if cfg.get("fft_enabled"):
            src = int(cfg.get("fft_channel", 1))
            target = math_v if src == 0 else (ch1_v if src == 1 else ch2_v)
            if target is not None and len(target) >= 16:
                fft_res = compute_fft(target, sample_rate_hz, window=str(cfg.get("fft_window", "hann")))

        dec_res = None
        if cfg.get("decoder_enabled"):
            dec_res = decode_protocol(
                str(cfg.get("decoder_protocol", "can")),
                ch1_v,
                ch2_v,
                sample_rate_hz,
                cfg.get("decoder_params"),
            )

        smooth_on = bool(cfg.get("meas_smooth", True))
        m1 = self._meas_smoother.update("ch1", compute_measurements(ch1_v, sample_rate_hz, ch1_raw) if ch1_v is not None else None, smooth_on)
        m2 = self._meas_smoother.update("ch2", compute_measurements(ch2_v, sample_rate_hz, ch2_raw) if ch2_v is not None else None, smooth_on)
        mm = self._meas_smoother.update("math", compute_measurements(math_v, sample_rate_hz) if math_v is not None else None, smooth_on)

        return {
            "ts": ts,
            "frame_id": frame_id,
            "sample_rate_hz": sample_rate_hz,
            "timebase_idx": timebase_idx,
            "counts_per_div": counts_per_div,
            "ch1": [round(float(v), 5) for v in ch1_v] if ch1_v is not None else None,
            "ch2": [round(float(v), 5) for v in ch2_v] if ch2_v is not None else None,
            "math": [round(float(v), 5) for v in math_v] if math_v is not None else None,
            "math_op": math_op,
            "ch1_v_per_div": round(ch1_uv_per_div / 1e6, 5) if ch1_uv_per_div else None,
            "ch2_v_per_div": round(ch2_uv_per_div / 1e6, 5) if ch2_uv_per_div else None,
            "meas_ch1": m1,
            "meas_ch2": m2,
            "meas_math": mm,
            "fft": fft_res,
            "decoder": dec_res,
        }

    def _process_dmm(self, mr: proto.MeterReading) -> None:
        ts = time.time()
        sname = METER_SUBMODE_NAMES[mr.submode] if 0 <= mr.submode < len(METER_SUBMODE_NAMES) else f"Mode {mr.submode}"
        item = {
            "ts": ts,
            "update_count": mr.update_count,
            "value": mr.value,
            "display": mr.display,
            "unit": mr.unit,
            "submode": mr.submode,
            "submode_name": sname,
            "flags": mr.flags,
            "is_ac": mr.ac,
            "is_hold": mr.hold,
            "result_class": mr.result,
        }
        self.recorder.add_dmm_sample(
            RecordedDmmSample(
                ts=ts,
                update_count=mr.update_count,
                value=mr.value,
                display=mr.display,
                unit=mr.unit,
                submode=mr.submode,
                submode_name=sname,
                flags=mr.flags,
            )
        )
        with self._lock:
            self.latest_dmm = item
            self.dmm_trend.append({"ts": ts, "value": mr.value, "unit": mr.unit})
            trend_tail = list(self.dmm_trend)[-200:]
        self._emit({"type": "dmm", "dmm": item, "dmm_trend": trend_tail, "recorder": self.recorder.status()})

    def _step_demo(self) -> None:
        """Generate clean realistic demo waveforms + DMM reading when hardware is disconnected."""
        self._demo_tick += 1
        ts = time.time()
        t_rel = ts - self._demo_t0
        with self._lock:
            st = dict(self.device_state)
            cfg = dict(self.dsp_cfg)

        sr = 250000.0
        n = 1023
        t = np.arange(n, dtype=np.float64) / sr
        freq = float(st.get("sg_freq", 1000.0)) if st.get("sg_output", 1) else 1000.0
        amp = float(st.get("sg_amp", 2.0)) * 0.5
        phase = (t_rel * 0.5) % (2.0 * math.pi) if st.get("running", 1) else 0.0

        # CH1: clean sine with slight 3rd harmonic; CH2: square wave at same frequency
        ch1_v = amp * np.sin(2.0 * math.pi * freq * t + phase) + 0.04 * amp * np.sin(6.0 * math.pi * freq * t + phase)
        ch1_v += np.random.normal(0.0, 0.008, size=n)
        ch2_v = np.where(np.sin(2.0 * math.pi * freq * t + phase - 0.5) >= 0, 1.5, -1.5) + np.random.normal(0.0, 0.01, size=n)

        if st.get("running", 1):
            ch1_arr = ch1_v if st.get("ch1_enabled", 1) else None
            ch2_arr = ch2_v if st.get("ch2_enabled", 1) else None
            raw1 = np.clip(128.0 + ch1_v * 25.0, 0, 255).astype(np.uint8) if ch1_arr is not None else None
            raw2 = np.clip(128.0 + ch2_v * 25.0, 0, 255).astype(np.uint8) if ch2_arr is not None else None
            self.recorder.add_scope_frame(
                RecordedScopeFrame(
                    ts=ts,
                    frame_id=self._demo_tick * 2,
                    sample_rate_hz=int(sr),
                    timebase_idx=int(st.get("timebase", 8)),
                    counts_per_div=25,
                    head_skip=0,
                    ch1_samples=raw1.tobytes() if raw1 is not None else None,
                    ch1_uv_per_div=1000000,
                    ch1_probe=int(st.get("ch1_probe", 0)),
                    ch1_zero=128.0,
                    ch2_samples=raw2.tobytes() if raw2 is not None else None,
                    ch2_uv_per_div=1000000,
                    ch2_probe=int(st.get("ch2_probe", 0)),
                    ch2_zero=128.0,
                )
            )
            payload = self._build_scope_payload(
                ts=ts,
                frame_id=self._demo_tick * 2,
                sample_rate_hz=sr,
                timebase_idx=int(st.get("timebase", 8)),
                counts_per_div=25,
                ch1_v=ch1_arr,
                ch2_v=ch2_arr,
                ch1_raw=raw1,
                ch2_raw=raw2,
                ch1_uv_per_div=1000000,
                ch2_uv_per_div=1000000,
                cfg=cfg,
            )
            with self._lock:
                self.latest_scope = payload
            self._emit({"type": "scope", "scope": payload, "recorder": self.recorder.status()})

        if self._demo_tick % 3 == 0 and (st.get("mode", 0) == 1 or st.get("dual_dmm", 1)):
            sub = int(st.get("meter_function", 0))
            # Realistic steady DC supply with tiny meter noise + occasional small load dip (not a sine wave)
            load_dip = -0.045 if (int(t_rel) % 14) in (5, 6, 7) else 0.0
            jitter = float(np.random.normal(0.0, 0.0025))
            val = 14.240 + load_dip + jitter
            unit = "V"
            if sub == 6:
                val, unit = 4.682 + float(np.random.normal(0.0, 0.003)), "kOhm"
            elif sub == 3:
                val, unit = 3.420 - load_dip * 8.0 + float(np.random.normal(0.0, 0.01)), "A"
            elif sub == 10:
                val, unit = 26.4 + float(np.random.normal(0.0, 0.05)), "C"
            mr = proto.MeterReading(
                update_count=self._demo_tick,
                value=round(val, 4),
                raw_bcd=int(val * 100),
                decimal_pos=2,
                result_class=1,
                flags=0x04,
                submode=sub,
                unit_variant=0,
                unit=unit,
                display=f"{val:.3f}",
            )
            self._process_dmm(mr)
