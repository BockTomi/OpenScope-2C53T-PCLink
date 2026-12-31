"""Oscilloscope Probe Compensation / Calibration Assistant for FNIRSI 2C53T.

Uses the 2C53T's simultaneous built-in Signal Generator (GEN = 1 kHz, 3.0 Vpp,
50% square wave) and 2-channel Oscilloscope to guide 10x probe trimmer
compensation in real time:
  - Auto-configures GEN + Scope (DC coupling, 1 V/div effective, 100 us/div,
    rising-edge trigger at +1.5 V) with 1 click, saving previous settings for
    clean restore on exit.
  - Averages all captured rising edges to compute corner overshoot %,
    corner rounding/undercompensation %, frequency, duty cycle, Vpp, and
    1x/10x probe switch mismatch detection.
  - Produces a normalized averaged rising-edge trace for a live zoomed
    corner-overlay plot against an ideal square wave.
"""
from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from .poller import DeviceHub


def analyze_probe_compensation(
    samples: np.ndarray,
    sample_rate_hz: float,
    expected_vpp: float = 3.0,
    expected_freq_hz: float = 1000.0,
) -> dict[str, Any]:
    """Analyze a 1 kHz square wave capture for probe compensation quality."""
    arr = np.asarray(samples, dtype=np.float64)
    if arr.size < 40 or sample_rate_hz <= 0:
        return {"valid": False, "status": "no_signal", "reason": "insufficient_samples"}

    v_min = float(np.min(arr))
    v_max = float(np.max(arr))
    vpp = v_max - v_min
    v_p10 = float(np.percentile(arr, 10))
    v_p90 = float(np.percentile(arr, 90))
    step_rough = v_p90 - v_p10

    if vpp < 0.08 or step_rough < 0.05:
        return {
            "valid": False,
            "status": "no_signal",
            "vpp": round(vpp, 3),
            "v_min": round(v_min, 3),
            "v_max": round(v_max, 3),
        }

    # Detect 1x / 10x probe switch mismatch vs expected 3.0 Vpp GEN reference
    mismatch: str | None = None
    if expected_vpp >= 1.5:
        if 0.04 * expected_vpp <= step_rough <= 0.22 * expected_vpp:
            mismatch = "mismatch_10x_on_1x"
        elif step_rough >= 4.0 * expected_vpp:
            mismatch = "mismatch_1x_on_10x"

    mid = 0.5 * (v_p10 + v_p90)
    hyst = max(0.02, 0.12 * step_rough)

    # Schmitt-trigger edge detection (rising & falling crossings)
    state = 1 if arr[0] > mid else 0
    rising: list[int] = []
    falling: list[int] = []
    for i in range(1, arr.size):
        v = arr[i]
        if state == 0 and v >= mid + hyst:
            # Walk back slightly to exact mid crossing
            idx = i
            while idx > 0 and arr[idx - 1] > mid:
                idx -= 1
            rising.append(idx)
            state = 1
        elif state == 1 and v <= mid - hyst:
            idx = i
            while idx > 0 and arr[idx - 1] < mid:
                idx -= 1
            falling.append(idx)
            state = 0

    # Frequency and duty estimation
    freq_hz: float | None = None
    period_samples: float | None = None
    if len(rising) >= 2:
        diffs = np.diff(rising)
        med_p = float(np.median(diffs))
        if med_p > 4:
            period_samples = med_p
            freq_hz = float(sample_rate_hz / med_p)
    elif len(falling) >= 2:
        diffs = np.diff(falling)
        med_p = float(np.median(diffs))
        if med_p > 4:
            period_samples = med_p
            freq_hz = float(sample_rate_hz / med_p)

    duty_pct: float | None = None
    if period_samples and rising and falling:
        high_lens = []
        for r in rising:
            after = [f for f in falling if f > r]
            if after:
                hl = after[0] - r
                if 0.05 * period_samples <= hl <= 0.95 * period_samples:
                    high_lens.append(hl)
        if high_lens:
            duty_pct = float(100.0 * np.median(high_lens) / period_samples)

    if period_samples is None or not rising:
        return {
            "valid": True,
            "status": mismatch or "bad_freq",
            "vpp": round(vpp, 3),
            "v_step": round(step_rough, 3),
            "freq_hz": round(freq_hz, 1) if freq_hz else None,
            "duty_pct": round(duty_pct, 1) if duty_pct else None,
            "overshoot_pct": 0.0,
            "undershoot_pct": 0.0,
            "rise_time_us": None,
            "cycles_used": 0,
            "corner_preview": [],
        }

    half_n = max(12, round(period_samples * 0.5))
    pre_n = max(4, round(half_n * 0.25))
    post_n = round(half_n * 0.92)

    # Align and average all full rising-edge + high-plateau windows
    windows: list[np.ndarray] = []
    for r in rising:
        if r - pre_n >= 0 and r + post_n <= arr.size:
            windows.append(arr[r - pre_n : r + post_n])

    if not windows:
        return {
            "valid": True,
            "status": mismatch or "bad_freq",
            "vpp": round(vpp, 3),
            "v_step": round(step_rough, 3),
            "freq_hz": round(freq_hz, 1) if freq_hz else None,
            "duty_pct": round(duty_pct, 1) if duty_pct else None,
            "overshoot_pct": 0.0,
            "undershoot_pct": 0.0,
            "rise_time_us": None,
            "cycles_used": 0,
            "corner_preview": [],
        }

    avg_win = np.mean(np.stack(windows, axis=0), axis=0)
    # Pre-edge settled baseline (first 70% of pre_n)
    base_end = max(2, round(pre_n * 0.7))
    v_base = float(np.median(avg_win[:base_end]))

    # High-plateau settled value (60% .. 95% of the high half-cycle)
    hi_slice = avg_win[pre_n:]
    settle_a = max(3, round(hi_slice.size * 0.60))
    settle_b = max(settle_a + 2, round(hi_slice.size * 0.96))
    v_steady = float(np.median(hi_slice[settle_a:settle_b]))
    v_step = v_steady - v_base

    if v_step < 0.04:
        return {
            "valid": False,
            "status": "no_signal",
            "vpp": round(vpp, 3),
        }

    # Normalize averaged edge window: 0.0 = v_base, 1.0 = v_steady
    norm = (avg_win - v_base) / v_step
    hi_norm = norm[pre_n:]

    # 10% -> 90% rise time around the edge
    rise_time_us: float | None = None
    edge_zone = norm[max(0, pre_n - 8) : min(norm.size, pre_n + max(10, int(hi_norm.size * 0.35)))]
    idx10 = np.where(edge_zone >= 0.10)[0]
    idx90 = np.where(edge_zone >= 0.90)[0]
    if idx10.size > 0 and idx90.size > 0 and idx90[0] > idx10[0]:
        rise_time_us = round(float((idx90[0] - idx10[0]) / sample_rate_hz * 1e6), 2)

    # Corner region analysis:
    # - Overshoot: peak above 1.0 within first 40% of high plateau
    ov_end = max(4, round(hi_norm.size * 0.45))
    peak_norm = float(np.max(hi_norm[:ov_end]))
    overshoot_pct = max(0.0, (peak_norm - 1.0) * 100.0)

    # - Undercompensation (RC rounding): after rise completes (~4%..18% of half-cycle),
    #   an undercompensated probe sits noticeably below the settled 1.0 plateau
    #   and climbs monotonically toward 1.0.
    u_start = max(2, round(hi_norm.size * 0.04))
    u_end = max(u_start + 2, round(hi_norm.size * 0.18))
    early_level = float(np.mean(hi_norm[u_start:u_end]))
    undershoot_pct = max(0.0, (1.0 - early_level) * 100.0)

    # Downsample normalized window to 64 points for crisp frontend corner overlay
    x_old = np.linspace(0.0, 1.0, norm.size)
    x_new = np.linspace(0.0, 1.0, 64)
    corner_preview = [round(float(v), 4) for v in np.interp(x_new, x_old, norm)]
    edge_frac = round(float(pre_n / max(1, norm.size - 1)), 4)

    # Final classification
    freq_ok = freq_hz is not None and abs(freq_hz - expected_freq_hz) <= 0.20 * expected_freq_hz
    if mismatch:
        status = mismatch
    elif not freq_ok:
        status = "bad_freq"
    elif overshoot_pct >= 4.0 and overshoot_pct >= undershoot_pct:
        status = "over"
    elif undershoot_pct >= 4.0 and undershoot_pct > overshoot_pct:
        status = "under"
    else:
        status = "optimal"

    return {
        "valid": True,
        "status": status,
        "vpp": round(vpp, 3),
        "v_step": round(v_step, 3),
        "v_base": round(v_base, 3),
        "v_steady": round(v_steady, 3),
        "freq_hz": round(freq_hz, 1) if freq_hz else None,
        "duty_pct": round(duty_pct, 1) if duty_pct else None,
        "overshoot_pct": round(overshoot_pct, 1),
        "undershoot_pct": round(undershoot_pct, 1),
        "rise_time_us": rise_time_us,
        "cycles_used": len(windows),
        "edge_frac": edge_frac,
        "corner_preview": corner_preview,
    }


class ProbeCalController:
    """Manages 1-click 1 kHz square-wave probe compensation mode on FNIRSI 2C53T."""

    RESTORE_KEYS = (
        "running",
        "timebase",
        "trig_mode",
        "trig_source",
        "trig_edge",
        "trig_level",
        "ch1_enabled",
        "ch1_vdiv",
        "ch1_coupling",
        "ch1_probe",
        "ch2_enabled",
        "ch2_vdiv",
        "ch2_coupling",
        "ch2_probe",
        "sg_wave",
        "sg_freq",
        "sg_amp",
        "sg_duty",
        "sg_output",
    )

    def __init__(self, hub: DeviceHub) -> None:
        self.hub = hub
        self._lock = threading.Lock()
        self.active: bool = False
        self.channel: int = 1
        self.probe_10x: bool = True
        self.ref_freq_hz: float = 1000.0
        self.ref_vpp: float = 3.0
        self._saved_state: dict[str, Any] = {}
        self.last_zero: dict[str, Any] | None = None

    def start(
        self,
        channel: int = 1,
        probe_10x: bool = True,
        freq_hz: float = 1000.0,
        vpp: float = 3.0,
    ) -> dict[str, Any]:
        """Configure GEN = 1 kHz 3.0 Vpp square wave + ideal scope scale for probe calibration."""
        ch = 2 if int(channel) == 2 else 1
        is_10x = bool(probe_10x)
        freq = max(100.0, min(10000.0, float(freq_hz)))
        amp = max(0.5, min(3.3, float(vpp)))

        with self._lock:
            if not self.active:
                snap = dict((self.hub.snapshot() or {}).get("state") or {})
                self._saved_state = {k: snap[k] for k in self.RESTORE_KEYS if k in snap}
            self.active = True
            self.channel = ch
            self.probe_10x = is_10x
            self.ref_freq_hz = freq
            self.ref_vpp = amp

        # Set up Scope mode + chosen channel at 1.0 V/div effective, DC coupled, 100 us/div
        self.hub.send_command("set_mode", 0)
        self.hub.send_command("set_param", "running", 1)
        ch_prefix = f"ch{ch}"
        # Hardware vdiv index: 3 = 100 mV/div raw (1.0 V/div at 10x), 6 = 1 V/div raw (1.0 V/div at 1x)
        hw_vdiv = 3 if is_10x else 6
        self.hub.send_command("set_param", f"{ch_prefix}_enabled", 1)
        self.hub.send_command("set_param", f"{ch_prefix}_coupling", 0)  # DC
        self.hub.send_command("set_param", f"{ch_prefix}_probe", 1 if is_10x else 0)
        self.hub.send_command("set_param", f"{ch_prefix}_vdiv", hw_vdiv)

        # 100 us/div (code 12, 250 kS/s -> ~4.1 cycles of 1 kHz, 125 samples/half-cycle)
        self.hub.send_command("set_param", "timebase", 12)
        self.hub.send_command("set_param", "trig_mode", 0)  # Auto
        self.hub.send_command("set_param", "trig_source", ch - 1)
        self.hub.send_command("set_param", "trig_edge", 0)  # Rising
        # +1.5 div at 1 V/div -> ~32 rows above 0V (exact trig_level.c formula: 1.5*32*168/256 = 31.5)
        trig_rows = round((amp * 0.5) * 32.0 * 168.0 / 256.0)
        self.hub.send_command("set_param", "trig_level", max(-84, min(64, trig_rows)))

        # Enable simultaneous built-in Signal Generator: 1 kHz 3.0 Vpp Square 50%
        self.hub.send_command("set_param", "sg_wave", 1)  # Square
        self.hub.send_command("set_param", "sg_freq", freq)
        self.hub.send_command("set_param", "sg_amp", amp)
        self.hub.send_command("set_param", "sg_duty", 50)
        self.hub.send_command("set_param", "sg_output", 1)

        return self.live_status()

    def stop(self, restore: bool = True) -> dict[str, Any]:
        """Turn GEN off and optionally restore pre-calibration scope/GEN settings."""
        with self._lock:
            saved = dict(self._saved_state)
            self.active = False
            self._saved_state = {}

        self.hub.send_command("set_param", "sg_output", 0)
        if restore and saved:
            for k in self.RESTORE_KEYS:
                if k in saved and k != "sg_output":
                    self.hub.send_command("set_param", k, saved[k])
            if "sg_output" in saved:
                self.hub.send_command("set_param", "sg_output", saved["sg_output"])
        return self.live_status()

    def measure_zero(self, channel: int | None = None) -> dict[str, Any]:
        """Measure DC baseline offset on the selected channel (e.g. probe shorted to GND)."""
        ch = 2 if (channel or self.channel) == 2 else 1
        sc = self.hub.latest_scope
        if not sc:
            return {"valid": False, "error": "no_capture"}
        raw = sc.get("ch2" if ch == 2 else "ch1")
        if not raw:
            return {"valid": False, "error": "channel_disabled"}
        arr = np.asarray(raw, dtype=np.float64)
        mean_mv = round(float(np.mean(arr) * 1000.0), 2)
        rms_mv = round(float(np.std(arr) * 1000.0), 2)
        vdiv = float(sc.get("ch2_v_per_div" if ch == 2 else "ch1_v_per_div") or 1.0)
        # Within ~5% of a division (1-2 LSB of 8-bit ADC) is normal
        ok = abs(mean_mv) <= max(25.0, vdiv * 60.0)
        res = {
            "valid": True,
            "channel": ch,
            "offset_mv": mean_mv,
            "noise_rms_mv": rms_mv,
            "v_per_div": vdiv,
            "status": "ok" if ok else "warn",
            "ts": time.time(),
        }
        with self._lock:
            self.last_zero = res
        return res

    def live_status(self) -> dict[str, Any]:
        """Return current calibration state + live compensation analysis."""
        with self._lock:
            active = self.active
            ch = self.channel
            probe_10x = self.probe_10x
            freq = self.ref_freq_hz
            vpp = self.ref_vpp
            last_zero = self.last_zero

        raw_sc = getattr(self.hub, "latest_raw_scope_v", None) or self.hub.latest_scope
        analysis: dict[str, Any] = {"valid": False, "status": "no_signal"}
        if raw_sc:
            raw = raw_sc.get("ch2" if ch == 2 else "ch1")
            sr = float(raw_sc.get("sample_rate_hz") or 0.0)
            if raw is not None and len(raw) > 0 and sr > 0:
                analysis = analyze_probe_compensation(
                    np.asarray(raw, dtype=np.float64),
                    sr,
                    expected_vpp=vpp,
                    expected_freq_hz=freq,
                )

        return {
            "active": active,
            "channel": ch,
            "probe_10x": probe_10x,
            "ref_freq_hz": freq,
            "ref_vpp": vpp,
            "analysis": analysis,
            "zero": last_zero,
        }
