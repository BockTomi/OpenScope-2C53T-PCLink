"""Asynchronous UART (8N1 / 8E1 / 8O1) software decoder."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from . import DecodedItem


def decode_uart(
    volts: np.ndarray,
    sample_rate_hz: float,
    baud: int = 115200,
    threshold: float | None = None,
    invert: bool = False,
    parity: str = "N",
) -> list[DecodedItem]:
    from . import DecodedItem, auto_threshold

    n = len(volts)
    if n < 10 or sample_rate_hz <= 0 or baud <= 0:
        return []
    bit_samples = sample_rate_hz / float(baud)
    if bit_samples < 1.5:
        return []

    thr = auto_threshold(volts, threshold)
    logic = (volts < thr) if invert else (volts >= thr)
    has_parity = parity.upper() in ("E", "O")
    total_bits = 1 + 8 + (1 if has_parity else 0) + 1  # start + 8 data + [par] + stop

    items: list[DecodedItem] = []
    i = 1
    while i < n:
        # Look for idle-high -> start-low falling edge
        if logic[i - 1] and not logic[i]:
            start_pos = float(i)
            # Verify start bit center is low
            s_mid = round(start_pos + 0.5 * bit_samples)
            if s_mid >= n or logic[s_mid]:
                i += 1
                continue
            end_pos = round(start_pos + total_bits * bit_samples)
            if round(start_pos + (total_bits - 0.5) * bit_samples) >= n:
                break

            val = 0
            ones = 0
            for b in range(8):
                idx = round(start_pos + (1.5 + b) * bit_samples)
                bit = 1 if logic[idx] else 0
                val |= bit << b
                ones += bit

            ok = True
            err_notes: list[str] = []
            next_bit = 9.5
            if has_parity:
                p_idx = round(start_pos + next_bit * bit_samples)
                p_bit = 1 if logic[p_idx] else 0
                want_even = parity.upper() == "E"
                if ((ones + p_bit) % 2 == 0) != want_even:
                    ok = False
                    err_notes.append("PAR_ERR")
                next_bit += 1.0

            stop_idx = round(start_pos + next_bit * bit_samples)
            if not logic[stop_idx]:
                ok = False
                err_notes.append("FRAME_ERR")

            ch = chr(val) if 32 <= val <= 126 else "."
            label = f"0x{val:02X}" + (f" '{ch}'" if 32 <= val <= 126 else "")
            detail = f"UART {baud} 8{parity.upper()}1: 0x{val:02X} ({val}) '{ch}'"
            if err_notes:
                detail += " [" + ",".join(err_notes) + "]"

            items.append(
                DecodedItem(
                    start_idx=int(start_pos),
                    end_idx=min(n - 1, end_pos),
                    start_s=start_pos / sample_rate_hz,
                    end_s=min(n - 1, end_pos) / sample_rate_hz,
                    kind="UART_BYTE",
                    label=label,
                    detail=detail,
                    ok=ok,
                )
            )
            i = max(i + 1, round(start_pos + (total_bits - 0.3) * bit_samples))
        else:
            i += 1
    return items
