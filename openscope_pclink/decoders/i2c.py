"""2-channel I2C (SCL + SDA) software protocol decoder."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from . import DecodedItem


def decode_i2c(
    scl_v: np.ndarray,
    sda_v: np.ndarray,
    sample_rate_hz: float,
    scl_thresh: float | None = None,
    sda_thresh: float | None = None,
) -> list[DecodedItem]:
    from . import DecodedItem, auto_threshold

    n = min(len(scl_v), len(sda_v))
    if n < 4 or sample_rate_hz <= 0:
        return []

    scl = scl_v[:n] >= auto_threshold(scl_v[:n], scl_thresh)
    sda = sda_v[:n] >= auto_threshold(sda_v[:n], sda_thresh)

    items: list[DecodedItem] = []
    in_tx = False
    expect_addr = False
    bits: list[int] = []
    byte_start = 0

    for i in range(1, n):
        scl_hi = bool(scl[i - 1] and scl[i])
        sda_fall = bool(sda[i - 1] and not sda[i])
        sda_rise = bool(not sda[i - 1] and sda[i])
        scl_rise = bool(not scl[i - 1] and scl[i])

        if scl_hi and sda_fall:
            kind = "I2C_RSTART" if in_tx else "I2C_START"
            items.append(
                DecodedItem(
                    start_idx=i,
                    end_idx=i,
                    start_s=i / sample_rate_hz,
                    end_s=i / sample_rate_hz,
                    kind=kind,
                    label="Sr" if in_tx else "S",
                    detail="Repeated START" if in_tx else "START",
                    ok=True,
                )
            )
            in_tx = True
            expect_addr = True
            bits = []
            byte_start = i
            continue

        if scl_hi and sda_rise and in_tx:
            items.append(
                DecodedItem(
                    start_idx=i,
                    end_idx=i,
                    start_s=i / sample_rate_hz,
                    end_s=i / sample_rate_hz,
                    kind="I2C_STOP",
                    label="P",
                    detail="STOP",
                    ok=True,
                )
            )
            in_tx = False
            expect_addr = False
            bits = []
            continue

        if in_tx and scl_rise:
            if not bits:
                byte_start = i
            bits.append(1 if sda[i] else 0)
            if len(bits) == 9:
                val = 0
                for b in bits[:8]:
                    val = (val << 1) | b
                ack = bits[8] == 0
                if expect_addr:
                    addr7 = val >> 1
                    rw = "R" if (val & 1) else "W"
                    items.append(
                        DecodedItem(
                            start_idx=byte_start,
                            end_idx=i,
                            start_s=byte_start / sample_rate_hz,
                            end_s=i / sample_rate_hz,
                            kind="I2C_ADDR",
                            label=f"0x{addr7:02X} {rw} {'A' if ack else 'N'}",
                            detail=f"Addr=0x{addr7:02X} ({'Read' if rw == 'R' else 'Write'}) {'ACK' if ack else 'NACK'}",
                            ok=ack,
                        )
                    )
                    expect_addr = False
                else:
                    items.append(
                        DecodedItem(
                            start_idx=byte_start,
                            end_idx=i,
                            start_s=byte_start / sample_rate_hz,
                            end_s=i / sample_rate_hz,
                            kind="I2C_DATA",
                            label=f"0x{val:02X} {'A' if ack else 'N'}",
                            detail=f"Data=0x{val:02X} ({val}) {'ACK' if ack else 'NACK'}",
                            ok=ack,
                        )
                    )
                bits = []
    return items
