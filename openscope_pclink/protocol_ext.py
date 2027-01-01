"""Extended binary protocol codecs for OpenScope-2C53T M6 + FEATURE_PCLINK.

Matches `firmware/src/drivers/esp_comm.h` and `firmware/src/tasks/remote_ops.c`
wire formats (ESP_PROTO_VERSION = 1, ESP_STATE_VERSION = 1).
"""
from __future__ import annotations

import math
import struct
from typing import Any

from openscope import proto
from openscope.device import Device, Nak

# Commands (M6)
CMD_GET_STATE = 0x23
CMD_SET_MODE = 0x24
CMD_SET_PARAM = 0x2A
CMD_ACTION = 0x2B

# Responses
RSP_STATE = 0x92

# Extended error codes (esp_comm.h)
ERRORS_EXT: dict[int, str] = {
    **proto.ERRORS,
    0x0E: "HW_REFUSED",
    0x0F: "UNKNOWN_KEY",
    0x10: "READ_ONLY",
    0x11: "OUTCOME_UNKNOWN",
}

# Actions
ACT_METER_RESET = 0x01
ACT_SETTINGS_SAVE = 0x02

STATE_VERSION = 1

# Value struct formats (little-endian)
VT_U8 = "<B"
VT_I16 = "<h"
VT_U16 = "<H"
VT_U32 = "<I"
VT_I32 = "<i"
VT_F32 = "<f"

# Key table: key_id -> (canonical_name, struct_fmt, writable)
KEY_SPECS: dict[int, tuple[str, str, bool]] = {
    0x01: ("mode", VT_U8, False),
    0x02: ("theme", VT_U8, True),
    0x03: ("startup", VT_U8, True),
    0x04: ("math", VT_U8, True),
    0x05: ("math_op", VT_U8, True),
    0x06: ("persist", VT_U8, True),
    0x07: ("frame_gen", VT_U32, False),
    0x10: ("timebase", VT_U8, True),
    0x11: ("timebase_hw", VT_U8, False),
    0x12: ("sample_rate", VT_U32, False),
    0x13: ("rate_tier", VT_U8, False),
    0x14: ("running", VT_U8, True),
    0x15: ("view", VT_U8, True),
    0x16: ("graticule", VT_U8, True),
    0x17: ("softtrig", VT_U8, True),
    0x18: ("counts_per_div", VT_U16, False),
    0x19: ("trig_mode", VT_U8, True),
    0x1A: ("trig_edge", VT_U8, True),
    0x1B: ("trig_source", VT_U8, True),
    0x1C: ("trig_level", VT_I16, True),
    0x1D: ("trig_x", VT_I32, True),
    0x1E: ("trig_code", VT_U8, False),
    0x1F: ("active_ch", VT_U8, True),
    # CH1 (base 0x20)
    0x20: ("ch1_enabled", VT_U8, True),
    0x21: ("ch1_vdiv", VT_U8, True),
    0x22: ("ch1_coupling", VT_U8, True),
    0x23: ("ch1_probe", VT_U8, True),
    0x24: ("ch1_uv_per_div", VT_U32, False),
    0x25: ("ch1_vdiv_tier", VT_U8, False),
    0x26: ("ch1_position", VT_I16, True),
    0x27: ("ch1_zero", VT_F32, False),
    # CH2 (base 0x28)
    0x28: ("ch2_enabled", VT_U8, True),
    0x29: ("ch2_vdiv", VT_U8, True),
    0x2A: ("ch2_coupling", VT_U8, True),
    0x2B: ("ch2_probe", VT_U8, True),
    0x2C: ("ch2_uv_per_div", VT_U32, False),
    0x2D: ("ch2_vdiv_tier", VT_U8, False),
    0x2E: ("ch2_position", VT_I16, True),
    0x2F: ("ch2_zero", VT_F32, False),
    # Meter
    0x30: ("meter_function", VT_U8, True),
    0x31: ("meter_layout", VT_U8, True),
    0x32: ("meter_rel", VT_U8, True),
    0x33: ("meter_hold", VT_U8, True),
    # Signal generator (FEATURE_PCLINK)
    0x40: ("sg_wave", VT_U8, True),
    0x41: ("sg_freq", VT_F32, True),
    0x42: ("sg_amp", VT_F32, True),
    0x43: ("sg_offset", VT_F32, True),
    0x44: ("sg_duty", VT_U8, True),
    0x45: ("sg_output", VT_U8, True),
    0x46: ("sg_freq_actual", VT_F32, False),
    # Extended scope & PC-Link
    0x50: ("trig_volts", VT_F32, False),
    0x51: ("trig_state", VT_U8, False),
    0x52: ("readout", VT_U8, True),
    0x53: ("dual_dmm", VT_U8, True),
    0x54: ("acq_mode", VT_U8, True),
    0x55: ("acq_active", VT_U8, False),
    0x56: ("own_fpga", VT_U8, False),
    # External ESP32-S3 WiFi Bridge (FEATURE_PCLINK)
    0x60: ("wifi_mode", VT_U8, True),
    0x61: ("wifi_state", VT_U8, True),
    0x62: ("wifi_ip", VT_U32, True),
    0x63: ("wifi_clients", VT_U8, True),
    0x64: ("wifi_batt", VT_U8, True),
}

NAME_TO_KEY: dict[str, int] = {spec[0]: kid for kid, spec in KEY_SPECS.items()}

METER_SUBMODE_NAMES: list[str] = [
    "DC V",
    "AC V",
    "DC mA",
    "DC A",
    "AC mA",
    "AC A",
    "Resistance",
    "Continuity",
    "Diode",
    "Capacitance",
    "Temperature",
]

SIGGEN_WAVE_NAMES: list[str] = [
    "Sine",
    "Square",
    "Triangle",
    "Sawtooth",
    "FullRect",
    "HalfRect",
    "Pulse",
    "Noise",
]

ACQ_MODE_NAMES: list[str] = ["Normal", "Peak", "Average"]

WIFI_MODE_NAMES: list[str] = ["Auto", "AP", "STA"]
WIFI_STATE_NAMES: list[str] = [
    "Off",
    "AP Active",
    "Connecting",
    "STA Connected",
    "AP Fallback",
    "STA Error",
]

TRIG_MODE_NAMES: list[str] = ["Auto", "Normal", "Single"]
TRIG_STATE_NAMES: list[str] = ["Auto", "Trig'd", "Wait", "Armed", "Done"]
VDIV_LABELS: list[str] = [
    "10 mV",
    "20 mV",
    "50 mV",
    "100 mV",
    "200 mV",
    "500 mV",
    "1 V",
    "2 V",
    "5 V",
    "10 V",
]

# Exact 2C53T hardware timebase ladder (scope_timebase.c, 25 samples/div on LCD,
# 102.3 samples/div on 10-div PC canvas). Index = reg 0x01 code (0..20).
TIMEBASE_LABELS: list[str] = [
    "200 ns/div (125M)",   # 0 (same rate as 4)
    "200 ns/div (125M)",   # 1
    "200 ns/div (125M)",   # 2
    "200 ns/div (125M)",   # 3
    "200 ns/div (125M)",   # 4
    "400 ns/div (62.5M)",  # 5 (ownfpga: 62.5 MS/s; stock: 50 MS/s)
    "1 µs/div (25M)",      # 6
    "2 µs/div (12.5M)",    # 7
    "5 µs/div (5M)",       # 8
    "10 µs/div (2.5M)",    # 9
    "20 µs/div (1.25M)",   # 10
    "50 µs/div (500k)",    # 11
    "100 µs/div (250k)",   # 12
    "200 µs/div (125k)",   # 13
    "500 µs/div (50k)",    # 14
    "1 ms/div (25k)",      # 15
    "2 ms/div (12.5k)",    # 16
    "5 ms/div (5k)",       # 17
    "10 ms/div (2.5k)",    # 18
    "20 ms/div (1.25k)",   # 19
    "50 ms/div (500 S/s)", # 20
]


def parse_state(payload: bytes) -> dict[str, Any]:
    """Decode an ESP_RSP_STATE TLV payload into a canonical dictionary."""
    if not payload:
        raise proto.ProtocolError("empty STATE payload")
    ver = payload[0]
    if ver != STATE_VERSION:
        raise proto.ProtocolError(f"unsupported STATE version {ver} (expected {STATE_VERSION})")

    out: dict[str, Any] = {"state_version": ver}
    pos = 1
    n = len(payload)
    while pos < n:
        if pos + 2 > n:
            raise proto.ProtocolError(f"truncated STATE TLV header at offset {pos}")
        key = payload[pos]
        vlen = payload[pos + 1]
        pos += 2
        if pos + vlen > n:
            raise proto.ProtocolError(
                f"truncated STATE TLV value for key 0x{key:02X}: need {vlen}, have {n - pos}"
            )
        raw = payload[pos : pos + vlen]
        pos += vlen
        spec = KEY_SPECS.get(key)
        if spec is None:
            continue
        name, fmt, _ = spec
        expected_len = struct.calcsize(fmt)
        if vlen != expected_len:
            continue
        (val,) = struct.unpack(fmt, raw)
        if fmt == VT_F32 and not math.isfinite(val):
            continue
        out[name] = val
    return out


def encode_set_param(key: str | int, value: Any) -> bytes:
    """Encode a SET_PARAM payload [u8 key][LE value]."""
    if isinstance(key, str):
        if key not in NAME_TO_KEY:
            raise ValueError(f"unknown parameter key: {key!r}")
        kid = NAME_TO_KEY[key]
    else:
        kid = int(key)
    spec = KEY_SPECS.get(kid)
    if spec is None:
        raise ValueError(f"unknown parameter key id: 0x{kid:02X}")
    name, fmt, writable = spec
    if not writable:
        raise ValueError(f"parameter {name!r} is read-only")
    if fmt == VT_F32:
        fval = float(value)
        if not math.isfinite(fval):
            raise ValueError(f"non-finite float for {name!r}: {value!r}")
        packed = struct.pack(fmt, fval)
    else:
        ival = round(float(value)) if isinstance(value, float) else int(value)
        packed = struct.pack(fmt, ival)
    return bytes([kid]) + packed


def encode_set_mode(mode: int) -> bytes:
    if not 0 <= mode <= 3:
        raise ValueError(f"invalid mode {mode}")
    return bytes([mode])


def encode_action(action: int, arg: int = 0) -> bytes:
    return bytes([action & 0xFF, arg & 0xFF])


class ExtendedDevice:
    """Wrapper over `openscope.device.Device` adding M6 + PC-Link methods."""

    def __init__(self, dev: Device) -> None:
        self.dev = dev

    @classmethod
    def open(cls, port: str | None = None, timeout: float = 1.5) -> ExtendedDevice:
        return cls(Device.open(port=port, timeout=timeout))

    def close(self) -> None:
        self.dev.close()

    def status(self) -> proto.Status:
        return self.dev.status()

    def get_state(self) -> dict[str, Any]:
        frame = self.dev.request(CMD_GET_STATE, b"", expect=(RSP_STATE,))
        return parse_state(frame.payload)

    def set_mode(self, mode: int) -> dict[str, Any]:
        frame = self.dev.request(CMD_SET_MODE, encode_set_mode(mode), expect=(RSP_STATE,))
        return parse_state(frame.payload)

    def set_param(self, key: str | int, value: Any) -> dict[str, Any]:
        frame = self.dev.request(CMD_SET_PARAM, encode_set_param(key, value), expect=(RSP_STATE,))
        return parse_state(frame.payload)

    def action(self, action_id: int, arg: int = 0) -> None:
        self.dev.request(CMD_ACTION, encode_action(action_id, arg), expect=(proto.RSP_ACK,))

    def meter(self) -> proto.MeterReading:
        return self.dev.meter()

    def waveform(self, mask: int = proto.WAVE_MASK_CH1 | proto.WAVE_MASK_CH2) -> list[proto.Waveform]:
        return self.dev.waveform(mask)

    def press(self, button: str | int) -> None:
        self.dev.press(button)


def nak_code_name(err: Nak) -> str:
    return ERRORS_EXT.get(err.code, f"0x{err.code:02X}")
