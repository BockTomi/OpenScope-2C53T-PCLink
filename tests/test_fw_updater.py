"""Unit and API tests for In-UI Firmware Updater & Custom .bin validation."""
from __future__ import annotations

import struct
from pathlib import Path

from fastapi.testclient import TestClient

from openscope_pclink.fw_updater import (
    inspect_firmware_bytes,
    parse_sha256sums,
    parse_upstream_base,
)
from openscope_pclink.server import create_app


def _make_fake_valid_fw(size: int = 128 * 1024) -> bytes:
    # Valid AT32F403A Cortex-M4 vector table: SP in SRAM (0x20038000), Reset_Handler thumb bit set (0x08007101)
    hdr = struct.pack("<II", 0x20038000, 0x08007101)
    return hdr + b"\xaa" * (size - len(hdr))


def test_parse_helpers_and_binary_validation() -> None:
    sha_txt = (
        "beb2dbbaa753535b2dc75cafb2bf47b4f129c47c3ab4be0652e80bd2bff0516b  openscope-2c53t-ownfpga-meter-pclink.bin\n"
        "97c462b2c6270c71f3174fe7a99ccfeeee567359b702820bcc40172b8eb4f39f *openscope-2c53t-coldtrace-meter-pclink.bin\n"
    )
    sums = parse_sha256sums(sha_txt)
    assert len(sums) == 2
    assert sums["openscope-2c53t-ownfpga-meter-pclink.bin"].startswith("beb2dbba")

    up = parse_upstream_base('UPSTREAM_TAG="v0.6.0-rc4"\nUPSTREAM_COMMIT="efdccf2"\n')
    assert up["UPSTREAM_TAG"] == "v0.6.0-rc4"
    assert up["UPSTREAM_COMMIT"] == "efdccf2"

    good = inspect_firmware_bytes(_make_fake_valid_fw(), "test.bin")
    assert good["valid"] is True
    assert len(good["sha256"]) == 64
    assert len(good["crc32"]) == 8

    # Reject garbage / non-ARM files or too small files
    bad_small = inspect_firmware_bytes(b"hello world", "bad.bin")
    assert bad_small["valid"] is False

    bad_vec = inspect_firmware_bytes(b"\x00" * (100 * 1024), "zeros.bin")
    assert bad_vec["valid"] is False


def test_fw_updater_api_status_and_custom_upload(tmp_path: Path) -> None:
    app = create_app(sessions_dir=tmp_path / "sessions", demo_mode=True)
    with TestClient(app) as client:
        r_st = client.get("/api/fw/status")
        assert r_st.status_code == 200
        d = r_st.json()
        assert d["cdc_flash_available"] is True
        assert "ownfpga" in d["bundled"]

        # Reject invalid binary upload
        r_bad = client.post("/api/fw/upload?filename=broken.bin", content=b"not-a-firmware")
        assert r_bad.status_code == 400

        # Accept valid Cortex-M4 binary upload
        fw_bytes = _make_fake_valid_fw(96 * 1024)
        r_ok = client.post("/api/fw/upload?filename=my_custom.bin", content=fw_bytes)
        assert r_ok.status_code == 200
        body = r_ok.json()
        assert body["ok"] is True
        assert body["custom"]["filename"] == "my_custom.bin"
        assert body["custom"]["size"] == 96 * 1024

        # Status now reflects staged custom binary
        r_st2 = client.get("/api/fw/status")
        assert r_st2.json()["custom"]["filename"] == "my_custom.bin"
