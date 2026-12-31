#!/usr/bin/env python3
"""Sequential O_DIRECT IAP flasher for FNIRSI 2C53T on Linux.

The 2C53T's stock IAP bootloader is a streaming virtual FAT16 emulator that
writes incoming data sectors SEQUENTIALLY to 0x08007000 + write_offset,
ignoring sector LBAs. Linux's buffered page cache (`mcopy -i /dev/sdX`) can
reorder dirty pages on images >120 KB, corrupting upper flash.

This script stages the file with mcopy into a temporary image (using a clean
8.3 filename `APP_2C53T.BIN`), diffs the changed 2048-byte sectors, and writes
ONLY those changed sectors directly to /dev/sdX in strictly ascending order
with O_DIRECT | O_SYNC (bypassing the Linux page cache completely).
"""

from __future__ import annotations

import errno
import mmap
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SECTOR_SIZE = 2048
APP_SLOT_MAX = 0x080C0000 - 0x08007000  # 757,760 bytes
HEADER_READ_SIZE = 64 * 1024  # BPB (0x0) + FATs (0x3000/0x3800) + Root Dir (0x4000)


def find_iap_device() -> str:
    r = subprocess.run(
        ["lsblk", "-J", "-o", "NAME,LABEL,SIZE,TRAN,MOUNTPOINT"],
        capture_output=True,
        text=True,
        check=True,
    )
    import json

    data = json.loads(r.stdout)
    for dev in data.get("blockdevices", []):
        if (dev.get("label") or "").upper() == "IAP":
            if dev.get("mountpoint"):
                subprocess.run(["umount", f"/dev/{dev['name']}"], check=False)
            return f"/dev/{dev['name']}"
    raise SystemExit("ERROR: No IAP volume found. Put 2C53T in IAP mode (MENU+Reset / MENU+Power) first.")


def verify_iap_label(buf: bytes) -> None:
    if len(buf) < 0x4020:
        raise SystemExit("ERROR: Snapshot too short.")
    labels = []
    bpb_label = buf[0x2B:0x36].decode("ascii", "replace").strip()
    if bpb_label:
        labels.append(bpb_label)
    for off in range(0x4000, min(0x4400, len(buf) - 31), 32):
        entry = buf[off : off + 32]
        if entry[0] == 0x00:
            break
        if entry[0] != 0xE5 and (entry[11] & 0x08) and entry[11] != 0x0F:
            labels.append(entry[:11].decode("ascii", "replace").strip())
            break
    if not any(lbl.upper() == "IAP" for lbl in labels):
        raise SystemExit(f"ERROR: Refusing to write — FAT labels are {labels!r}, not 'IAP'.")


def read_snapshot(dev: str) -> bytes:
    fd = os.open(dev, os.O_RDONLY | os.O_DIRECT)
    try:
        dev_size = os.lseek(fd, 0, os.SEEK_END)
        os.lseek(fd, 0, os.SEEK_SET)
        if dev_size < 1024 * 1024 or dev_size > 32 * 1024 * 1024:
            raise SystemExit(f"ERROR: Unexpected IAP volume size {dev_size} bytes (expected ~8 MB).")
        buf = mmap.mmap(-1, SECTOR_SIZE)
        chunks = []
        remaining = min(HEADER_READ_SIZE, dev_size)
        while remaining > 0:
            n = os.readv(fd, [buf])
            if n == 0:
                break
            chunks.append(bytes(buf[:n]))
            remaining -= n
        buf.close()
        head = b"".join(chunks)
        return head + b"\x00" * (dev_size - len(head))
    finally:
        os.close(fd)


def flash_direct(dev: str, fw_path: Path) -> None:
    if not fw_path.is_file():
        raise SystemExit(f"ERROR: Firmware not found: {fw_path}")
    fw_size = fw_path.stat().st_size
    if fw_size == 0 or fw_size > APP_SLOT_MAX:
        raise SystemExit(f"ERROR: Invalid firmware size {fw_size} (max {APP_SLOT_MAX}).")

    # Stage snapshot in temp files
    snap_bytes = read_snapshot(dev)
    verify_iap_label(snap_bytes)

    with tempfile.TemporaryDirectory(prefix="2c53t_iap_") as td:
        before_path = Path(td) / "before.img"
        after_path = Path(td) / "after.img"
        before_path.write_bytes(snap_bytes)
        shutil.copyfile(before_path, after_path)

        env = dict(os.environ, MTOOLS_SKIP_CHECK="1")
        m = subprocess.run(
            ["mcopy", "-o", "-i", str(after_path), str(fw_path), "::/APP_2C53T.BIN"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        if m.returncode != 0:
            raise SystemExit(f"ERROR: mcopy staging failed: {m.stderr or m.stdout}")

        after_bytes = after_path.read_bytes()

    changed: list[int] = []
    n_sectors = len(after_bytes) // SECTOR_SIZE
    for s in range(n_sectors):
        off = s * SECTOR_SIZE
        if snap_bytes[off : off + SECTOR_SIZE] != after_bytes[off : off + SECTOR_SIZE]:
            changed.append(s)

    if not changed:
        raise SystemExit("ERROR: No changed sectors detected.")

    print(f"Target:  {dev} (verified IAP FAT16)")
    print(f"Image:   {fw_path.name} ({fw_size} bytes)")
    print(f"Sectors: {len(changed)} changed 2048-byte sectors (LBA {changed[0]}..{changed[-1]}), strict O_DIRECT|O_SYNC order")

    fd = os.open(dev, os.O_RDWR | os.O_DIRECT | os.O_SYNC)
    aligned = mmap.mmap(-1, SECTOR_SIZE)
    try:
        for idx, s in enumerate(changed):
            off = s * SECTOR_SIZE
            aligned.seek(0)
            aligned.write(after_bytes[off : off + SECTOR_SIZE])
            is_last = idx == len(changed) - 1
            try:
                os.lseek(fd, off, os.SEEK_SET)
                written = os.writev(fd, [aligned])
                if written != SECTOR_SIZE:
                    raise OSError(errno.EIO, f"short write {written}/{SECTOR_SIZE}")
            except OSError as e:
                if is_last and e.errno in (errno.EIO, errno.ENODEV, errno.ENXIO, errno.ESHUTDOWN):
                    print(f"\n  [{idx + 1}/{len(changed)}] Last sector triggered immediate reboot (OK).")
                    return
                raise SystemExit(
                    f"\nERROR at sector {idx + 1}/{len(changed)} (LBA {s}): {e}. "
                    "Re-enter IAP mode and retry."
                ) from e

            if (idx + 1) % 20 == 0 or is_last:
                pct = (idx + 1) * 100 // len(changed)
                sys.stdout.write(f"\r  Flashing sequentially... {idx + 1}/{len(changed)} ({pct}%)")
                sys.stdout.flush()
        print("\nDone! All sectors written sequentially with O_DIRECT|O_SYNC.")
    finally:
        aligned.close()
        try:
            os.close(fd)
        except OSError:
            pass


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(f"Usage: sudo {sys.argv[0]} <firmware.bin>")
    if os.geteuid() != 0:
        raise SystemExit("ERROR: Run with sudo so /dev/sdX can be opened with O_DIRECT.")
    dev = find_iap_device()
    flash_direct(dev, Path(sys.argv[1]))


if __name__ == "__main__":
    main()
