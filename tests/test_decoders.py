"""Synthetic waveform verification tests for UART, CAN, LIN, I2C, and SPI decoders."""
from __future__ import annotations

import numpy as np

from openscope_pclink.decoders import decode_protocol
from openscope_pclink.decoders.can_bus import _can_crc15
from openscope_pclink.decoders.lin import _lin_checksum


def _synth_uart_bits(data_bytes: list[int], spb: int = 10) -> np.ndarray:
    bits = [1] * (spb * 3)  # idle high
    for b in data_bytes:
        bits += [0] * spb  # start
        for k in range(8):
            bits += [(b >> k) & 1] * spb
        bits += [1] * (spb * 2)  # stop + idle
    return np.array(bits, dtype=np.float64) * 3.3


def test_uart_decoder() -> None:
    baud = 115200
    spb = 10
    sr = baud * spb
    sig = _synth_uart_bits([0x41, 0x5A], spb=spb)  # 'A', 'Z'
    res = decode_protocol("uart", sig, None, sr, {"baud": baud, "channel": 1})
    assert res["error"] is None
    assert len(res["items"]) == 2
    assert res["items"][0]["label"] == "0x41 'A'"
    assert res["items"][1]["label"] == "0x5A 'Z'"
    assert all(it["ok"] for it in res["items"])


def _build_can_frame_volts(arb_id: int, data: list[int], spb: int = 8) -> np.ndarray:
    # Assemble destuffed CAN 2.0A bitstream: SOF(0) + 11-bit ID + RTR(0) + IDE(0) + r0(0) + 4-bit DLC + data + CRC15
    bits = [0]
    bits += [(arb_id >> k) & 1 for k in range(10, -1, -1)]
    bits += [0, 0, 0]  # RTR, IDE, r0
    dlc = len(data)
    bits += [(dlc >> k) & 1 for k in range(3, -1, -1)]
    for byte in data:
        bits += [(byte >> k) & 1 for k in range(7, -1, -1)]
    crc = _can_crc15(bits)
    bits += [(crc >> k) & 1 for k in range(14, -1, -1)]

    # Bit-stuff up to end of CRC
    stuffed: list[int] = []
    same = 0
    last = -1
    for b in bits:
        stuffed.append(b)
        if b == last:
            same += 1
        else:
            same = 1
            last = b
        if same == 5:
            stuffed.append(1 - b)
            same = 1
            last = 1 - b

    # Append CRC delim(1), ACK(0), ACK delim(1), EOF(7x 1)
    wire = [1, 1, 1, 1] + stuffed + [1, 0, 1] + [1] * 8
    # CAN-H dominant=0 -> 3.5V, recessive=1 -> 2.5V
    samples = []
    for b in wire:
        samples += [2.5 if b == 1 else 3.5] * spb
    return np.array(samples, dtype=np.float64)


def test_can_decoder_with_bit_stuffing_and_crc() -> None:
    bitrate = 500_000
    spb = 8
    sr = bitrate * spb
    sig = _build_can_frame_volts(0x123, [0xDE, 0xAD, 0x00, 0xFF], spb=spb)
    res = decode_protocol("can", sig, None, sr, {"bitrate": bitrate, "can_source": "ch1"})
    assert res["error"] is None
    assert len(res["items"]) == 1
    it = res["items"][0]
    assert it["ok"] is True
    assert "0x123" in it["label"]
    assert "DE AD 00 FF" in it["label"]
    assert "CRC=OK" in it["detail"]
    assert "ACK=OK" in it["detail"]


def test_lin_decoder() -> None:
    baud = 19200
    spb = 8
    sr = baud * spb
    # ID = 0x12 -> compute valid PID with P0, P1
    fid = 0x12
    b = [(fid >> k) & 1 for k in range(6)]
    p0 = b[0] ^ b[1] ^ b[2] ^ b[4]
    p1 = (~(b[1] ^ b[3] ^ b[4] ^ b[5])) & 1
    pid = fid | (p0 << 6) | (p1 << 7)
    data = [0x11, 0x22]
    chk = _lin_checksum(data, pid)

    bits = [1] * (spb * 3)
    bits += [0] * (spb * 13)  # 13-bit break
    bits += [1] * (spb * 2)   # break delimiter
    for byte in [0x55, pid, *data, chk]:
        bits += [0] * spb
        for k in range(8):
            bits += [(byte >> k) & 1] * spb
        bits += [1] * (spb * 2)
    sig = np.array(bits, dtype=np.float64) * 12.0
    res = decode_protocol("lin", sig, None, sr, {"baud": baud, "channel": 1})
    assert len(res["items"]) == 1
    assert res["items"][0]["ok"] is True
    assert "0x12" in res["items"][0]["label"]
    assert "11 22" in res["items"][0]["label"]


def test_i2c_decoder() -> None:
    # Synthesize START, Addr 0x50 Write + ACK, Data 0xA5 + ACK, STOP
    scl: list[float] = []
    sda: list[float] = []

    def push(c: int, d: int, n: int = 4) -> None:
        scl.extend([3.3 * c] * n)
        sda.extend([3.3 * d] * n)

    def send_byte(val: int, ack: int = 0) -> None:
        for k in range(7, -1, -1):
            bit = (val >> k) & 1
            push(0, bit)
            push(1, bit)
            push(0, bit)
        push(0, ack)
        push(1, ack)
        push(0, ack)

    push(1, 1)  # idle
    push(1, 0)  # START
    push(0, 0)
    send_byte((0x50 << 1) | 0, ack=0)
    send_byte(0xA5, ack=0)
    push(0, 0)
    push(1, 0)
    push(1, 1)  # STOP

    res = decode_protocol("i2c", np.array(scl), np.array(sda), 1_000_000.0)
    kinds = [it["kind"] for it in res["items"]]
    assert kinds == ["I2C_START", "I2C_ADDR", "I2C_DATA", "I2C_STOP"]
    assert "0x50 W A" in res["items"][1]["label"]
    assert "0xA5 A" in res["items"][2]["label"]


def test_spi_decoder() -> None:
    # SPI Mode 0 (CPOL=0, CPHA=0), MSB first: send 0xC3, 0x5A
    sck: list[float] = []
    data: list[float] = []

    def push(c: int, d: int, n: int = 4) -> None:
        sck.extend([3.3 * c] * n)
        data.extend([3.3 * d] * n)

    push(0, 0, 8)
    for byte in [0xC3, 0x5A]:
        for k in range(7, -1, -1):
            bit = (byte >> k) & 1
            push(0, bit)
            push(1, bit)
        push(0, 0, 2)
    res = decode_protocol("spi", np.array(sck), np.array(data), 1_000_000.0, {"cpol": 0, "cpha": 0})
    assert [it["label"] for it in res["items"]] == ["0xC3", "0x5A"]
