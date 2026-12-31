"""Timestamped session recorder, offline timeline player, and CSV/NPZ exporter."""
from __future__ import annotations

import csv
import io
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np


@dataclass
class RecordedScopeFrame:
    ts: float
    frame_id: int
    sample_rate_hz: int
    timebase_idx: int
    counts_per_div: int
    head_skip: int
    ch1_samples: bytes | None
    ch1_uv_per_div: int
    ch1_probe: int
    ch1_zero: float
    ch2_samples: bytes | None
    ch2_uv_per_div: int
    ch2_probe: int
    ch2_zero: float


@dataclass
class RecordedDmmSample:
    ts: float
    update_count: int
    value: float
    display: str
    unit: str
    submode: int
    submode_name: str
    flags: int


class SessionRecorder:
    """Records synchronized scope captures and DMM samples to disk."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.recording: bool = False
        self.session_id: str | None = None
        self.started_at: float = 0.0
        self._scope_frames: list[RecordedScopeFrame] = []
        self._dmm_samples: list[RecordedDmmSample] = []

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "recording": self.recording,
                "session_id": self.session_id,
                "scope_frames": len(self._scope_frames),
                "dmm_samples": len(self._dmm_samples),
                "duration_s": round(time.time() - self.started_at, 2) if self.recording else 0.0,
            }

    def start(self, label: str = "") -> dict[str, Any]:
        with self._lock:
            if self.recording:
                return self._status_unlocked()
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            safe_label = "".join(c for c in label if c.isalnum() or c in "-_")[:32]
            self.session_id = f"{stamp}_{safe_label}" if safe_label else stamp
            self.started_at = time.time()
            self._scope_frames = []
            self._dmm_samples = []
            self.recording = True
            return self._status_unlocked()

    def _status_unlocked(self) -> dict[str, Any]:
        return {
            "recording": self.recording,
            "session_id": self.session_id,
            "scope_frames": len(self._scope_frames),
            "dmm_samples": len(self._dmm_samples),
            "duration_s": round(time.time() - self.started_at, 2) if self.recording else 0.0,
        }

    def add_scope_frame(self, frame: RecordedScopeFrame) -> None:
        with self._lock:
            if not self.recording:
                return
            self._scope_frames.append(frame)

    def add_dmm_sample(self, sample: RecordedDmmSample) -> None:
        with self._lock:
            if not self.recording:
                return
            self._dmm_samples.append(sample)

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if not self.recording or self.session_id is None:
                return {"saved": False, "reason": "not recording"}
            sid = self.session_id
            started = self.started_at
            stopped = time.time()
            frames = list(self._scope_frames)
            dmms = list(self._dmm_samples)
            self.recording = False
            self.session_id = None
            self._scope_frames = []
            self._dmm_samples = []

        sdir = self.base_dir / sid
        sdir.mkdir(parents=True, exist_ok=True)

        # Save scope waveforms compactly into frames.npz
        n_frames = len(frames)
        sample_len = 1024
        ch1_mat = np.zeros((n_frames, sample_len), dtype=np.uint8)
        ch2_mat = np.zeros((n_frames, sample_len), dtype=np.uint8)
        ch1_present = np.zeros(n_frames, dtype=np.uint8)
        ch2_present = np.zeros(n_frames, dtype=np.uint8)
        frame_meta: list[dict[str, Any]] = []

        for idx, fr in enumerate(frames):
            if fr.ch1_samples:
                raw1 = np.frombuffer(fr.ch1_samples, dtype=np.uint8)
                ch1_mat[idx, : min(sample_len, len(raw1))] = raw1[:sample_len]
                ch1_present[idx] = 1
            if fr.ch2_samples:
                raw2 = np.frombuffer(fr.ch2_samples, dtype=np.uint8)
                ch2_mat[idx, : min(sample_len, len(raw2))] = raw2[:sample_len]
                ch2_present[idx] = 1
            frame_meta.append({
                "idx": idx,
                "ts": round(fr.ts - started, 4),
                "frame_id": fr.frame_id,
                "sample_rate_hz": fr.sample_rate_hz,
                "timebase_idx": fr.timebase_idx,
                "counts_per_div": fr.counts_per_div,
                "head_skip": fr.head_skip,
                "ch1_uv_per_div": fr.ch1_uv_per_div,
                "ch1_probe": fr.ch1_probe,
                "ch1_zero": fr.ch1_zero,
                "ch2_uv_per_div": fr.ch2_uv_per_div,
                "ch2_probe": fr.ch2_probe,
                "ch2_zero": fr.ch2_zero,
                "ch1_present": bool(ch1_present[idx]),
                "ch2_present": bool(ch2_present[idx]),
            })

        np.savez_compressed(
            sdir / "frames.npz",
            ch1=ch1_mat,
            ch2=ch2_mat,
            ch1_present=ch1_present,
            ch2_present=ch2_present,
        )

        # Save DMM samples to dmm.csv
        dmm_rows: list[dict[str, Any]] = []
        with (sdir / "dmm.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["rel_s", "update_count", "value", "display", "unit", "submode", "submode_name", "flags"])
            for s in dmms:
                rel_s = round(s.ts - started, 4)
                writer.writerow([rel_s, s.update_count, s.value, s.display, s.unit, s.submode, s.submode_name, s.flags])
                dmm_rows.append({
                    "ts": rel_s,
                    "update_count": s.update_count,
                    "value": s.value,
                    "display": s.display,
                    "unit": s.unit,
                    "submode": s.submode,
                    "submode_name": s.submode_name,
                    "flags": s.flags,
                })

        meta = {
            "session_id": sid,
            "started_at": started,
            "stopped_at": stopped,
            "duration_s": round(stopped - started, 3),
            "scope_frame_count": n_frames,
            "dmm_sample_count": len(dmms),
            "frames": frame_meta,
            "dmm": dmm_rows,
        }
        (sdir / "session.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return {
            "saved": True,
            "session_id": sid,
            "scope_frames": n_frames,
            "dmm_samples": len(dmms),
            "duration_s": meta["duration_s"],
        }

    def list_sessions(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not self.base_dir.exists():
            return out
        for sdir in sorted(self.base_dir.iterdir(), reverse=True):
            meta_file = sdir / "session.json"
            if not sdir.is_dir() or not meta_file.exists():
                continue
            try:
                data = json.loads(meta_file.read_text(encoding="utf-8"))
                out.append({
                    "session_id": data["session_id"],
                    "started_at": data["started_at"],
                    "duration_s": data["duration_s"],
                    "scope_frame_count": data["scope_frame_count"],
                    "dmm_sample_count": data["dmm_sample_count"],
                })
            except (OSError, KeyError, json.JSONDecodeError):
                continue
        return out

    def load_session(self, session_id: str) -> dict[str, Any]:
        meta_file = self._session_path(session_id) / "session.json"
        if not meta_file.exists():
            raise FileNotFoundError(f"session not found: {session_id}")
        return json.loads(meta_file.read_text(encoding="utf-8"))

    def load_frame(self, session_id: str, index: int) -> dict[str, Any]:
        sdir = self._session_path(session_id)
        meta = self.load_session(session_id)
        frames = meta["frames"]
        if not 0 <= index < len(frames):
            raise IndexError(f"frame index {index} out of range 0..{len(frames) - 1}")
        fmeta = frames[index]
        with np.load(sdir / "frames.npz") as npz:
            ch1 = npz["ch1"][index].tolist() if fmeta["ch1_present"] else None
            ch2 = npz["ch2"][index].tolist() if fmeta["ch2_present"] else None
        # Also locate the nearest DMM reading at or before this frame timestamp
        nearest_dmm = None
        for d in meta["dmm"]:
            if d["ts"] <= fmeta["ts"] + 0.25:
                nearest_dmm = d
            else:
                break
        return {
            "meta": fmeta,
            "ch1_counts": ch1,
            "ch2_counts": ch2,
            "dmm": nearest_dmm,
            "total_frames": len(frames),
        }

    def export_frame_csv(self, session_id: str, index: int) -> str:
        frame = self.load_frame(session_id, index)
        fm = frame["meta"]
        sr = fm["sample_rate_hz"] or 0
        ch1 = frame["ch1_counts"]
        ch2 = frame["ch2_counts"]
        n = len(ch1) if ch1 is not None else (len(ch2) if ch2 is not None else 0)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["sample_idx", "time_s", "ch1_count", "ch1_volts", "ch2_count", "ch2_volts"])
        k1 = (fm["ch1_uv_per_div"] / 1e6 / fm["counts_per_div"]) * (10.0 if fm["ch1_probe"] else 1.0) if fm["ch1_uv_per_div"] and fm["counts_per_div"] else 0.0
        k2 = (fm["ch2_uv_per_div"] / 1e6 / fm["counts_per_div"]) * (10.0 if fm["ch2_probe"] else 1.0) if fm["ch2_uv_per_div"] and fm["counts_per_div"] else 0.0
        for i in range(n):
            t = i / sr if sr > 0 else i
            c1 = ch1[i] if ch1 is not None else ""
            v1 = round((ch1[i] - fm["ch1_zero"]) * k1, 6) if ch1 is not None and k1 else ""
            c2 = ch2[i] if ch2 is not None else ""
            v2 = round((ch2[i] - fm["ch2_zero"]) * k2, 6) if ch2 is not None and k2 else ""
            w.writerow([i, f"{t:.9g}", c1, v1, c2, v2])
        return buf.getvalue()

    def npz_path(self, session_id: str) -> Path:
        p = self._session_path(session_id) / "frames.npz"
        if not p.exists():
            raise FileNotFoundError(f"frames.npz not found for session {session_id}")
        return p

    def dmm_csv_path(self, session_id: str) -> Path:
        p = self._session_path(session_id) / "dmm.csv"
        if not p.exists():
            raise FileNotFoundError(f"dmm.csv not found for session {session_id}")
        return p

    def _session_path(self, session_id: str) -> Path:
        # Guard against path traversal
        if "/" in session_id or "\\" in session_id or ".." in session_id:
            raise ValueError(f"invalid session id: {session_id!r}")
        return self.base_dir / session_id
