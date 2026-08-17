"""Post-record preview: play via ffplay, trim via ffmpeg stream copy."""

from __future__ import annotations

import subprocess
from pathlib import Path

import customtkinter as ctk

from app.recorder.commands import build_duration_command, build_play_command, build_trim_command
from app.util.paths import find_ffmpeg, find_ffplay, find_ffprobe
from app.util.win32 import CREATE_NO_WINDOW, exclude_from_capture


def probe_duration(src: Path) -> float:
    ffprobe = find_ffprobe()
    if ffprobe is None:
        return 0.0
    proc = subprocess.run(
        build_duration_command(ffprobe, src),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        timeout=30,
    )
    try:
        return max(float((proc.stdout or "0").strip() or 0.0), 0.0)
    except ValueError:
        return 0.0


class PreviewWindow(ctk.CTkToplevel):
    def __init__(self, master: ctk.CTk, video: Path) -> None:
        super().__init__(master)
        self._video = video
        self._duration = probe_duration(video)
        self.title(f"Preview — {video.name}")
        self.geometry("520x280")
        self.attributes("-topmost", True)
        self.after(100, lambda: exclude_from_capture(self))

        ctk.CTkLabel(self, text=str(video), wraplength=480, justify="left").pack(
            padx=16, pady=(16, 8), anchor="w"
        )
        ctk.CTkLabel(
            self,
            text=f"Duration: {self._duration:.1f}s",
            text_color="#9ca3af",
        ).pack(padx=16, anchor="w")

        self._start = ctk.DoubleVar(value=0.0)
        self._end = ctk.DoubleVar(value=self._duration or 1.0)
        max_v = max(self._duration, 1.0)

        ctk.CTkLabel(self, text="Trim start (s)").pack(padx=16, pady=(12, 0), anchor="w")
        ctk.CTkSlider(self, from_=0, to=max_v, variable=self._start, command=self._sync).pack(
            fill="x", padx=16
        )
        self._start_lbl = ctk.CTkLabel(self, text="0.0")
        self._start_lbl.pack(padx=16, anchor="w")

        ctk.CTkLabel(self, text="Trim end (s)").pack(padx=16, pady=(8, 0), anchor="w")
        ctk.CTkSlider(self, from_=0, to=max_v, variable=self._end, command=self._sync).pack(
            fill="x", padx=16
        )
        self._end_lbl = ctk.CTkLabel(self, text=f"{max_v:.1f}")
        self._end_lbl.pack(padx=16, anchor="w")

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=16)
        ctk.CTkButton(row, text="Play", command=self._play).pack(side="left", padx=(0, 8))
        ctk.CTkButton(row, text="Save trimmed copy", command=self._trim).pack(side="left")

        self._status = ctk.CTkLabel(self, text="", text_color="#9ca3af")
        self._status.pack(padx=16, pady=(0, 12), anchor="w")
        self._sync()

    def _sync(self, _value: float | None = None) -> None:
        start = float(self._start.get())
        end = float(self._end.get())
        if end < start:
            self._end.set(start)
            end = start
        self._start_lbl.configure(text=f"{start:.1f}s")
        self._end_lbl.configure(text=f"{end:.1f}s")

    def _play(self) -> None:
        ffplay = find_ffplay()
        if ffplay is None:
            self._status.configure(text="ffplay.exe not found")
            return
        start = float(self._start.get())
        end = float(self._end.get())
        dur = max(end - start, 0.1)
        cmd = build_play_command(ffplay, self._video, start=start, duration=dur)
        subprocess.Popen(cmd, creationflags=CREATE_NO_WINDOW)

    def _trim(self) -> None:
        ffmpeg = find_ffmpeg()
        if ffmpeg is None:
            self._status.configure(text="ffmpeg.exe not found")
            return
        start = float(self._start.get())
        end = float(self._end.get())
        if end <= start:
            self._status.configure(text="End must be after start")
            return
        dst = self._video.with_name(self._video.stem + "_trim.mp4")
        cmd = build_trim_command(ffmpeg, self._video, dst, start, end)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=120,
        )
        if proc.returncode != 0 or not dst.is_file():
            self._status.configure(text=(proc.stderr or "Trim failed")[-400:])
            return
        self._status.configure(text=f"Saved {dst}")
