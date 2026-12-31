"""LIN 1.3 / 2.x bus software decoder (Break, Sync 0x55, PID parity, Data, Checksum)."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from . import DecodedItem


def _lin_pid_valid(pid: int) -> tuple[int, bool]:
    fid = pid & 0x3F
    b = [(fid >> k) & 1 for k in range(6)]
    p0 = b[0] ^ b[1] ^ b[2] ^ b[4]
    p1 = (~(b[1] ^ b[3] ^ b[4] ^ b[5])) & 1
    expected = fid | (p0 << 6) | (p1 << 7)
    return fid, expected == pid


def _lin_checksum(data: list[int], pid: int | None = None) -> int:
    s = pid if pid is not None else 0
    for d in data:
        s += d
        if s >= 256:
            s -= 255
    return (~s) & 0xFF


def _read_uart_byte(logic: np.ndarray, start_pos: float, bit_samples: float) -> tuple[int, bool, float] | None:
    n = len(logic)
    stop_idx = round(start_pos + 9.5 * bit_samples)
    if stop_idx >= n:
        return None
    val = 0
    for b in range(8):
        idx = round(start_pos + (1.5 + b) * bit_samples)
        if logic[idx]:
            val |= 1 << b
    stop_ok = bool(logic[stop_idx])
    return val, stop_ok, start_pos + 10.0 * bit_samples


def decode_lin(
    volts: np.ndarray,
    sample_rate_hz: float,
    baud: int = 19200,
    threshold: float | None = None,
) -> list[DecodedItem]:
    from . import DecodedItem, auto_threshold

    n = len(volts)
    if n < 30 or sample_rate_hz <= 0 or baud <= 0:
        return []
    bit_samples = sample_rate_hz / float(baud)
    if bit_samples < 1.5:
        return []

    thr = auto_threshold(volts, threshold)
    logic = volts >= thr

    items: list[DecodedItem] = []
    i = 1
    while i < n:
        # Detect Sync Break: falling edge staying low >= 10.5 bit times
        if logic[i - 1] and not logic[i]:
            brk_start = i
            j = i
            while j < n and not logic[j]:
                j += 1
            low_bits = (j - brk_start) / bit_samples
            if low_bits >= 10.5 and j < n:
                # Find Sync byte (0x55) start bit (next falling edge)
                k = j
                while k < n and logic[k]:
                    k += 1
                if k >= n:
                    break
                res_sync = _read_uart_byte(logic, float(k), bit_samples)
                if res_sync is None:
                    break
                sync_byte, _, next_pos = res_sync
                if sync_byte != 0x55:
                    i = j + 1
                    continue

                # Read subsequent bytes (PID + Data + Checksum) until idle gap > 4 bit times
                raw_bytes: list[int] = []
                cur = round(next_pos - 0.3 * bit_samples)
                last_end = next_pos
                while cur < n and len(raw_bytes) < 10:
                    # Search for next start bit within 4 bit times
                    limit = min(n, round(last_end + 4.0 * bit_samples))
                    while cur < limit and logic[cur]:
                        cur += 1
                    if cur >= limit or logic[cur]:
                        break
                    rb = _read_uart_byte(logic, float(cur), bit_samples)
                    if rb is None:
                        break
                    byte_val, _, byte_end = rb
                    raw_bytes.append(byte_val)
                    last_end = byte_end
                    cur = round(byte_end - 0.3 * bit_samples)

                if raw_bytes:
                    pid = raw_bytes[0]
                    fid, pid_ok = _lin_pid_valid(pid)
                    data = raw_bytes[1:-1] if len(raw_bytes) >= 3 else []
                    chk_rx = raw_bytes[-1] if len(raw_bytes) >= 2 else None
                    chk_ok = True
                    chk_mode = "NONE"
                    if chk_rx is not None and data:
                        c_enh = _lin_checksum(data, pid)
                        c_cls = _lin_checksum(data, None)
                        if chk_rx == c_enh:
                            chk_mode = "ENH_OK"
                        elif chk_rx == c_cls:
                            chk_mode = "CLS_OK"
                        else:
                            chk_ok = False
                            chk_mode = f"ERR(0x{chk_rx:02X})"

                    hex_data = " ".join(f"{b:02X}" for b in data)
                    label = f"LIN ID=0x{fid:02X} [{len(data)}] {hex_data}".strip()
                    detail = (
                        f"LIN {baud}bps PID=0x{pid:02X} (ID=0x{fid:02X}, {'OK' if pid_ok else 'PAR_ERR'}) "
                        f"Data=[{hex_data}] CHK={chk_mode}"
                    )
                    items.append(
                        DecodedItem(
                            start_idx=brk_start,
                            end_idx=min(n - 1, round(last_end)),
                            start_s=brk_start / sample_rate_hz,
                            end_s=min(n - 1, round(last_end)) / sample_rate_hz,
                            kind="LIN_FRAME",
                            label=label,
                            detail=detail,
                            ok=pid_ok and chk_ok,
                        )
                    )
                    i = max(j + 1, round(last_end))
                    continue
        i += 1
    return items
