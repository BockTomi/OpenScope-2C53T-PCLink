"""Cross-platform In-UI Firmware Updater & Custom .bin Flasher for FNIRSI 2C53T.

Supports:
  1. Checking GitHub (BockTomi/OpenScope-2C53T-PCLink) for the latest firmware
     builds, upstream base tag, and SHA256SUMS.txt (gracefully handles offline).
  2. Downloading a selected variant (ownfpga / coldtrace) and strictly verifying
     its SHA-256 and valid AT32F403A app-slot size BEFORE flashing.
  3. Accepting a user-selected custom local .bin file (reporting exact size,
     SHA-256, and CRC32 before flashing).
  4. Safely suspending DeviceHub's serial handle, running tools/cdc_flash.py
     with live progress streaming, and automatically resuming DeviceHub once
     the 2C53T reboots.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .poller import DeviceHub

GITHUB_OWNER = "BockTomi"
GITHUB_REPO = "OpenScope-2C53T-PCLink"
GITHUB_BRANCH = "main"

RAW_BASE = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/{GITHUB_BRANCH}"
API_TAGS_URL = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/tags?per_page=5"

VARIANTS: dict[str, str] = {
    "ownfpga": "openscope-2c53t-ownfpga-meter-pclink.bin",
    "coldtrace": "openscope-2c53t-coldtrace-meter-pclink.bin",
}

# AT32F403A 2C53T guest application bounds (matches tools/cdc_flash.py)
MIN_FW_BYTES = 64 * 1024
MAX_FW_BYTES = 757_760


def parse_sha256sums(text: str) -> dict[str, str]:
    """Parse standard `sha256sum` output into {filename: lowercase_hex_sha256}."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m:
            out[Path(m.group(2)).name] = m.group(1).lower()
    return out


def parse_upstream_base(text: str) -> dict[str, str]:
    """Parse key="value" lines from firmware_patch/UPSTREAM_BASE."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r'^\s*([A-Z0-9_]+)\s*=\s*"?([^"\n]+?)"?\s*$', line)
        if m:
            out[m.group(1)] = m.group(2).strip()
    return out


def inspect_firmware_bytes(data: bytes, filename: str = "firmware.bin") -> dict[str, Any]:
    """Validate size bounds and compute SHA-256 + CRC32 of a firmware image."""
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()
    crc32 = f"{zlib.crc32(data) & 0xFFFFFFFF:08X}"
    errors: list[str] = []
    if size < MIN_FW_BYTES:
        errors.append(f"Image too small ({size} B < {MIN_FW_BYTES} B)")
    if size > MAX_FW_BYTES:
        errors.append(f"Image exceeds 2C53T app slot ({size} B > {MAX_FW_BYTES} B)")
    # Basic ARM Cortex-M4 vector table sanity check: initial SP must point into 224 KB SRAM (0x20000000..0x20038000)
    if size >= 8:
        sp = int.from_bytes(data[0:4], "little")
        reset = int.from_bytes(data[4:8], "little")
        if not (0x20000000 <= sp <= 0x20038000):
            errors.append(f"Invalid Cortex-M initial SP (0x{sp:08X}, expected SRAM 0x20000000..0x20038000)")
        if not (0x08007000 <= reset <= 0x08100000) or (reset & 1) == 0:
            errors.append(f"Invalid Reset_Handler vector (0x{reset:08X})")
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "filename": Path(filename).name,
        "size": size,
        "size_kb": round(size / 1024.0, 1),
        "sha256": sha256,
        "crc32": crc32,
    }


def _find_cdc_flash_script() -> Path | None:
    pkg_dir = Path(__file__).resolve().parent
    candidates = [
        pkg_dir.parent / "tools" / "cdc_flash.py",
        pkg_dir.parent.parent / "OpenScope-2C53T-PCLink" / "tools" / "cdc_flash.py",
        pkg_dir.parent.parent / "repo" / "scripts" / "cdc_flash.py",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _find_bundled_fw_dir() -> Path | None:
    pkg_dir = Path(__file__).resolve().parent
    candidates = [
        pkg_dir.parent / "firmware_bin",
        pkg_dir.parent.parent / "OpenScope-2C53T-PCLink" / "firmware_bin",
        pkg_dir.parent.parent / "builds",
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return None


def _http_get_bytes(url: str, timeout: float = 12.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "OpenScope-2C53T-PCLink-Updater/0.3"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


class FirmwareUpdater:
    """Manages online GitHub checks, custom .bin staging, and live USB CDC flashing."""

    def __init__(self, hub: DeviceHub, cache_dir: Path) -> None:
        self.hub = hub
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None

        self.remote_info: dict[str, Any] = {
            "checked": False,
            "online": False,
            "latest_tag": None,
            "upstream_tag": None,
            "upstream_commit": None,
            "sha256sums": {},
            "error": None,
            "checked_at": None,
        }
        self.staged_custom: dict[str, Any] | None = None
        self._staged_custom_path: Path | None = None

        self.flash_state: dict[str, Any] = {
            "running": False,
            "stage": "idle",        # idle | downloading | verifying | flashing | done | error
            "progress": 0.0,        # 0..100
            "filename": None,
            "source": None,         # github | bundled | custom
            "message": "",
            "error": None,
            "ownfpga_power_cycle_hint": False,
            "log": [],
        }

    def status(self) -> dict[str, Any]:
        bundled_dir = _find_bundled_fw_dir()
        bundled: dict[str, dict[str, Any]] = {}
        if bundled_dir:
            for key, fname in VARIANTS.items():
                p = bundled_dir / fname
                if p.is_file():
                    bundled[key] = inspect_firmware_bytes(p.read_bytes(), fname)

        snap = self.hub.snapshot()
        with self._lock:
            return {
                "connected": bool(snap.get("connected")),
                "demo_mode": bool(snap.get("demo_mode")),
                "device_fw": (snap.get("status") or {}).get("fw_version"),
                "cdc_flash_available": _find_cdc_flash_script() is not None,
                "remote": dict(self.remote_info),
                "bundled": bundled,
                "custom": dict(self.staged_custom) if self.staged_custom else None,
                "flash": {
                    **self.flash_state,
                    "log": list(self.flash_state["log"][-80:]),
                },
            }

    def check_github(self) -> dict[str, Any]:
        """Check GitHub for latest tag, upstream base, and firmware SHA256SUMS.txt."""
        info: dict[str, Any] = {
            "checked": True,
            "online": False,
            "latest_tag": None,
            "upstream_tag": None,
            "upstream_commit": None,
            "sha256sums": {},
            "error": None,
            "checked_at": time.time(),
        }
        try:
            sums_txt = _http_get_bytes(f"{RAW_BASE}/firmware_bin/SHA256SUMS.txt", timeout=8.0).decode("utf-8", errors="replace")
            info["sha256sums"] = parse_sha256sums(sums_txt)
            info["online"] = True
            try:
                up_txt = _http_get_bytes(f"{RAW_BASE}/firmware_patch/UPSTREAM_BASE", timeout=6.0).decode("utf-8", errors="replace")
                up = parse_upstream_base(up_txt)
                info["upstream_tag"] = up.get("UPSTREAM_TAG")
                info["upstream_commit"] = (up.get("UPSTREAM_COMMIT") or "")[:7] or None
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
            try:
                tags_raw = _http_get_bytes(API_TAGS_URL, timeout=6.0).decode("utf-8", errors="replace")
                tags = json.loads(tags_raw)
                if isinstance(tags, list) and tags:
                    info["latest_tag"] = tags[0].get("name")
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
                pass
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            info["online"] = False
            info["error"] = f"Offline / GitHub unreachable ({exc})"

        with self._lock:
            self.remote_info = info
        return self.status()

    def stage_custom_upload(self, filename: str, data: bytes) -> dict[str, Any]:
        """Validate and stage a user-uploaded custom .bin file before flashing."""
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename or "custom.bin").name)
        if not safe_name.lower().endswith(".bin"):
            safe_name += ".bin"
        meta = inspect_firmware_bytes(data, safe_name)
        if not meta["valid"]:
            return {"ok": False, "custom": meta, "error": "; ".join(meta["errors"])}

        dest = self.cache_dir / f"custom_{safe_name}"
        dest.write_bytes(data)
        with self._lock:
            self.staged_custom = meta
            self._staged_custom_path = dest
        return {"ok": True, "custom": meta}

    def start_flash(self, source: str = "github", variant: str = "ownfpga", port: str | None = None) -> dict[str, Any]:
        """Start background download/verify + USB CDC flash."""
        if source not in ("github", "bundled", "custom"):
            raise ValueError(f"Invalid firmware source: {source}")
        if source in ("github", "bundled") and variant not in VARIANTS:
            raise ValueError(f"Invalid variant: {variant}")

        cdc_script = _find_cdc_flash_script()
        if cdc_script is None:
            raise RuntimeError("tools/cdc_flash.py not found")

        with self._lock:
            if self.flash_state["running"]:
                raise RuntimeError("Firmware flash already in progress")
            if source == "custom" and (not self._staged_custom_path or not self._staged_custom_path.is_file()):
                raise RuntimeError("No custom .bin file uploaded yet")

            self.flash_state = {
                "running": True,
                "stage": "downloading" if source == "github" else "verifying",
                "progress": 2.0,
                "filename": self.staged_custom["filename"] if (source == "custom" and self.staged_custom) else VARIANTS.get(variant),
                "source": source,
                "message": "Preparing firmware image...",
                "error": None,
                "ownfpga_power_cycle_hint": False,
                "log": [],
            }

        def _append_log(line: str) -> None:
            with self._lock:
                self.flash_state["log"].append(line)
                if len(self.flash_state["log"]) > 200:
                    self.flash_state["log"] = self.flash_state["log"][-200:]

        def _set_state(**kwargs: Any) -> None:
            with self._lock:
                self.flash_state.update(kwargs)

        def _run() -> None:
            suspended = False
            try:
                # 1. Resolve and verify .bin image
                if source == "github":
                    fname = VARIANTS[variant]
                    _set_state(stage="downloading", progress=5.0, message="Fetching SHA256SUMS.txt from GitHub...")
                    _append_log(f"[updater] Checking {RAW_BASE}/firmware_bin/SHA256SUMS.txt")
                    sums = parse_sha256sums(_http_get_bytes(f"{RAW_BASE}/firmware_bin/SHA256SUMS.txt", timeout=10.0).decode("utf-8", errors="replace"))
                    expected_sha = sums.get(fname)
                    if not expected_sha:
                        raise RuntimeError(f"{fname} not listed in remote SHA256SUMS.txt")

                    _set_state(progress=12.0, message=f"Downloading {fname} from GitHub...")
                    _append_log(f"[updater] Downloading {fname}...")
                    data = _http_get_bytes(f"{RAW_BASE}/firmware_bin/{fname}", timeout=30.0)
                    meta = inspect_firmware_bytes(data, fname)
                    if not meta["valid"]:
                        raise RuntimeError("Downloaded binary invalid: " + "; ".join(meta["errors"]))
                    if meta["sha256"] != expected_sha:
                        raise RuntimeError(f"SHA-256 mismatch! Got {meta['sha256'][:12]}..., expected {expected_sha[:12]}...")

                    _append_log(f"[updater] SHA-256 verified OK ({meta['sha256'][:16]}...), CRC32={meta['crc32']}, {meta['size']} B")
                    fw_path = self.cache_dir / fname
                    fw_path.write_bytes(data)
                elif source == "bundled":
                    fname = VARIANTS[variant]
                    bdir = _find_bundled_fw_dir()
                    if not bdir or not (bdir / fname).is_file():
                        raise RuntimeError(f"Bundled binary not found: {fname}")
                    fw_path = bdir / fname
                    meta = inspect_firmware_bytes(fw_path.read_bytes(), fname)
                    if not meta["valid"]:
                        raise RuntimeError("Bundled binary invalid: " + "; ".join(meta["errors"]))
                    _append_log(f"[updater] Using bundled {fname} (CRC32={meta['crc32']}, {meta['size']} B)")
                else:
                    with self._lock:
                        assert self._staged_custom_path is not None
                        fw_path = self._staged_custom_path
                    meta = inspect_firmware_bytes(fw_path.read_bytes(), fw_path.name)
                    if not meta["valid"]:
                        raise RuntimeError("Custom binary invalid: " + "; ".join(meta["errors"]))
                    _append_log(f"[updater] Using custom {fw_path.name} (CRC32={meta['crc32']}, {meta['size']} B)")

                total_bytes = meta["size"]

                # 2. Cleanly suspend DeviceHub's USB serial handle so cdc_flash.py gets exclusive access
                _set_state(stage="flashing", progress=18.0, message="Releasing USB serial port...")
                _append_log("[updater] Suspending live PC-Link serial poller...")
                self.hub.suspend_serial(timeout=3.0)
                suspended = True
                time.sleep(0.4)

                # 3. Execute tools/cdc_flash.py and stream live progress
                cmd = [sys.executable, "-u", str(cdc_script), str(fw_path), "--slot", "b"]
                if port:
                    cmd += ["--port", port]
                _append_log(f"[updater] Running: {' '.join(cmd)}")
                _set_state(progress=20.0, message="Staging firmware to 2C53T over USB-C...")

                env = dict(os.environ)
                env["PYTHONUNBUFFERED"] = "1"
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    env=env,
                )
                assert proc.stdout is not None
                for raw_line in proc.stdout:
                    line = raw_line.rstrip()
                    if not line:
                        continue
                    _append_log(line)
                    # Parse progress markers from cdc_flash.py (e.g. "..64K", "..512K", "DONE_FINAL")
                    m_k = re.search(r"(\d+)K\b", line)
                    if m_k and total_bytes > 0:
                        sent_b = int(m_k.group(1)) * 1024
                        pct = min(90.0, 20.0 + (sent_b / total_bytes) * 70.0)
                        _set_state(progress=round(pct, 1), message=f"Uploading {m_k.group(1)} KB / {round(total_bytes / 1024)} KB...")
                    elif "CRC" in line.upper() or "APPLY" in line.upper() or "COMMIT" in line.upper():
                        _set_state(progress=94.0, message="Verifying CRC32 & applying firmware on 2C53T...")
                    elif "DONE" in line.upper():
                        _set_state(progress=98.0, message="Firmware applied! Rebooting 2C53T...")

                rc = proc.wait()
                if rc != 0:
                    raise RuntimeError(f"cdc_flash.py exited with code {rc}")

                is_ownfpga = "ownfpga" in fw_path.name.lower()
                _set_state(
                    stage="done",
                    progress=100.0,
                    message="Firmware update complete! Reconnecting...",
                    ownfpga_power_cycle_hint=is_ownfpga,
                )
                _append_log("[updater] SUCCESS! Waiting for 2C53T to reboot and reconnecting PC-Link...")
            except Exception as exc:  # noqa: BLE001
                _append_log(f"[updater] ERROR: {exc}")
                _set_state(stage="error", error=str(exc), message=f"Update failed: {exc}")
            finally:
                if suspended:
                    time.sleep(1.5)
                    self.hub.resume_serial()
                _set_state(running=False)

        self._worker = threading.Thread(target=_run, name="fw-updater", daemon=True)
        self._worker.start()
        return self.status()
