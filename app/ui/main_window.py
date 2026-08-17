"""Main recorder window."""

from __future__ import annotations

from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from app.recorder.commands import RecordConfig
from app.recorder.devices import list_microphones
from app.recorder.ffmpeg_recorder import FFmpegRecorder, RecorderError
from app.recorder.hotkeys import HotkeyListener
from app.recorder.loopback import default_input_name, default_output_name, list_output_devices
from app.ui.overlay import RecordingOverlay
from app.ui.preview import PreviewWindow
from app.ui.region_picker import RegionPicker
from app.util.paths import default_output_dir, find_ffmpeg, missing_tools
from app.util.win32 import detach_from_owner, exclude_from_capture


class MainWindow(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Screen Recorder Pro")
        self.geometry("560x760")
        self.minsize(520, 680)

        self._recorder = FFmpegRecorder()
        self._overlay: RecordingOverlay | None = None
        self._region: tuple[int, int, int, int] | None = None
        self._hotkeys = HotkeyListener(
            on_toggle=lambda: self.after(0, self._hotkey_toggle),
            on_pause=lambda: self.after(0, self._hotkey_pause),
        )

        self._build()
        self._refresh_devices()
        self._hotkeys.start()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._exclude_self)

    def _build(self) -> None:
        pad = {"padx": 20, "pady": 6}

        ctk.CTkLabel(self, text="Screen Recorder Pro", font=ctk.CTkFont(size=22, weight="bold")).pack(
            pady=(18, 4)
        )
        ctk.CTkLabel(
            self,
            text="Ctrl+Shift+R start/stop  ·  Ctrl+Shift+P pause",
            text_color="#9ca3af",
        ).pack()

        self._mode = ctk.StringVar(value="Full screen")
        mode_row = ctk.CTkFrame(self, fg_color="transparent")
        mode_row.pack(fill="x", **pad)
        ctk.CTkLabel(mode_row, text="Capture").pack(side="left")
        ctk.CTkSegmentedButton(
            mode_row,
            values=["Full screen", "Region"],
            variable=self._mode,
        ).pack(side="right")

        self._quality = ctk.StringVar(value="1080p")
        q_row = ctk.CTkFrame(self, fg_color="transparent")
        q_row.pack(fill="x", **pad)
        ctk.CTkLabel(q_row, text="Quality").pack(side="left")
        ctk.CTkSegmentedButton(q_row, values=["1080p", "720p"], variable=self._quality).pack(
            side="right"
        )

        self._opacity = ctk.DoubleVar(value=1.0)
        op_row = ctk.CTkFrame(self, fg_color="transparent")
        op_row.pack(fill="x", **pad)
        ctk.CTkLabel(op_row, text="Window opacity").pack(side="left")
        self._opacity_lbl = ctk.CTkLabel(op_row, text="100%", width=48)
        self._opacity_lbl.pack(side="right")
        ctk.CTkSlider(
            self,
            from_=0.35,
            to=1.0,
            variable=self._opacity,
            command=self._on_opacity,
        ).pack(fill="x", padx=20, pady=(0, 6))

        self._mic_on = ctk.BooleanVar(value=True)
        self._sys_on = ctk.BooleanVar(value=True)
        self._anc_on = ctk.BooleanVar(value=True)
        audio = ctk.CTkFrame(self)
        audio.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(audio, text="Audio", font=ctk.CTkFont(weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 4)
        )
        ctk.CTkCheckBox(audio, text="Microphone", variable=self._mic_on).pack(anchor="w", padx=12)
        self._mic_menu = ctk.CTkComboBox(audio, values=["(none)"], width=400)
        self._mic_menu.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkCheckBox(audio, text="System audio", variable=self._sys_on).pack(anchor="w", padx=12)
        self._sys_menu = ctk.CTkComboBox(audio, values=["(none)"], width=400)
        self._sys_menu.set("(none)")
        self._sys_menu.pack(fill="x", padx=12, pady=(0, 8))
        ctk.CTkCheckBox(
            audio, text="Noise cancellation (mic)", variable=self._anc_on
        ).pack(anchor="w", padx=12, pady=(0, 4))
        ctk.CTkButton(audio, text="Refresh devices", command=self._refresh_devices, width=140).pack(
            anchor="w", padx=12, pady=(0, 12)
        )

        out = ctk.CTkFrame(self)
        out.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(out, text="Output folder").pack(anchor="w", padx=12, pady=(10, 4))
        folder_row = ctk.CTkFrame(out, fg_color="transparent")
        folder_row.pack(fill="x", padx=12, pady=(0, 12))
        self._out_dir = ctk.StringVar(value=str(default_output_dir()))
        ctk.CTkEntry(folder_row, textvariable=self._out_dir).pack(
            side="left", fill="x", expand=True, padx=(0, 8)
        )
        ctk.CTkButton(folder_row, text="Browse", width=80, command=self._browse).pack(side="right")

        self._record_btn = ctk.CTkButton(
            self,
            text="Record",
            height=44,
            fg_color="#b91c1c",
            hover_color="#991b1b",
            font=ctk.CTkFont(size=16, weight="bold"),
            command=self._toggle_record,
        )
        self._record_btn.pack(fill="x", padx=20, pady=12)

        self._status = ctk.CTkTextbox(self, height=120)
        self._status.pack(fill="both", expand=True, padx=20, pady=(0, 16))
        missing = missing_tools()
        if missing:
            self._log(
                "Missing: "
                + ", ".join(missing)
                + ". Run: python scripts/download_ffmpeg.py"
            )
        else:
            self._log("Ready.")

    def _on_opacity(self, _value: float | None = None) -> None:
        alpha = float(self._opacity.get())
        self.attributes("-alpha", alpha)
        self._opacity_lbl.configure(text=f"{int(round(alpha * 100))}%")
        if self._overlay is not None:
            self._overlay.set_opacity(alpha)

    def _exclude_self(self) -> None:
        exclude_from_capture(self)

    def _log(self, message: str) -> None:
        self._status.insert("end", message.rstrip() + "\n")
        self._status.see("end")

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self._out_dir.get())
        if chosen:
            self._out_dir.set(chosen)

    def _refresh_devices(self) -> None:
        try:
            names = list_microphones(find_ffmpeg())
        except Exception as exc:
            self._log(f"Device list failed: {exc}")
            names = []
        mic_values = names or ["(none)"]
        self._mic_menu.configure(values=mic_values)
        preferred_mic = default_input_name()
        if preferred_mic and preferred_mic in mic_values:
            self._mic_menu.set(preferred_mic)
        else:
            self._mic_menu.set(mic_values[0])
        outputs = list_output_devices()
        sys_values = outputs or ["(none)"]
        self._sys_menu.configure(values=sys_values)
        preferred = default_output_name()
        self._sys_menu.set(preferred if preferred in sys_values else sys_values[0])
        self._log(f"Mics: {len(names)}  ·  playback devices: {len(outputs)}")
        if not names:
            self._log("No mic found. Windows Settings → Privacy → Microphone: allow desktop apps.")

    def _hotkey_toggle(self) -> None:
        self._toggle_record()

    def _hotkey_pause(self) -> None:
        if self._recorder.state in ("recording", "paused"):
            self._pause_or_resume()

    def _toggle_record(self) -> None:
        if self._recorder.state == "idle":
            if self._mode.get() == "Region" and self._region is None:
                RegionPicker(self, self._on_region_picked)
                return
            self._begin()
            return
        self._stop()

    def _on_region_picked(self, region: tuple[int, int, int, int] | None) -> None:
        if region is None:
            self._log("Region cancelled.")
            return
        self._region = region
        self._log(f"Region {region[2]}x{region[3]} at {region[0]},{region[1]}")
        self._begin()

    def _config(self) -> RecordConfig:
        mic = None
        if self._mic_on.get():
            choice = self._mic_menu.get()
            if choice and choice != "(none)":
                mic = choice
        sys_dev = None
        if self._sys_on.get():
            label = self._sys_menu.get()
            if label and label != "(none)":
                sys_dev = label
        region = self._region if self._mode.get() == "Region" else None
        return RecordConfig(
            fps=30,
            quality=self._quality.get(),
            region=region,
            mic_device=mic,
            system_audio_device=sys_dev,
            noise_cancel=self._anc_on.get(),
        )

    def _begin(self) -> None:
        try:
            self._recorder.start(self._config(), Path(self._out_dir.get()))
        except RecorderError as exc:
            self._log(str(exc))
            self._region = None
            return
        self._record_btn.configure(text="Stop")
        self._overlay = RecordingOverlay(self, self._recorder, self._pause_or_resume, self._stop)
        self.update_idletasks()
        self._overlay.update()
        detach_from_owner(self._overlay)
        exclude_from_capture(self._overlay)
        self._overlay.attributes("-topmost", True)
        self._overlay.set_opacity(float(self._opacity.get()))
        self._overlay.lift()
        exclude_from_capture(self)
        self._log("Recording…")
        self.iconify()

    def _pause_or_resume(self) -> None:
        try:
            if self._recorder.state == "recording":
                self._recorder.pause()
                self._log("Paused.")
            elif self._recorder.state == "paused":
                self._recorder.resume()
                self._log("Resumed.")
        except RecorderError as exc:
            self._log(str(exc))
        if self._overlay is not None:
            self._overlay.refresh_pause_label()

    def _stop(self) -> None:
        if self._recorder.state == "idle":
            return
        try:
            path = self._recorder.stop()
        except RecorderError as exc:
            self._log(str(exc))
            path = None
        if self._overlay is not None:
            self._overlay.destroy()
            self._overlay = None
        self.deiconify()
        self.lift()
        self.after(100, self._exclude_self)
        self._record_btn.configure(text="Record")
        self._region = None
        if path is not None:
            self._log(f"Saved {path}")
            PreviewWindow(self, path)

    def _on_close(self) -> None:
        try:
            self._hotkeys.stop()
        except Exception:
            pass
        if self._recorder.state != "idle":
            try:
                self._recorder.stop()
            except RecorderError:
                pass
        self.destroy()
