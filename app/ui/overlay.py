"""Always-on-top recording HUD: timer, pause, stop."""

from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from app.recorder.ffmpeg_recorder import FFmpegRecorder


def _fmt(seconds: float) -> str:
    total = int(seconds)
    m, s = divmod(total, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


class RecordingOverlay(ctk.CTkToplevel):
    def __init__(
        self,
        master: ctk.CTk,
        recorder: FFmpegRecorder,
        on_pause: Callable[[], None],
        on_stop: Callable[[], None],
    ) -> None:
        super().__init__(master)
        self._recorder = recorder
        self._on_pause = on_pause
        self._on_stop = on_stop
        self.title("Recording")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.protocol("WM_DELETE_WINDOW", self._on_stop)
        self.geometry("320x88+40+40")

        bar = ctk.CTkFrame(self, fg_color="#1a1a1a")
        bar.pack(fill="both", expand=True, padx=8, pady=8)

        self._dot = ctk.CTkLabel(bar, text="●", text_color="#ef4444", font=ctk.CTkFont(size=18))
        self._dot.pack(side="left", padx=(8, 4))
        self._timer = ctk.CTkLabel(bar, text="00:00", font=ctk.CTkFont(size=18, weight="bold"))
        self._timer.pack(side="left", padx=4)
        self._pause_btn = ctk.CTkButton(bar, text="Pause", width=72, command=self._on_pause)
        self._pause_btn.pack(side="left", padx=6)
        ctk.CTkButton(
            bar, text="Stop", width=72, fg_color="#b91c1c", hover_color="#991b1b", command=self._on_stop
        ).pack(side="left", padx=4)

        self._tick()

    def set_opacity(self, alpha: float) -> None:
        self.attributes("-alpha", max(0.3, min(1.0, alpha)))

    def refresh_pause_label(self) -> None:
        if self._recorder.state == "paused":
            self._pause_btn.configure(text="Resume")
            self._dot.configure(text_color="#eab308")
        else:
            self._pause_btn.configure(text="Pause")
            self._dot.configure(text_color="#ef4444")

    def _tick(self) -> None:
        if not self.winfo_exists():
            return
        self._timer.configure(text=_fmt(self._recorder.elapsed_seconds))
        self.refresh_pause_label()
        self.after(200, self._tick)
