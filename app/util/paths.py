"""Resolve ffmpeg / ffprobe / ffplay for dev and PyInstaller builds."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

_VENDOR_NAMES = ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe")


def project_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


def vendor_ffmpeg_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = Path(sys._MEIPASS) / "ffmpeg"
        if bundled.is_dir():
            return bundled
    return project_root() / "vendor" / "ffmpeg"


def _candidate_dirs() -> list[Path]:
    dirs: list[Path] = [vendor_ffmpeg_dir(), vendor_ffmpeg_dir() / "bin"]
    env = os.environ.get("SCREEN_RECORDER_FFMPEG")
    if env:
        p = Path(env)
        dirs.insert(0, p.parent if p.is_file() else p)
    return dirs


def find_tool(name: str) -> Path | None:
    exe = name if name.endswith(".exe") else f"{name}.exe"
    for folder in _candidate_dirs():
        candidate = folder / exe
        if candidate.is_file():
            return candidate
    found = shutil.which(name) or shutil.which(exe)
    return Path(found) if found else None


def find_ffmpeg() -> Path | None:
    return find_tool("ffmpeg")


def find_ffprobe() -> Path | None:
    return find_tool("ffprobe")


def find_ffplay() -> Path | None:
    return find_tool("ffplay")


def default_output_dir() -> Path:
    videos = Path.home() / "Videos" / "ScreenRecorderPro"
    videos.mkdir(parents=True, exist_ok=True)
    return videos


def missing_tools() -> list[str]:
    missing: list[str] = []
    for name in _VENDOR_NAMES:
        if find_tool(name) is None:
            missing.append(name)
    return missing
