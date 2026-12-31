"""2-channel SPI (SCK + DATA) software protocol decoder (Modes 0..3)."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from . import DecodedItem


def decode_spi(
    sck_v: np.ndarray,
    data_v: np.ndarray,
    sample_rate_hz: float,
    cpol: int = 0,
    cpha: int = 0,
    lsb_first: bool = False,
    sck_thresh: float | None = None,
    data_thresh: float | None = None,
) -> list[DecodedItem]:
    from . import DecodedItem, auto_threshold

    n = min(len(sck_v), len(data_v))
    if n < 8 or sample_rate_hz <= 0:
        return []

    sck = sck_v[:n] >= auto_threshold(sck_v[:n], sck_thresh)
    data = data_v[:n] >= auto_threshold(data_v[:n], data_thresh)

    # Sample edge: (cpol ^ cpha) == 0 -> rising edge, == 1 -> falling edge
    sample_rising = (cpol ^ cpha) == 0
    edges: list[int] = []
    for i in range(1, n):
        if sample_rising and (not sck[i - 1] and sck[i]) or (not sample_rising) and (sck[i - 1] and not sck[i]):
            edges.append(i)

    if len(edges) < 8:
        return []

    # Estimate nominal bit period from median edge gap; idle gap > 3.5x resets byte framing
    diffs = np.diff(edges)
    med_period = float(np.median(diffs)) if len(diffs) > 0 else 1.0
    gap_reset = max(4.0, med_period * 3.5)

    items: list[DecodedItem] = []
    cur_bits: list[tuple[int, int]] = []
    prev_edge = edges[0]

    for e in edges:
        if cur_bits and (e - prev_edge) > gap_reset:
            cur_bits = []
        cur_bits.append((e, 1 if data[e] else 0))
        prev_edge = e
        if len(cur_bits) == 8:
            val = 0
            if lsb_first:
                for idx, (_, bit) in enumerate(cur_bits):
                    val |= bit << idx
            else:
                for _, bit in cur_bits:
                    val = (val << 1) | bit
            s_idx = cur_bits[0][0]
            e_idx = cur_bits[-1][0]
            items.append(
                DecodedItem(
                    start_idx=s_idx,
                    end_idx=e_idx,
                    start_s=s_idx / sample_rate_hz,
                    end_s=e_idx / sample_rate_hz,
                    kind="SPI_BYTE",
                    label=f"0x{val:02X}",
                    detail=f"SPI Mode {cpol * 2 + cpha} ({'LSB' if lsb_first else 'MSB'}): 0x{val:02X} ({val})",
                    ok=True,
                )
            )
            cur_bits = []
    return items
