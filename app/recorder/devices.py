"""Enumerate Windows mic and playback devices (WASAPI + FFmpeg dshow fallback)."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from app.recorder.loopback import default_input_name, list_input_devices
from app.util.win32 import CREATE_NO_WINDOW

_AUDIO_HEADER = re.compile(r"DirectShow audio devices", re.IGNORECASE)
_DEVICE_LINE = re.compile(r'"([^"]+)"')
_ALT_NAME = re.compile(r"Alternative name", re.IGNORECASE)
_FFMPEG9_AUDIO = re.compile(r'"([^"]+)"\s*\(audio\)', re.IGNORECASE)

SYSTEM_HINTS = (
    "stereo mix",
    "loopback",
    "what u hear",
    "wave out mix",
    "cable output",
    "vb-audio",
)
MIC_HINTS = ("microphone", "mic ", "headset", "array", "input", "webcam")


def parse_dshow_audio_devices(stderr_text: str) -> list[str]:
    names: list[str] = []
    for raw in stderr_text.splitlines():
        if _ALT_NAME.search(raw):
            continue
        match = _FFMPEG9_AUDIO.search(raw)
        if match:
            name = match.group(1)
            if not name.startswith("@device"):
                names.append(name)
    if names:
        return names
    in_audio = False
    for raw in stderr_text.splitlines():
        if _AUDIO_HEADER.search(raw):
            in_audio = True
            continue
        if in_audio and "DirectShow video devices" in raw:
            break
        if not in_audio:
            continue
        if _ALT_NAME.search(raw):
            continue
        match = _DEVICE_LINE.search(raw.split("]", 1)[-1] if "]" in raw else raw)
        if match:
            name = match.group(1)
            if name.startswith("@device"):
                continue
            names.append(name)
    return names


def looks_like_system_audio(name: str) -> bool:
    lower = name.lower()
    return any(hint in lower for hint in SYSTEM_HINTS)


def looks_like_mic(name: str) -> bool:
    lower = name.lower()
    if looks_like_system_audio(name):
        return False
    return any(hint in lower for hint in MIC_HINTS)


def list_dshow_audio_devices(ffmpeg: Path) -> list[str]:
    proc = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-list_devices",
            "true",
            "-f",
            "dshow",
            "-i",
            "dummy",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        timeout=20,
    )
    return parse_dshow_audio_devices((proc.stderr or "") + "\n" + (proc.stdout or ""))


def classify_mics(names: list[str]) -> list[str]:
    mics = [n for n in names if looks_like_mic(n)]
    if mics:
        return mics
    return [n for n in names if not looks_like_system_audio(n)]


def _merge_unique(first: list[str], extra: list[str]) -> list[str]:
    seen = {n.casefold() for n in first}
    out = list(first)
    for name in extra:
        key = name.casefold()
        if key not in seen:
            seen.add(key)
            out.append(name)
    return out


def list_microphones(ffmpeg: Path | None) -> list[str]:
    names = list_input_devices()
    if ffmpeg is not None:
        try:
            dshow = classify_mics(list_dshow_audio_devices(ffmpeg))
        except Exception:
            dshow = []
        names = _merge_unique(names, dshow)
    preferred = default_input_name()
    if preferred:
        names = _merge_unique([preferred], names)
    return names
