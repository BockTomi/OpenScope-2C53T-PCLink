"""Software protocol decoders for captured oscilloscope waveforms."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from .can_bus import decode_can
from .i2c import decode_i2c
from .lin import decode_lin
from .spi import decode_spi
from .uart import decode_uart


@dataclass
class DecodedItem:
    start_idx: int
    end_idx: int
    start_s: float
    end_s: float
    kind: str       # e.g. "BYTE", "CAN_FRAME", "LIN_FRAME", "I2C_ADDR", "SPI_BYTE"
    label: str      # Short annotation for canvas overlay
    detail: str     # Detailed description for table
    ok: bool = True

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def auto_threshold(volts: np.ndarray, threshold: float | None) -> float:
    if threshold is not None:
        return float(threshold)
    if len(volts) == 0:
        return 0.0
    return 0.5 * (float(np.min(volts)) + float(np.max(volts)))


def decode_protocol(
    protocol: str,
    ch1_v: np.ndarray | None,
    ch2_v: np.ndarray | None,
    sample_rate_hz: float,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Unified dispatcher for CAN, LIN, UART, I2C, and SPI decoders."""
    p = params or {}
    proto = protocol.lower().strip()
    if sample_rate_hz <= 0:
        return {"protocol": proto, "items": [], "error": "sample_rate_unknown"}

    ch_src = int(p.get("channel", 1))
    primary = ch1_v if ch_src == 1 else ch2_v

    if proto == "uart":
        if primary is None or len(primary) == 0:
            return {"protocol": proto, "items": [], "error": "no_signal"}
        items = decode_uart(
            primary,
            sample_rate_hz=sample_rate_hz,
            baud=int(p.get("baud", 115200)),
            threshold=p.get("threshold"),
            invert=bool(p.get("invert", False)),
            parity=str(p.get("parity", "N")),
        )
    elif proto == "can":
        mode = str(p.get("can_source", "ch1"))
        if mode == "diff" and ch1_v is not None and ch2_v is not None:
            n = min(len(ch1_v), len(ch2_v))
            sig = ch1_v[:n] - ch2_v[:n]
            dom_high = True
        elif primary is not None and len(primary) > 0:
            sig = primary
            dom_high = bool(p.get("dominant_high", True))
        else:
            return {"protocol": proto, "items": [], "error": "no_signal"}
        items = decode_can(
            sig,
            sample_rate_hz=sample_rate_hz,
            bitrate=int(p.get("bitrate", 500000)),
            threshold=p.get("threshold"),
            dominant_high=dom_high,
        )
    elif proto == "lin":
        if primary is None or len(primary) == 0:
            return {"protocol": proto, "items": [], "error": "no_signal"}
        items = decode_lin(
            primary,
            sample_rate_hz=sample_rate_hz,
            baud=int(p.get("baud", 19200)),
            threshold=p.get("threshold"),
        )
    elif proto == "i2c":
        if ch1_v is None or ch2_v is None or len(ch1_v) == 0 or len(ch2_v) == 0:
            return {"protocol": proto, "items": [], "error": "need_both_channels"}
        swap = bool(p.get("swap_channels", False))
        scl, sda = (ch2_v, ch1_v) if swap else (ch1_v, ch2_v)
        items = decode_i2c(
            scl,
            sda,
            sample_rate_hz=sample_rate_hz,
            scl_thresh=p.get("scl_threshold"),
            sda_thresh=p.get("sda_threshold"),
        )
    elif proto == "spi":
        if ch1_v is None or ch2_v is None or len(ch1_v) == 0 or len(ch2_v) == 0:
            return {"protocol": proto, "items": [], "error": "need_both_channels"}
        swap = bool(p.get("swap_channels", False))
        sck, data = (ch2_v, ch1_v) if swap else (ch1_v, ch2_v)
        items = decode_spi(
            sck,
            data,
            sample_rate_hz=sample_rate_hz,
            cpol=int(p.get("cpol", 0)),
            cpha=int(p.get("cpha", 0)),
            lsb_first=bool(p.get("lsb_first", False)),
            sck_thresh=p.get("sck_threshold"),
            data_thresh=p.get("data_threshold"),
        )
    else:
        return {"protocol": proto, "items": [], "error": f"unknown_protocol:{proto}"}

    return {
        "protocol": proto,
        "count": len(items),
        "items": [it.to_dict() for it in items],
        "error": None,
    }
