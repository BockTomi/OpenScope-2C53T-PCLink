"""DSP engine for OpenScope-2C53T PC-Link: scaling, measurements, math, FFT."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

# OpenScope 2C53T FPGA stores (ADC - 28), clamped to 0..255 (see firmware/src/dsp/adc_rail.h).
# Therefore top ADC saturation (raw 255) appears as 227, and bottom saturation as <= 3.
ADC_RAIL_LO = 3
ADC_RAIL_HI = 227


def counts_to_volts(
    samples: bytes | np.ndarray,
    uv_per_div: int,
    counts_per_div: int,
    zero_count: float = 128.0,
    probe_mult: float = 1.0,
    head_skip: int = 1,
) -> np.ndarray:
    """Convert raw 8-bit unsigned ADC counts into scaled volts (float64)."""
    arr = np.frombuffer(samples, dtype=np.uint8) if isinstance(samples, (bytes, bytearray)) else np.asarray(samples, dtype=np.float64)
    if head_skip > 0 and len(arr) > head_skip:
        arr = arr[head_skip:]
    f = arr.astype(np.float64)
    if uv_per_div <= 0 or counts_per_div <= 0:
        return f - zero_count
    v_per_count = (uv_per_div / 1e6 / counts_per_div) * probe_mult
    return (f - zero_count) * v_per_count


def compute_measurements(volts: np.ndarray, sample_rate_hz: float, raw_counts: np.ndarray | None = None) -> dict[str, Any]:
    """Compute benchtop oscilloscope statistics for a voltage waveform."""
    if len(volts) == 0:
        return {
            "vpp": None, "vrms": None, "vavg": None, "vmin": None, "vmax": None,
            "freq_hz": None, "period_s": None, "duty_pct": None, "clipped": False,
        }

    vmin = float(np.min(volts))
    vmax = float(np.max(volts))
    vpp = vmax - vmin
    vavg = float(np.mean(volts))
    vrms = float(np.sqrt(np.mean(volts * volts)))
    clipped = False
    if raw_counts is not None and len(raw_counts) > 0:
        clipped = bool(np.min(raw_counts) <= ADC_RAIL_LO or np.max(raw_counts) >= ADC_RAIL_HI)

    freq_hz: float | None = None
    period_s: float | None = None
    duty_pct: float | None = None

    if sample_rate_hz > 0 and len(volts) >= 8 and vpp > 1e-6:
        mid = 0.5 * (vmin + vmax)
        hyst = 0.15 * vpp
        rising: list[float] = []
        falling: list[float] = []
        state = 0  # -1 low, +1 high, 0 unknown
        for i in range(1, len(volts)):
            a = float(volts[i - 1])
            b = float(volts[i])
            if state <= 0 and b >= mid + hyst:
                # Back-interpolate crossing of mid
                if b != a:
                    t_cross = (i - 1) + (mid - a) / (b - a)
                    t_cross = max(i - 1.0, min(float(i), t_cross))
                else:
                    t_cross = float(i)
                rising.append(t_cross)
                state = 1
            elif state >= 0 and b <= mid - hyst:
                if b != a:
                    t_cross = (i - 1) + (mid - a) / (b - a)
                    t_cross = max(i - 1.0, min(float(i), t_cross))
                else:
                    t_cross = float(i)
                falling.append(t_cross)
                state = -1

        if len(rising) >= 2:
            period_samples = (rising[-1] - rising[0]) / (len(rising) - 1)
            if period_samples > 0:
                period_s = period_samples / sample_rate_hz
                freq_hz = sample_rate_hz / period_samples
                # Estimate duty cycle from matched rising -> next falling pairs
                high_widths: list[float] = []
                f_idx = 0
                for r_pos in rising[:-1]:
                    while f_idx < len(falling) and falling[f_idx] <= r_pos:
                        f_idx += 1
                    if f_idx < len(falling):
                        w = falling[f_idx] - r_pos
                        if 0 < w < period_samples:
                            high_widths.append(w)
                if high_widths:
                    duty_pct = 100.0 * (sum(high_widths) / len(high_widths)) / period_samples

    return {
        "vpp": round(vpp, 5),
        "vrms": round(vrms, 5),
        "vavg": round(vavg, 5),
        "vmin": round(vmin, 5),
        "vmax": round(vmax, 5),
        "freq_hz": round(freq_hz, 3) if freq_hz is not None else None,
        "period_s": period_s,
        "duty_pct": round(duty_pct, 2) if duty_pct is not None else None,
        "clipped": clipped,
    }


def compute_math(ch1_v: np.ndarray, ch2_v: np.ndarray, op: str) -> np.ndarray:
    """Compute a math trace from CH1 and CH2 voltage arrays."""
    n = min(len(ch1_v), len(ch2_v))
    if n == 0:
        return np.array([], dtype=np.float64)
    a = ch1_v[:n]
    b = ch2_v[:n]
    if op == "sub":
        return a - b
    if op == "sub_rev":
        return b - a
    if op == "add":
        return a + b
    if op == "mul":
        return a * b
    raise ValueError(f"unsupported math operation: {op!r}")


def compute_fft(
    volts: np.ndarray,
    sample_rate_hz: float,
    window: str = "hann",
    remove_dc: bool = True,
) -> dict[str, Any]:
    """Compute single-sided FFT spectrum in dBV (rms) plus peak and coarse THD estimate."""
    n = len(volts)
    if n < 16 or sample_rate_hz <= 0:
        return {
            "freqs_hz": [],
            "mag_dbv": [],
            "peak_freq_hz": None,
            "peak_dbv": None,
            "thd_pct": None,
            "window": window,
        }

    x = volts.astype(np.float64)
    if remove_dc:
        x = x - np.mean(x)

    if window == "hann":
        w = np.hanning(n)
    elif window == "hamming":
        w = np.hamming(n)
    elif window == "blackman":
        w = np.blackman(n)
    else:
        w = np.ones(n, dtype=np.float64)

    coherent_gain = float(np.sum(w)) / n
    spec = np.fft.rfft(x * w)
    freqs = np.fft.rfftfreq(n, d=1.0 / sample_rate_hz)

    # Convert to single-sided RMS amplitude
    mag = np.abs(spec) / (n * coherent_gain)
    if len(mag) > 2:
        mag[1:-1] *= math.sqrt(2.0)

    mag_safe = np.maximum(mag, 1e-9)
    dbv = 20.0 * np.log10(mag_safe)

    # Peak excluding DC bin 0
    if len(mag) > 2:
        peak_bin = int(np.argmax(mag[1:]) + 1)
        # Parabolic interpolation around peak for finer frequency accuracy
        if 1 < peak_bin < len(dbv) - 1:
            y0, y1, y2 = dbv[peak_bin - 1], dbv[peak_bin], dbv[peak_bin + 1]
            denom = y0 - 2.0 * y1 + y2
            delta = 0.5 * (y0 - y2) / denom if abs(denom) > 1e-12 else 0.0
            delta = max(-0.5, min(0.5, float(delta)))
            peak_dbv = float(y1 - 0.25 * (y0 - y2) * delta)
        else:
            delta = 0.0
            peak_dbv = float(dbv[peak_bin])
        bin_hz = sample_rate_hz / n
        peak_freq = (peak_bin + delta) * bin_hz

        # Coarse THD (harmonics 2..5) — valid when fundamental bin >= 3
        thd_pct: float | None = None
        if peak_bin >= 3 and mag[peak_bin] > 1e-4:
            fund_pow = float(np.sum(mag[max(1, peak_bin - 1) : min(len(mag), peak_bin + 2)] ** 2))
            harm_pow = 0.0
            harm_found = 0
            for h in range(2, 6):
                hb = round((peak_bin + delta) * h)
                if hb + 1 < len(mag):
                    harm_pow += float(np.sum(mag[hb - 1 : hb + 2] ** 2))
                    harm_found += 1
            if harm_found > 0 and fund_pow > 0:
                thd_pct = round(100.0 * math.sqrt(harm_pow / fund_pow), 3)
    else:
        peak_freq = None
        peak_dbv = None
        thd_pct = None

    return {
        "freqs_hz": [round(float(f), 2) for f in freqs],
        "mag_dbv": [round(float(d), 2) for d in dbv],
        "peak_freq_hz": round(float(peak_freq), 2) if peak_freq is not None else None,
        "peak_dbv": round(float(peak_dbv), 2) if peak_dbv is not None else None,
        "thd_pct": thd_pct,
        "window": window,
    }


_BINOMIAL_KERNELS: dict[str, np.ndarray] = {
    "light": np.array([1.0, 2.0, 1.0], dtype=np.float64) / 4.0,
    "medium": np.array([1.0, 4.0, 6.0, 4.0, 1.0], dtype=np.float64) / 16.0,
    "strong": np.array([1.0, 8.0, 28.0, 56.0, 70.0, 56.0, 28.0, 8.0, 1.0], dtype=np.float64) / 256.0,
}


def apply_noise_filter(volts: np.ndarray, mode: str = "off") -> np.ndarray:
    """Apply a zero-phase symmetric low-pass binomial filter to reduce 8-bit ADC noise."""
    kernel = _BINOMIAL_KERNELS.get(mode)
    if kernel is None or len(volts) < len(kernel):
        return volts
    pad = len(kernel) // 2
    padded = np.pad(volts.astype(np.float64), pad_width=pad, mode="edge")
    return np.convolve(padded, kernel, mode="valid")


class MeasurementSmoother:
    """Adaptive EMA smoother for oscilloscope readouts with instant step-jump reset."""

    _SMOOTH_KEYS = ("vpp", "vrms", "vavg", "vmin", "vmax", "freq_hz", "duty_pct")

    def __init__(self, alpha: float = 0.25) -> None:
        self.alpha = float(alpha)
        self._state: dict[str, dict[str, float]] = {}

    def reset(self) -> None:
        self._state.clear()

    def update(self, channel_key: str, meas: dict[str, Any] | None, enabled: bool = True) -> dict[str, Any] | None:
        if meas is None:
            self._state.pop(channel_key, None)
            return None
        if not enabled:
            self._state.pop(channel_key, None)
            return meas

        prev = self._state.get(channel_key)
        if prev is None:
            self._state[channel_key] = {
                k: float(meas[k]) for k in self._SMOOTH_KEYS if meas.get(k) is not None
            }
            return meas

        # Snap immediately if primary amplitude jumps significantly (new probe point or V/div change)
        new_vpp = meas.get("vpp")
        old_vpp = prev.get("vpp")
        if new_vpp is not None and old_vpp is not None:
            thresh = max(0.28 * max(abs(old_vpp), abs(new_vpp)), 0.08)
            if abs(float(new_vpp) - old_vpp) > thresh:
                self._state[channel_key] = {
                    k: float(meas[k]) for k in self._SMOOTH_KEYS if meas.get(k) is not None
                }
                return meas

        out = dict(meas)
        a = self.alpha
        for k in self._SMOOTH_KEYS:
            val = meas.get(k)
            if val is None:
                prev.pop(k, None)
                continue
            fval = float(val)
            if k in prev:
                # Snap frequency immediately if signal frequency changed > 10%
                if k == "freq_hz" and abs(fval - prev[k]) > max(0.10 * prev[k], 5.0):
                    sm = fval
                else:
                    sm = a * fval + (1.0 - a) * prev[k]
            else:
                sm = fval
            prev[k] = sm
            digits = 2 if k == "duty_pct" else (3 if k == "freq_hz" else 5)
            out[k] = round(sm, digits)
        return out
