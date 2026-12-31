#!/usr/bin/env python3
"""Cross-platform (Windows / macOS / Linux) USB CDC firmware flasher wrapper.

Stops any running `openscope_pclink.server` to prevent serial port contention,
then invokes `tools/cdc_flash.py` over the OpenScope USB CDC port (VID:PID 2e3c:5740).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path


def _stop_running_server() -> None:
    """Best-effort stop of any running openscope_pclink.server on Win/Mac/Linux."""
    try:
        if sys.platform == "win32":
            ps = (
                "Get-CimInstance Win32_Process | "
                "Where-Object { $_.CommandLine -match 'openscope_pclink\\.server' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False, capture_output=True)
        else:
            subprocess.run(["pkill", "-f", r"openscope_pclink\.server"], check=False, capture_output=True)
        time.sleep(0.6)
    except OSError:
        pass


def _resolve_firmware_path(arg: str | None) -> Path:
    repo_root = Path(__file__).resolve().parent.parent
    fw_dir = repo_root / "firmware_bin"
    if not arg or arg.lower() == "ownfpga":
        return fw_dir / "openscope-2c53t-ownfpga-meter-pclink.bin"
    if arg.lower() == "coldtrace":
        return fw_dir / "openscope-2c53t-coldtrace-meter-pclink.bin"
    return Path(arg)


def main() -> int:
    parser = argparse.ArgumentParser(description="Flash OpenScope-2C53T PC-Link firmware over USB CDC")
    parser.add_argument(
        "firmware_bin",
        nargs="?",
        default=None,
        help="Path to firmware .bin file, or 'ownfpga' (default) / 'coldtrace'",
    )
    parser.add_argument("--port", default=None, help="Explicit serial port (e.g. COM5, /dev/ttyACM1, /dev/cu.usbmodem...)")
    parser.add_argument("--slot", choices=["a", "b"], default="b", help="W25Q cache slot (default: b)")
    parser.add_argument("--stage-only", action="store_true", help="Stage & verify CRC only without applying")
    args = parser.parse_args()

    fw_path = _resolve_firmware_path(args.firmware_bin)
    if not fw_path.is_file():
        print(f"ERROR: Firmware binary not found: {fw_path}", file=sys.stderr)
        return 1

    _stop_running_server()

    cdc_script = Path(__file__).resolve().parent / "cdc_flash.py"
    cmd = [sys.executable, str(cdc_script), str(fw_path), "--slot", args.slot]
    if args.port:
        cmd += ["--port", args.port]
    if args.stage_only:
        cmd.append("--stage-only")

    print(f"Flashing {fw_path.name} over USB CDC ({sys.platform})...")
    res = subprocess.run(cmd, check=False)
    if res.returncode == 0 and "ownfpga" in fw_path.name.lower():
        print("\n=== IMPORTANT (ownfpga first-time switch) ===")
        print("If the 2C53T was previously running a stock-bitstream firmware, perform ONE")
        print("full power-off cycle now (unplug USB, hold POWER until off, wait 3s, plug back in)")
        print("so the GW1N-2 FPGA SRAM clears and loads the new open-source FPGA bitstream.")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(main())
