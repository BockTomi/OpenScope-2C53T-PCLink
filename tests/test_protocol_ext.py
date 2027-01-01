"""Unit tests for M6 + FEATURE_PCLINK binary protocol codecs."""
from __future__ import annotations

import math
import struct

import pytest

from openscope_pclink import protocol_ext as pe


def test_parse_state_decodes_m6_and_pclink_keys() -> None:
    payload = bytearray([pe.STATE_VERSION])
    payload += bytes([0x01, 1, 0])  # mode = 0
    payload += bytes([0x14, 1, 1])  # running = 1
    payload += bytes([0x27, 4]) + struct.pack("<f", 128.0)  # ch1_zero
    payload += bytes([0x41, 4]) + struct.pack("<f", 1234.5)  # sg_freq
    payload += bytes([0x53, 1, 1])  # dual_dmm = 1
    payload += bytes([0x54, 1, 2])  # acq_mode = 2 (Average)
    payload += bytes([0x56, 1, 1])  # own_fpga = 1
    payload += bytes([0x60, 1, 0])  # wifi_mode = 0 (Auto)
    payload += bytes([0x61, 1, 1])  # wifi_state = 1 (AP Active)
    payload += bytes([0x62, 4]) + struct.pack("<I", 0x0104A8C0)  # 192.168.4.1
    payload += bytes([0x63, 1, 2])  # wifi_clients = 2
    payload += bytes([0x64, 1, 87])  # wifi_batt = 87%
    payload += bytes([0xEE, 2, 0x12, 0x34])  # unknown future key -> safely skipped

    st = pe.parse_state(bytes(payload))
    assert st["mode"] == 0
    assert st["running"] == 1
    assert st["ch1_zero"] == pytest.approx(128.0)
    assert st["sg_freq"] == pytest.approx(1234.5)
    assert st["dual_dmm"] == 1
    assert st["acq_mode"] == 2
    assert st["own_fpga"] == 1
    assert st["wifi_mode"] == 0
    assert st["wifi_state"] == 1
    assert st["wifi_ip"] == 0x0104A8C0
    assert st["wifi_clients"] == 2
    assert st["wifi_batt"] == 87


def test_encode_set_param_validation() -> None:
    raw = pe.encode_set_param("dual_dmm", 1)
    assert raw == bytes([0x53, 1])

    raw_ip = pe.encode_set_param("wifi_ip", 0x0104A8C0)
    assert raw_ip == bytes([0x62, 0xC0, 0xA8, 0x04, 0x01])

    raw_batt = pe.encode_set_param("wifi_batt", 0xFF)
    assert raw_batt == bytes([0x64, 0xFF])

    raw_f = pe.encode_set_param("sg_freq", 1000.0)
    assert raw_f[0] == 0x41
    assert struct.unpack("<f", raw_f[1:])[0] == pytest.approx(1000.0)

    with pytest.raises(ValueError, match="read-only"):
        pe.encode_set_param("own_fpga", 0)

    with pytest.raises(ValueError, match="non-finite"):
        pe.encode_set_param("sg_freq", math.nan)
