"""CAN 2.0A / 2.0B software decoder with bit-destuffing and CRC-15 check."""
from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from . import DecodedItem


def _can_crc15(bits: list[int]) -> int:
    crc = 0
    for b in bits:
        nxt = b ^ ((crc >> 14) & 1)
        crc = (crc << 1) & 0x7FFF
        if nxt:
            crc ^= 0x4599
    return crc


def _bits_to_int(bits: list[int]) -> int:
    v = 0
    for b in bits:
        v = (v << 1) | b
    return v


def decode_can(
    volts: np.ndarray,
    sample_rate_hz: float,
    bitrate: int = 500000,
    threshold: float | None = None,
    dominant_high: bool = True,
) -> list[DecodedItem]:
    """Decode CAN 2.0A (11-bit) and 2.0B (29-bit) frames from CAN-H or (CAN-H - CAN-L).

    In CAN, dominant = logic 0 (high voltage on CAN-H / diff > 0.9V),
    recessive = logic 1 (idle ~2.5V on CAN-H / diff ~0V).
    """
    from . import DecodedItem, auto_threshold

    n = len(volts)
    if n < 20 or sample_rate_hz <= 0 or bitrate <= 0:
        return []
    bit_samples = sample_rate_hz / float(bitrate)
    if bit_samples < 1.5:
        return []

    thr = auto_threshold(volts, threshold)
    # CAN logic: 0 = dominant, 1 = recessive
    dom = (volts >= thr) if dominant_high else (volts <= thr)
    bus_bit = (~dom).astype(np.uint8)  # 1=recessive, 0=dominant

    items: list[DecodedItem] = []
    i = 1
    while i < n:
        # Look for recessive (1) -> dominant (0) SOF edge
        if bus_bit[i - 1] == 1 and bus_bit[i] == 0:
            sof_pos = float(i)
            # Sample bitstream with soft edge resynchronization
            raw_bits: list[int] = []
            destuffed: list[int] = []
            pos = sof_pos
            same_count = 0
            last_bit = -1
            in_stuff_zone = True
            crc_end_destuffed_len: int | None = None
            frame_end_pos = sof_pos

            max_raw = 160
            for _ in range(max_raw):
                sample_idx = round(pos + 0.65 * bit_samples)
                if sample_idx >= n:
                    break
                b = int(bus_bit[sample_idx])
                raw_bits.append(b)
                frame_end_pos = pos + bit_samples

                # Hard resync on recessive->dominant or dominant->recessive edge near start of bit
                prev_idx = max(0, round(pos - 0.25 * bit_samples))
                search_end = min(n, round(pos + 0.35 * bit_samples))
                if len(raw_bits) > 1 and b != raw_bits[-2] and search_end > prev_idx + 1:
                    for k in range(prev_idx + 1, search_end):
                        if bus_bit[k] == b and bus_bit[k - 1] != b:
                            pos = float(k)
                            break

                pos += bit_samples

                if in_stuff_zone:
                    if same_count == 5:
                        # Stuff bit must be opposite of last_bit; skip it
                        same_count = 1
                        last_bit = b
                        continue
                    destuffed.append(b)
                    if b == last_bit:
                        same_count += 1
                    else:
                        same_count = 1
                        last_bit = b

                    # Determine where CRC ends once DLC is known
                    if crc_end_destuffed_len is None and len(destuffed) >= 19:
                        ide = destuffed[13]
                        if ide == 0:
                            dlc = min(8, _bits_to_int(destuffed[15:19]))
                            rtr = destuffed[12]
                            data_bits = 0 if rtr else dlc * 8
                            crc_end_destuffed_len = 19 + data_bits + 15
                        elif len(destuffed) >= 39:
                            dlc = min(8, _bits_to_int(destuffed[35:39]))
                            rtr = destuffed[32]
                            data_bits = 0 if rtr else dlc * 8
                            crc_end_destuffed_len = 39 + data_bits + 15
                    if crc_end_destuffed_len is not None and len(destuffed) >= crc_end_destuffed_len:
                        in_stuff_zone = False
                else:
                    destuffed.append(b)
                    if crc_end_destuffed_len is not None and len(destuffed) >= crc_end_destuffed_len + 10:
                        break

            if crc_end_destuffed_len is not None and len(destuffed) >= crc_end_destuffed_len + 3:
                ide = destuffed[13]
                if ide == 0:
                    arb_id = _bits_to_int(destuffed[1:12])
                    rtr = destuffed[12]
                    dlc = min(8, _bits_to_int(destuffed[15:19]))
                    data_start = 19
                    id_str = f"0x{arb_id:03X}"
                else:
                    id_hi = _bits_to_int(destuffed[1:12])
                    id_lo = _bits_to_int(destuffed[14:32])
                    arb_id = (id_hi << 18) | id_lo
                    rtr = destuffed[32]
                    dlc = min(8, _bits_to_int(destuffed[35:39]))
                    data_start = 39
                    id_str = f"0x{arb_id:08X}"

                data_bytes: list[int] = []
                if not rtr:
                    for bi in range(dlc):
                        s = data_start + bi * 8
                        data_bytes.append(_bits_to_int(destuffed[s : s + 8]))

                crc_start = crc_end_destuffed_len - 15
                crc_calc = _can_crc15(destuffed[:crc_start])
                crc_rx = _bits_to_int(destuffed[crc_start:crc_end_destuffed_len])
                crc_ok = crc_calc == crc_rx
                ack_slot = destuffed[crc_end_destuffed_len + 1] if len(destuffed) > crc_end_destuffed_len + 1 else 1
                ack_ok = ack_slot == 0

                hex_data = " ".join(f"{x:02X}" for x in data_bytes)
                label = f"CAN {id_str} [{dlc}]" + (f" {hex_data}" if hex_data else " RTR")
                detail = (
                    f"ID={id_str} ({'EXT' if ide else 'STD'}) DLC={dlc} "
                    f"Data=[{hex_data}] CRC={'OK' if crc_ok else f'ERR({crc_rx:04X}!={crc_calc:04X})'} "
                    f"ACK={'OK' if ack_ok else 'NACK'}"
                )
                items.append(
                    DecodedItem(
                        start_idx=int(sof_pos),
                        end_idx=min(n - 1, round(frame_end_pos)),
                        start_s=sof_pos / sample_rate_hz,
                        end_s=min(n - 1, round(frame_end_pos)) / sample_rate_hz,
                        kind="CAN_FRAME",
                        label=label,
                        detail=detail,
                        ok=crc_ok,
                    )
                )
                i = max(i + 1, round(frame_end_pos))
                continue
        i += 1

    return items
