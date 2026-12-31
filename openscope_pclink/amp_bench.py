"""Phase 3 — FNIRSI 2C53T Amplifier Benchmark Suite (Normal / Single-Ended & Bridged / BTL).

Runs automated and live amplifier measurements using the 2C53T's simultaneous
3-in-1 hardware:
  - Built-in Signal Generator (DAC2, 0.1 Hz .. 25 kHz, 0 .. 3.3 Vpp)
  - 2-Channel Oscilloscope (CH1/CH2 normal single-ended, or CH1-CH2 bridged BTL)
  - Galvanically isolated SD7502 Multimeter (supply voltage / shunt current -> efficiency)
"""
from __future__ import annotations

import html
import json
import math
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from .dsp import ADC_RAIL_HI, ADC_RAIL_LO, compute_fft, compute_measurements

if TYPE_CHECKING:
    from .poller import DeviceHub

# Hardware sample rates per reg-0x01 code (ownfpga ladder, scope_timebase.c)
OWNFPGA_SAMPLE_RATES: dict[int, float] = {
    4: 125_000_000.0,
    5: 62_500_000.0,
    6: 25_000_000.0,
    7: 12_500_000.0,
    8: 5_000_000.0,
    9: 2_500_000.0,
    10: 1_250_000.0,
    11: 500_000.0,
    12: 250_000.0,
    13: 125_000.0,
    14: 50_000.0,
    15: 25_000.0,
    16: 12_500.0,
    17: 5_000.0,
    18: 2_500.0,
    19: 1_250.0,
    20: 500.0,
}

ADC_8BIT_THD_FLOOR_PCT = 0.5  # Honest practical 8-bit ADC THD floor


def choose_timebase_for_freq(freq_hz: float, target_cycles: float = 6.0, record_len: int = 1020) -> int:
    """Pick the reg-0x01 timebase code (4..20) that puts ~target_cycles into the 1024-sample record."""
    if freq_hz <= 0:
        return 12
    ideal_sr = (freq_hz * record_len) / max(1.0, target_cycles)
    best_code = 12
    best_err = float("inf")
    for code, sr in OWNFPGA_SAMPLE_RATES.items():
        # Ensure at least 2.5 cycles in window and >= 8 samples per cycle when possible
        cycles = (record_len / sr) * freq_hz
        spc = sr / freq_hz
        penalty = 0.0
        if cycles < 2.2:
            penalty += 100.0
        if spc < 6.0:
            penalty += 100.0
        err = abs(math.log10(sr / ideal_sr)) + penalty
        if err < best_err:
            best_err = err
            best_code = code
    return best_code


def extract_amp_signal(
    scope_payload: dict[str, Any],
    topology: str = "btl",
) -> tuple[np.ndarray | None, float, bool]:
    """Extract output voltage waveform (V) from a scope payload.

    topology:
      - 'btl': CH1 - CH2 (bridge-tied load, probes on SPK+ and SPK-, GND on chassis)
      - 'se' : CH1 single-ended (probe on SPK+, GND on SPK-/chassis)
      - 'se_ch2': CH2 single-ended
    Returns (volts_array, sample_rate_hz, clipped).
    """
    sr = float(scope_payload.get("sample_rate_hz") or 0.0)
    c1 = scope_payload.get("ch1")
    c2 = scope_payload.get("ch2")
    m1 = scope_payload.get("meas_ch1") or {}
    m2 = scope_payload.get("meas_ch2") or {}

    if topology == "btl":
        if not c1 or not c2:
            return None, sr, False
        n = min(len(c1), len(c2))
        arr = np.asarray(c1[:n], dtype=np.float64) - np.asarray(c2[:n], dtype=np.float64)
        clipped = bool(m1.get("clipped") or m2.get("clipped"))
        return arr, sr, clipped
    if topology == "se_ch2":
        if not c2:
            return None, sr, False
        return np.asarray(c2, dtype=np.float64), sr, bool(m2.get("clipped"))
    if not c1:
        return None, sr, False
    return np.asarray(c1, dtype=np.float64), sr, bool(m1.get("clipped"))


def compute_power_metrics(
    volts: np.ndarray,
    sample_rate_hz: float,
    load_ohm: float = 4.0,
    clipped_adc: bool = False,
    v_supply: float | None = None,
    i_supply: float | None = None,
) -> dict[str, Any]:
    """Compute true RMS power, clipping state, THD%, and optional efficiency."""
    if len(volts) < 16 or load_ohm <= 0:
        return {"valid": False}

    # Remove DC offset before AC audio RMS power calculation
    dc_v = float(np.mean(volts))
    ac = volts - dc_v
    vrms = float(np.sqrt(np.mean(ac * ac)))
    vpp = float(np.max(ac) - np.min(ac))
    irms = vrms / load_ohm
    p_rms = (vrms * vrms) / load_ohm
    p_peak = ((0.5 * vpp) ** 2) / load_ohm

    fft = compute_fft(ac, sample_rate_hz, window="hann", remove_dc=True) if sample_rate_hz > 0 else {}
    thd_pct = fft.get("thd_pct")
    freq_hz = fft.get("peak_freq_hz")
    below_floor = thd_pct is not None and thd_pct < ADC_8BIT_THD_FLOOR_PCT

    if clipped_adc:
        clip_status = "adc_rail"
    elif thd_pct is None or vrms < 0.03:
        clip_status = "no_signal"
        thd_pct = None if vrms < 0.03 else thd_pct
    elif thd_pct >= 10.0:
        clip_status = "hard_clip"
    elif thd_pct >= 1.0:
        clip_status = "clip_1pct"
    else:
        clip_status = "clean"

    p_in: float | None = None
    eff_pct: float | None = None
    p_loss: float | None = None
    if v_supply is not None and i_supply is not None and v_supply > 0 and i_supply > 0.05:
        p_in = v_supply * i_supply
        if p_in > 0:
            eff_pct = min(100.0, (p_rms / p_in) * 100.0)
            p_loss = max(0.0, p_in - p_rms)

    return {
        "valid": True,
        "load_ohm": round(load_ohm, 3),
        "vrms": round(vrms, 4),
        "vpp": round(vpp, 4),
        "irms": round(irms, 4),
        "dc_offset_mv": round(dc_v * 1000.0, 2),
        "p_rms_w": round(p_rms, 2),
        "p_peak_w": round(p_peak, 2),
        "freq_hz": freq_hz,
        "thd_pct": thd_pct,
        "thd_below_8bit_floor": below_floor,
        "clip_status": clip_status,
        "clipped_adc": clipped_adc,
        "v_supply": round(v_supply, 3) if v_supply is not None else None,
        "i_supply": round(i_supply, 3) if i_supply is not None else None,
        "p_in_w": round(p_in, 2) if p_in is not None else None,
        "p_loss_w": round(p_loss, 2) if p_loss is not None else None,
        "efficiency_pct": round(eff_pct, 1) if eff_pct is not None else None,
    }


def compute_bode_summary(points: list[dict[str, Any]], ref_freq_hz: float = 1000.0) -> dict[str, Any]:
    """Normalize Bode sweep points to ref_freq_hz (0 dB) and extract -3 dB bandwidth & flatness."""
    valid = [p for p in points if p.get("vrms") is not None and p["vrms"] > 1e-6]
    if not valid:
        return {"points": points, "ref_vrms": None, "f_low_3db": None, "f_high_3db": None, "flatness_db": None}

    # Reference point closest to ref_freq_hz (default 1 kHz)
    ref_pt = min(valid, key=lambda p: abs(math.log10(max(1.0, p["freq_hz"]) / ref_freq_hz)))
    ref_vrms = float(ref_pt["vrms"])

    norm_pts: list[dict[str, Any]] = []
    for p in points:
        cp = dict(p)
        v = p.get("vrms")
        cp["db_rel"] = round(20.0 * math.log10(v / ref_vrms), 2) if (v and v > 1e-6) else None
        norm_pts.append(cp)

    # Sort by frequency to find -3 dB crossings below and above ref_freq_hz
    sorted_pts = sorted([p for p in norm_pts if p["db_rel"] is not None], key=lambda p: p["freq_hz"])
    f_low: float | None = None
    f_high: float | None = None

    below_ref = [p for p in sorted_pts if p["freq_hz"] <= ref_pt["freq_hz"]]
    for idx in range(len(below_ref) - 1, 0, -1):
        hi_p = below_ref[idx]
        lo_p = below_ref[idx - 1]
        if hi_p["db_rel"] >= -3.0 and lo_p["db_rel"] < -3.0:
            frac = (-3.0 - lo_p["db_rel"]) / (hi_p["db_rel"] - lo_p["db_rel"])
            f_low = round(10.0 ** (math.log10(lo_p["freq_hz"]) + frac * (math.log10(hi_p["freq_hz"]) - math.log10(lo_p["freq_hz"]))), 1)
            break

    above_ref = [p for p in sorted_pts if p["freq_hz"] >= ref_pt["freq_hz"]]
    for idx in range(len(above_ref) - 1):
        lo_p = above_ref[idx]
        hi_p = above_ref[idx + 1]
        if lo_p["db_rel"] >= -3.0 and hi_p["db_rel"] < -3.0:
            frac = (-3.0 - lo_p["db_rel"]) / (hi_p["db_rel"] - lo_p["db_rel"])
            f_high = round(10.0 ** (math.log10(lo_p["freq_hz"]) + frac * (math.log10(hi_p["freq_hz"]) - math.log10(lo_p["freq_hz"]))), 1)
            break

    # Flatness within 100 Hz .. 10 kHz (or all points >= -3 dB)
    in_band = [p["db_rel"] for p in sorted_pts if 100.0 <= p["freq_hz"] <= 10000.0]
    if not in_band:
        in_band = [p["db_rel"] for p in sorted_pts]
    flatness = round(0.5 * (max(in_band) - min(in_band)), 2) if in_band else None

    return {
        "points": norm_pts,
        "ref_freq_hz": ref_pt["freq_hz"],
        "ref_vrms": round(ref_vrms, 4),
        "f_low_3db": f_low,
        "f_high_3db": f_high,
        "flatness_db": flatness,
    }


def compute_slew_and_overshoot(volts: np.ndarray, sample_rate_hz: float) -> dict[str, Any]:
    """Measure 10%-90% rise time, slew rate (V/us), and overshoot (%) on a square wave."""
    if len(volts) < 20 or sample_rate_hz <= 0:
        return {"valid": False, "error": "insufficient_samples"}

    # Estimate steady low and high plateaus using 15th and 85th percentiles
    v_low = float(np.percentile(volts, 15))
    v_high = float(np.percentile(volts, 85))
    span = v_high - v_low
    if span < 0.05:
        return {"valid": False, "error": "signal_too_small"}

    v10 = v_low + 0.10 * span
    v90 = v_low + 0.90 * span

    rise_times_s: list[float] = []
    i = 1
    n = len(volts)
    while i < n - 2:
        if volts[i - 1] < v10 <= volts[i]:
            t10 = (i - 1) + (v10 - volts[i - 1]) / max(1e-12, volts[i] - volts[i - 1])
            j = i
            while j < n and volts[j] < v90:
                j += 1
            if j < n and j > i - 1:
                t90 = (j - 1) + (v90 - volts[j - 1]) / max(1e-12, volts[j] - volts[j - 1])
                dt = (t90 - t10) / sample_rate_hz
                if dt > 0:
                    rise_times_s.append(dt)
                i = j + 1
                continue
        i += 1

    if not rise_times_s:
        return {"valid": False, "error": "no_rising_edge"}

    tr_s = float(np.median(rise_times_s))
    tr_us = tr_s * 1e6
    dv_10_90 = 0.8 * span
    slew_v_per_us = dv_10_90 / tr_us if tr_us > 0 else 0.0
    v_max = float(np.max(volts))
    overshoot_pct = max(0.0, ((v_max - v_high) / span) * 100.0)

    return {
        "valid": True,
        "v_low": round(v_low, 4),
        "v_high": round(v_high, 4),
        "v_span": round(span, 4),
        "rise_time_us": round(tr_us, 3),
        "slew_rate_v_us": round(slew_v_per_us, 3),
        "overshoot_pct": round(overshoot_pct, 2),
        "edges_measured": len(rise_times_s),
    }


def classify_dc_offset(dc_mv: float) -> str:
    a = abs(dc_mv)
    if a < 20.0:
        return "ok"
    if a < 50.0:
        return "warn"
    return "danger"


class AmpBenchController:
    """Orchestrates live & automated amplifier tests (Normal & Bridged/BTL) on top of DeviceHub."""

    def __init__(self, hub: DeviceHub, reports_dir: Path) -> None:
        self.hub = hub
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._worker: threading.Thread | None = None

        self.config: dict[str, Any] = {
            "amp_name": "Amplifier Benchmark",
            "load_ohm": 4.0,
            "topology": "se",           # se | se_ch2 | btl
            "v_supply_manual": 14.4,
            "dmm_mode": "manual",       # manual | v_bat | shunt_mv | direct_a
            "shunt_a": 50.0,            # e.g. 50 A / 75 mV shunt
            "shunt_mv": 75.0,
            "i_supply_manual": 0.0,
        }
        self.task: dict[str, Any] = {
            "running": False,
            "kind": None,               # bode | power_sweep | dc_offset | slew
            "progress": 0.0,
            "step": 0,
            "total": 0,
            "message": "",
            "error": None,
        }
        self.results: dict[str, Any] = {
            "bode": None,
            "power_sweep": None,
            "dc_offset": None,
            "slew_rate": None,
            "peak_power_1pct": None,
            "peak_power_10pct": None,
        }

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for k, v in patch.items():
                if k in self.config:
                    self.config[k] = v
            return dict(self.config)

    def _resolve_supply(self) -> tuple[float | None, float | None]:
        cfg = self.config
        dmm = self.hub.latest_dmm
        mode = str(cfg.get("dmm_mode", "manual"))
        v_sup = float(cfg.get("v_supply_manual") or 14.4)
        i_sup = float(cfg.get("i_supply_manual") or 0.0) or None

        if dmm and dmm.get("value") is not None:
            val = abs(float(dmm["value"]))
            unit = str(dmm.get("unit") or "")
            if mode == "v_bat":
                v_sup = val * 1e-3 if unit == "mV" else val
            elif mode == "shunt_mv":
                mv = val if unit == "mV" else val * 1000.0
                sh_mv = float(cfg.get("shunt_mv") or 75.0)
                sh_a = float(cfg.get("shunt_a") or 50.0)
                if sh_mv > 0:
                    i_sup = (mv / sh_mv) * sh_a
            elif mode == "direct_a":
                i_sup = val * 1e-3 if unit == "mA" else val
        return v_sup, i_sup

    def live_snapshot(self) -> dict[str, Any]:
        with self._lock:
            cfg = dict(self.config)
            tsk = dict(self.task)
            res = dict(self.results)

        live_power: dict[str, Any] = {"valid": False}
        sc = self.hub.latest_scope
        if sc:
            sig, sr, clipped = extract_amp_signal(sc, str(cfg["topology"]))
            if sig is not None and len(sig) >= 16:
                v_sup, i_sup = self._resolve_supply()
                live_power = compute_power_metrics(
                    sig,
                    sr,
                    load_ohm=float(cfg["load_ohm"]),
                    clipped_adc=clipped,
                    v_supply=v_sup,
                    i_supply=i_sup,
                )
        return {
            "config": cfg,
            "task": tsk,
            "live": live_power,
            "results": res,
        }

    def cancel_task(self) -> dict[str, Any]:
        self._stop_evt.set()
        if self._worker and self._worker.is_alive():
            self._worker.join(timeout=3.0)
        # Safety: ensure GEN output is turned off on cancel
        self.hub.send_command("set_param", "sg_output", 0)
        with self._lock:
            self.task["running"] = False
            self.task["message"] = "Cancelled"
            return dict(self.task)

    def _start_worker(self, kind: str, total: int, fn) -> dict[str, Any]:
        with self._lock:
            if self.task["running"]:
                raise RuntimeError("another amplifier test is already running")
            self._stop_evt.clear()
            self.task = {
                "running": True,
                "kind": kind,
                "progress": 0.0,
                "step": 0,
                "total": total,
                "message": f"Starting {kind}...",
                "error": None,
            }
        self._worker = threading.Thread(target=fn, name=f"amp-{kind}", daemon=True)
        self._worker.start()
        return dict(self.task)

    def _wait_fresh_scope(self, prev_fid: int, timeout_s: float = 2.0) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline and not self._stop_evt.is_set():
            sc = self.hub.latest_scope
            if sc and int(sc.get("frame_id") or 0) != prev_fid:
                return sc
            time.sleep(0.05)
        return self.hub.latest_scope

    @staticmethod
    def _channels_for_topo(topo: str) -> list[int]:
        if topo == "btl":
            return [1, 2]
        if topo == "se_ch2":
            return [2]
        return [1]

    def _extract_unfiltered_signal(self, sc: dict[str, Any], topo: str) -> tuple[np.ndarray | None, float, bool]:
        """Prefer raw unfiltered scope arrays when aligned with `sc` so PC LPF never skews Bode/Slew."""
        raw = self.hub.latest_raw_scope_v
        if raw and raw.get("frame_id") == sc.get("frame_id"):
            sr = float(raw.get("sample_rate_hz") or sc.get("sample_rate_hz") or 0.0)
            c1 = raw.get("ch1")
            c2 = raw.get("ch2")
            r1_clip = (
                raw.get("ch1_raw_min") is not None
                and raw.get("ch1_raw_max") is not None
                and (raw["ch1_raw_min"] <= ADC_RAIL_LO or raw["ch1_raw_max"] >= ADC_RAIL_HI)
            )
            r2_clip = (
                raw.get("ch2_raw_min") is not None
                and raw.get("ch2_raw_max") is not None
                and (raw["ch2_raw_min"] <= ADC_RAIL_LO or raw["ch2_raw_max"] >= ADC_RAIL_HI)
            )
            if topo == "btl":
                if c1 is not None and c2 is not None:
                    n = min(len(c1), len(c2))
                    return np.asarray(c1[:n], dtype=np.float64) - np.asarray(c2[:n], dtype=np.float64), sr, bool(r1_clip or r2_clip)
            elif topo == "se_ch2":
                if c2 is not None:
                    return np.asarray(c2, dtype=np.float64), sr, bool(r2_clip)
            elif c1 is not None:
                return np.asarray(c1, dtype=np.float64), sr, bool(r1_clip)
        return extract_amp_signal(sc, topo)

    def _autorange_vdiv(self, channels: list[int], max_steps: int = 8) -> None:
        """Auto-adjust V/div on active channels so the signal isn't railed at 227 or buried in 2-LSB noise."""
        if self.hub.demo_mode:
            return
        clipped_vdivs: dict[int, set[int]] = {ch: set() for ch in channels}
        for _ in range(max_steps):
            if self._stop_evt.is_set():
                return
            prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
            self._wait_fresh_scope(prev_fid, timeout_s=1.2)
            raw = self.hub.latest_raw_scope_v or {}
            st = self.hub.snapshot().get("state") or {}
            changed = False
            for ch in channels:
                rmin = raw.get(f"ch{ch}_raw_min")
                rmax = raw.get(f"ch{ch}_raw_max")
                if rmin is None or rmax is None:
                    continue
                vdiv = int(st.get(f"ch{ch}_vdiv", 5))
                is_clipped = (rmin <= ADC_RAIL_LO) or (rmax >= ADC_RAIL_HI)
                span = rmax - rmin
                if is_clipped:
                    clipped_vdivs[ch].add(vdiv)
                    if vdiv < 9:
                        self.hub.send_command("set_param", f"ch{ch}_vdiv", vdiv + 1)
                        changed = True
                elif span < 30 and vdiv > 0 and (vdiv - 1) not in clipped_vdivs[ch]:
                    self.hub.send_command("set_param", f"ch{ch}_vdiv", vdiv - 1)
                    changed = True
            if not changed:
                break
            time.sleep(0.28)

    def start_bode_sweep(
        self,
        f_start: float = 20.0,
        f_stop: float = 20000.0,
        points: int = 24,
        gen_vpp: float = 1.0,
        settle_s: float = 0.25,
    ) -> dict[str, Any]:
        f_start = max(10.0, min(20000.0, float(f_start)))
        f_stop = max(f_start + 1.0, min(25000.0, float(f_stop)))
        n_pts = max(5, min(60, int(points)))
        freqs = np.geomspace(f_start, f_stop, n_pts).tolist()
        gen_vpp = max(0.1, min(3.3, float(gen_vpp)))
        settle_s = max(0.05, min(2.0, float(settle_s)))

        def _run() -> None:
            pts: list[dict[str, Any]] = []
            try:
                topo = str(self.config["topology"])
                channels = self._channels_for_topo(topo)
                self.hub.send_command("set_mode", 0)
                self.hub.send_command("set_param", "running", 1)
                self.hub.send_command("set_param", "trig_mode", 0)
                for ch in channels:
                    self.hub.send_command("set_param", f"ch{ch}_enabled", 1)
                self.hub.send_command("set_param", "sg_wave", 0)  # Sine
                self.hub.send_command("set_param", "sg_amp", gen_vpp)
                self.hub.send_command("set_param", "sg_freq", 1000.0)
                self.hub.send_command("set_param", "timebase", choose_timebase_for_freq(1000.0))
                self.hub.send_command("set_param", "sg_output", 1)

                with self._lock:
                    self.task["message"] = "Auto-ranging V/div @ 1 kHz..."
                time.sleep(0.25)
                self._autorange_vdiv(channels)

                for idx, f_hz in enumerate(freqs):
                    if self._stop_evt.is_set():
                        break
                    tb = choose_timebase_for_freq(f_hz)
                    self.hub.send_command("set_param", "timebase", tb)
                    self.hub.send_command("set_param", "sg_freq", round(f_hz, 2))
                    time.sleep(settle_s)
                    prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
                    sc = self._wait_fresh_scope(prev_fid, timeout_s=1.8)
                    vrms = None
                    thd = None
                    clipped_flag = False
                    if sc:
                        sig, sr, clipped_flag = self._extract_unfiltered_signal(sc, topo)
                        if clipped_flag and not self.hub.demo_mode:
                            self._autorange_vdiv(channels, max_steps=3)
                            prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
                            sc = self._wait_fresh_scope(prev_fid, timeout_s=1.2)
                            if sc:
                                sig, sr, clipped_flag = self._extract_unfiltered_signal(sc, topo)
                        if sig is not None and len(sig) >= 16:
                            ac = sig - np.mean(sig)
                            v_meas = float(np.sqrt(np.mean(ac * ac)))
                            if not clipped_flag and v_meas >= 0.0005:
                                vrms = round(v_meas, 5)
                                # In demo mode simulate a realistic 20Hz-18kHz amp rolloff so sweeps are realistic
                                if self.hub.demo_mode:
                                    hp = (f_hz / 24.0) / math.sqrt(1.0 + (f_hz / 24.0) ** 2)
                                    lp = 1.0 / math.sqrt(1.0 + (f_hz / 18500.0) ** 2)
                                    vrms = round(vrms * hp * lp, 5)
                                fft = compute_fft(ac, sr, window="hann") if sr > 0 else {}
                                thd = fft.get("thd_pct")
                    pts.append({"freq_hz": round(f_hz, 2), "vrms": vrms, "thd_pct": thd, "timebase": tb, "clipped": clipped_flag})
                    summary = compute_bode_summary(pts)
                    with self._lock:
                        self.results["bode"] = summary
                        self.task["step"] = idx + 1
                        self.task["progress"] = round((idx + 1) / n_pts, 3)
                        if clipped_flag:
                            self.task["message"] = f"{f_hz:.1f} Hz -> ADC RAIL!"
                        else:
                            self.task["message"] = f"{f_hz:.1f} Hz -> {vrms if vrms is not None else '--'} Vrms"
                valid_cnt = sum(1 for p in pts if p.get("vrms") is not None)
                if valid_cnt < 2 and not self._stop_evt.is_set():
                    with self._lock:
                        self.task["error"] = "No measurable signal (check probe/GEN wiring & V/div)"
            except (RuntimeError, ValueError, OSError) as exc:
                with self._lock:
                    self.task["error"] = str(exc)
            finally:
                self.hub.send_command("set_param", "sg_output", 0)
                with self._lock:
                    self.task["running"] = False
                    if not self.task["error"]:
                        self.task["message"] = f"Bode sweep done ({len(pts)} pts)"

        return self._start_worker("bode", n_pts, _run)

    def start_power_sweep(
        self,
        freq_hz: float = 1000.0,
        vpp_start: float = 0.2,
        vpp_stop: float = 2.5,
        steps: int = 12,
        settle_s: float = 0.3,
    ) -> dict[str, Any]:
        freq_hz = max(20.0, min(20000.0, float(freq_hz)))
        vpp_start = max(0.1, min(3.2, float(vpp_start)))
        vpp_stop = max(vpp_start, min(3.3, float(vpp_stop)))
        n_steps = max(3, min(30, int(steps)))
        amps = np.linspace(vpp_start, vpp_stop, n_steps).tolist()
        settle_s = max(0.05, min(2.0, float(settle_s)))

        def _run() -> None:
            rows: list[dict[str, Any]] = []
            max_1pct: dict[str, Any] | None = None
            max_10pct: dict[str, Any] | None = None
            try:
                topo = str(self.config["topology"])
                channels = self._channels_for_topo(topo)
                load_ohm = float(self.config["load_ohm"])
                tb = choose_timebase_for_freq(freq_hz)
                self.hub.send_command("set_mode", 0)
                self.hub.send_command("set_param", "running", 1)
                self.hub.send_command("set_param", "trig_mode", 0)
                for ch in channels:
                    self.hub.send_command("set_param", f"ch{ch}_enabled", 1)
                self.hub.send_command("set_param", "timebase", tb)
                self.hub.send_command("set_param", "sg_wave", 0)
                self.hub.send_command("set_param", "sg_freq", freq_hz)
                self.hub.send_command("set_param", "sg_amp", round(amps[0], 2))
                self.hub.send_command("set_param", "sg_output", 1)
                time.sleep(0.2)
                self._autorange_vdiv(channels)

                for idx, vpp_in in enumerate(amps):
                    if self._stop_evt.is_set():
                        break
                    self.hub.send_command("set_param", "sg_amp", round(vpp_in, 2))
                    time.sleep(settle_s)
                    prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
                    sc = self._wait_fresh_scope(prev_fid, timeout_s=1.8)
                    if sc:
                        sig, sr, clipped = self._extract_unfiltered_signal(sc, topo)
                        if clipped and not self.hub.demo_mode:
                            self._autorange_vdiv(channels, max_steps=3)
                            prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
                            sc = self._wait_fresh_scope(prev_fid, timeout_s=1.2)
                            if sc:
                                sig, sr, clipped = self._extract_unfiltered_signal(sc, topo)
                        if sig is not None and len(sig) >= 16:
                            v_sup, i_sup = self._resolve_supply()
                            pm = compute_power_metrics(sig, sr, load_ohm=load_ohm, clipped_adc=clipped, v_supply=v_sup, i_supply=i_sup)
                            pm["gen_vpp"] = round(vpp_in, 2)
                            rows.append(pm)
                            thd = pm.get("thd_pct")
                            if thd is not None and not clipped:
                                if thd <= 1.0 and (max_1pct is None or pm["p_rms_w"] > max_1pct["p_rms_w"]):
                                    max_1pct = pm
                                if thd <= 10.0 and (max_10pct is None or pm["p_rms_w"] > max_10pct["p_rms_w"]):
                                    max_10pct = pm
                            with self._lock:
                                self.results["power_sweep"] = rows
                                self.results["peak_power_1pct"] = max_1pct
                                self.results["peak_power_10pct"] = max_10pct
                                self.task["step"] = idx + 1
                                self.task["progress"] = round((idx + 1) / n_steps, 3)
                                self.task["message"] = f"GEN {vpp_in:.2f}Vpp -> {pm.get('p_rms_w', 0)}W (THD {thd}%)"
                            # Safety auto-stop if hard clipping > 15% or ADC railed
                            if clipped or (thd is not None and thd > 15.0):
                                break
            except (RuntimeError, ValueError, OSError) as exc:
                with self._lock:
                    self.task["error"] = str(exc)
            finally:
                self.hub.send_command("set_param", "sg_output", 0)
                with self._lock:
                    self.task["running"] = False
                    if not self.task["error"]:
                        self.task["message"] = f"Power sweep done ({len(rows)} steps)"

        return self._start_worker("power_sweep", n_steps, _run)

    def run_dc_offset(self) -> dict[str, Any]:
        """Measure output DC offset with GEN OFF (averages 3 captures, plus DMM if active)."""
        self.hub.send_command("set_param", "sg_output", 0)
        self.hub.send_command("set_param", "ch1_coupling", 0)  # DC coupling
        if self.config["topology"] == "btl":
            self.hub.send_command("set_param", "ch2_coupling", 0)
        time.sleep(0.25)

        means: list[float] = []
        topo = str(self.config["topology"])
        for _ in range(3):
            prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
            sc = self._wait_fresh_scope(prev_fid, timeout_s=1.0)
            if sc:
                sig, _, _ = extract_amp_signal(sc, topo)
                if sig is not None and len(sig) > 0:
                    means.append(float(np.mean(sig)))
        dc_mv = round(float(np.mean(means)) * 1000.0, 2) if means else 0.0
        res = {
            "dc_offset_mv": dc_mv,
            "status": classify_dc_offset(dc_mv),
            "topology": topo,
            "ts": time.time(),
        }
        with self._lock:
            self.results["dc_offset"] = res
        return res

    def run_slew_rate(self, freq_hz: float = 1000.0, gen_vpp: float = 1.0) -> dict[str, Any]:
        """Drive a square wave and measure 10-90% rise time, slew rate (V/us), and overshoot."""
        topo = str(self.config["topology"])
        channels = self._channels_for_topo(topo)
        tb = choose_timebase_for_freq(freq_hz, target_cycles=2.5)
        self.hub.send_command("set_mode", 0)
        self.hub.send_command("set_param", "running", 1)
        for ch in channels:
            self.hub.send_command("set_param", f"ch{ch}_enabled", 1)
        self.hub.send_command("set_param", "timebase", tb)
        self.hub.send_command("set_param", "sg_wave", 1)  # Square
        self.hub.send_command("set_param", "sg_freq", float(freq_hz))
        self.hub.send_command("set_param", "sg_amp", max(0.1, min(3.3, float(gen_vpp))))
        self.hub.send_command("set_param", "sg_duty", 50)
        self.hub.send_command("set_param", "sg_output", 1)
        time.sleep(0.25)
        self._autorange_vdiv(channels)
        prev_fid = int((self.hub.latest_scope or {}).get("frame_id") or 0)
        sc = self._wait_fresh_scope(prev_fid, timeout_s=1.5)
        self.hub.send_command("set_param", "sg_output", 0)

        if not sc:
            return {"valid": False, "error": "no_capture"}
        sig, sr, _ = self._extract_unfiltered_signal(sc, topo)
        if sig is None:
            return {"valid": False, "error": "no_signal"}
        res = compute_slew_and_overshoot(sig, sr)
        res["freq_hz"] = freq_hz
        res["meas"] = compute_measurements(sig, sr)
        with self._lock:
            self.results["slew_rate"] = res
        return res

    def generate_html_report(self) -> tuple[str, Path]:
        """Render a self-contained printable HTML/SVG amplifier test report and save to disk."""
        snap = self.live_snapshot()
        cfg = snap["config"]
        res = snap["results"]
        live = snap["live"]
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        fname = f"amp_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        out_path = self.reports_dir / fname

        # Build inline SVG Bode plot if sweep exists
        bode_svg = "<p style='color:#64748b'>Nincs felvett Bode-görbe / No Bode sweep recorded.</p>"
        bode = res.get("bode")
        if bode and bode.get("points"):
            pts = [p for p in bode["points"] if p.get("db_rel") is not None]
            if len(pts) >= 2:
                w, h = 720, 240
                pl, pr, pt, pb = 50, 20, 16, 30
                pw, ph = w - pl - pr, h - pt - pb
                fmin, fmax = math.log10(15.0), math.log10(25000.0)
                db_min, db_max = -24.0, 6.0

                def sx(f: float) -> float:
                    return pl + ((math.log10(max(10.0, f)) - fmin) / (fmax - fmin)) * pw

                def sy(db: float) -> float:
                    c = max(db_min, min(db_max, db))
                    return pt + ((db_max - c) / (db_max - db_min)) * ph

                poly = " ".join(f"{sx(p['freq_hz']):.1f},{sy(p['db_rel']):.1f}" for p in pts)
                y_m3 = sy(-3.0)
                y_0 = sy(0.0)
                grid_x = "".join(
                    f"<line x1='{sx(f):.1f}' y1='{pt}' x2='{sx(f):.1f}' y2='{pt+ph}' stroke='#e2e8f0'/>"
                    f"<text x='{sx(f):.1f}' y='{h-8}' font-size='10' text-anchor='middle' fill='#475569'>{lbl}</text>"
                    for f, lbl in [(20, "20Hz"), (50, "50"), (100, "100"), (200, "200"), (500, "500"), (1000, "1kHz"), (2000, "2k"), (5000, "5k"), (10000, "10k"), (20000, "20kHz")]
                )
                grid_y = "".join(
                    f"<line x1='{pl}' y1='{sy(db):.1f}' x2='{pl+pw}' y2='{sy(db):.1f}' stroke='#e2e8f0'/>"
                    f"<text x='{pl-6}' y='{sy(db)+3:.1f}' font-size='10' text-anchor='end' fill='#475569'>{db:+d} dB</text>"
                    for db in (-24, -18, -12, -6, -3, 0, 6)
                )
                bode_svg = (
                    f"<svg viewBox='0 0 {w} {h}' width='100%' style='max-width:{w}px;background:#fff;border:1px solid #cbd5e1;border-radius:6px'>"
                    f"{grid_x}{grid_y}"
                    f"<line x1='{pl}' y1='{y_0:.1f}' x2='{pl+pw}' y2='{y_0:.1f}' stroke='#94a3b8' stroke-dasharray='4,3'/>"
                    f"<line x1='{pl}' y1='{y_m3:.1f}' x2='{pl+pw}' y2='{y_m3:.1f}' stroke='#ef4444' stroke-dasharray='5,3'/>"
                    f"<polyline fill='none' stroke='#2563eb' stroke-width='2.2' points='{poly}'/>"
                    f"</svg>"
                )

        p1 = res.get("peak_power_1pct") or (live if live.get("valid") else {})
        p10 = res.get("peak_power_10pct") or {}
        dc = res.get("dc_offset") or {}
        sr = res.get("slew_rate") or {}

        topo_labels = {
            "se": "Normal / Single-Ended (CH1)",
            "se_ch2": "Normal / Single-Ended (CH2)",
            "btl": "Bridged / BTL (CH1 − CH2)",
        }
        topo_lbl = topo_labels.get(str(cfg["topology"]), str(cfg["topology"]).upper())

        doc = f"""<!doctype html>
<html lang="hu"><head><meta charset="utf-8"/>
<title>Amplifier Benchmark Report — {html.escape(str(cfg['amp_name']))}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; color: #0f172a; max-width: 820px; margin: 24px auto; padding: 0 16px; }}
  h1 {{ margin-bottom: 4px; }} .sub {{ color: #475569; margin-top: 0; }}
  .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 16px 0; }}
  .card {{ border: 1px solid #cbd5e1; border-radius: 8px; padding: 12px; background: #f8fafc; }}
  .card h3 {{ margin: 0 0 6px 0; font-size: 12px; text-transform: uppercase; color: #475569; }}
  .big {{ font-size: 24px; font-weight: 700; color: #0f172a; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 13px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 6px 8px; text-align: left; }}
  th {{ background: #f1f5f9; }}
  .note {{ font-size: 12px; color: #475569; margin-top: 18px; }}
</style></head><body>
<h1>{html.escape(str(cfg['amp_name']))}</h1>
<p class="sub">OpenScope-2C53T PC-Link Amplifier Benchmark · {stamp} · Load: {cfg['load_ohm']} Ω · Mode: {html.escape(topo_lbl)}</p>
<div class="grid">
  <div class="card"><h3>Max Clean RMS (&lt;1% THD)</h3><div class="big">{p1.get('p_rms_w', '--')} W</div><div>{p1.get('vrms', '--')} Vrms · THD {p1.get('thd_pct', '--')}%</div></div>
  <div class="card"><h3>Max RMS (&lt;10% THD)</h3><div class="big">{p10.get('p_rms_w', '--')} W</div><div>{p10.get('vrms', '--')} Vrms · THD {p10.get('thd_pct', '--')}%</div></div>
  <div class="card"><h3>Efficiency (η)</h3><div class="big">{p1.get('efficiency_pct', live.get('efficiency_pct', '--'))} %</div><div>Pin: {p1.get('p_in_w', live.get('p_in_w', '--'))} W · Loss: {p1.get('p_loss_w', live.get('p_loss_w', '--'))} W</div></div>
  <div class="card"><h3>Bandwidth (-3 dB)</h3><div class="big">{bode.get('f_low_3db', '--') if bode else '--'} Hz – {bode.get('f_high_3db', '--') if bode else '--'} Hz</div><div>Flatness: ±{bode.get('flatness_db', '--') if bode else '--'} dB</div></div>
  <div class="card"><h3>Output DC Offset</h3><div class="big">{dc.get('dc_offset_mv', '--')} mV</div><div>Status: {dc.get('status', '--')}</div></div>
  <div class="card"><h3>Square Slew Rate</h3><div class="big">{sr.get('slew_rate_v_us', '--')} V/µs</div><div>Rise 10-90%: {sr.get('rise_time_us', '--')} µs · Overshoot: {sr.get('overshoot_pct', '--')}%</div></div>
</div>
<h2>Frequency Response (Bode Plot)</h2>
{bode_svg}
<p class="note">Hardware note: Measured with FNIRSI 2C53T (8-bit ADC, practical THD floor ~0.5%). Suitable for RMS power, 1%/10% clipping detection, crossover/Bode verification, DC offset, slew rate, and efficiency.</p>
</body></html>"""
        out_path.write_text(doc, encoding="utf-8")
        json_path = out_path.with_suffix(".json")
        json_path.write_text(json.dumps(snap, indent=2), encoding="utf-8")
        return doc, out_path
