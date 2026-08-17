"""FFmpeg process lifecycle: start, pause (segment), resume, stop, concat."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from app.recorder.commands import (
    RecordConfig,
    build_concat_command,
    build_mux_audio_command,
    build_record_command,
    write_concat_list,
)
from app.recorder.loopback import LoopbackError, LoopbackRecorder
from app.util.paths import find_ffmpeg
from app.util.win32 import CREATE_NO_WINDOW

State = str  # idle | recording | paused


class RecorderError(RuntimeError):
    pass


class FFmpegRecorder:
    def __init__(self) -> None:
        self.state: State = "idle"
        self._proc: subprocess.Popen[bytes] | None = None
        self._stderr: list[str] = []
        self._drain_thread: threading.Thread | None = None
        self._cfg: RecordConfig | None = None
        self._output_dir: Path | None = None
        self._session_dir: Path | None = None
        self._parts: list[Path] = []
        self._part_index = 0
        self._elapsed_frozen = 0.0
        self._segment_started_at: float | None = None
        self.final_path: Path | None = None
        self._loopback = LoopbackRecorder()
        self._mic_capture = LoopbackRecorder()
        self._wav_path: Path | None = None
        self._mic_wav_path: Path | None = None

    @property
    def elapsed_seconds(self) -> float:
        running = 0.0
        if self.state == "recording" and self._segment_started_at is not None:
            running = time.monotonic() - self._segment_started_at
        return self._elapsed_frozen + running

    def start(self, cfg: RecordConfig, output_dir: Path) -> None:
        if self.state != "idle":
            raise RecorderError(f"Cannot start from state {self.state}")
        ffmpeg = _require_ffmpeg()
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._cfg = cfg
        self._output_dir = output_dir
        self._session_dir = output_dir / f".tmp_{stamp}"
        self._session_dir.mkdir(parents=True, exist_ok=True)
        self._parts = []
        self._part_index = 0
        self._elapsed_frozen = 0.0
        self.final_path = output_dir / f"ScreenRecording_{stamp}.mp4"
        self._start_segment(ffmpeg)
        self.state = "recording"

    def pause(self) -> None:
        if self.state != "recording":
            raise RecorderError("Nothing to pause")
        self._stop_segment()
        self.state = "paused"

    def resume(self) -> None:
        if self.state != "paused":
            raise RecorderError("Not paused")
        self._start_segment(_require_ffmpeg())
        self.state = "recording"

    def stop(self) -> Path:
        if self.state == "idle":
            raise RecorderError("Not recording")
        if self.state == "recording":
            self._stop_segment()
        self.state = "idle"
        assert self.final_path is not None
        usable = [p for p in self._parts if p.is_file() and p.stat().st_size > 0]
        if not usable:
            self._cleanup_session()
            raise RecorderError("No video written. Check audio devices and FFmpeg.")
        if len(usable) == 1:
            shutil.move(str(usable[0]), str(self.final_path))
        else:
            self._concat(usable, self.final_path)
        self._cleanup_session()
        return self.final_path

    def last_stderr(self, limit: int = 20) -> str:
        return "".join(self._stderr[-limit:])

    def _start_segment(self, ffmpeg: Path) -> None:
        assert self._cfg is not None and self._session_dir is not None
        self._part_index += 1
        part = self._session_dir / f"part_{self._part_index:03d}.mp4"
        if not self._spawn_ffmpeg(ffmpeg, part, "dda"):
            self._abort_ffmpeg()
            if self._drain_thread is not None:
                self._drain_thread.join(timeout=2)
                self._drain_thread = None
            if not self._spawn_ffmpeg(ffmpeg, part, "gdi"):
                err = self.last_stderr() or "FFmpeg failed to start capture"
                self._abort_ffmpeg()
                raise RecorderError(err)
        self._wav_path = None
        self._mic_wav_path = None
        if self._cfg.mic_device:
            mic_wav = self._session_dir / f"part_{self._part_index:03d}_mic.wav"
            try:
                self._mic_capture.start(
                    mic_wav, self._cfg.mic_device, loopback=False
                )
                self._mic_wav_path = mic_wav
            except LoopbackError as exc:
                self._abort_ffmpeg()
                raise RecorderError(f"Microphone failed: {exc}") from exc
        if self._cfg.system_audio_device:
            wav = self._session_dir / f"part_{self._part_index:03d}.wav"
            try:
                self._loopback.start(wav, self._cfg.system_audio_device, loopback=True)
                self._wav_path = wav
            except LoopbackError as exc:
                self._mic_capture.stop()
                self._abort_ffmpeg()
                raise RecorderError(f"System audio failed: {exc}") from exc
        self._parts.append(part)
        self._segment_started_at = time.monotonic()

    def _spawn_ffmpeg(self, ffmpeg: Path, part: Path, backend: str) -> bool:
        assert self._cfg is not None
        cmd = build_record_command(ffmpeg, part, self._cfg, backend=backend)
        self._stderr = []
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=CREATE_NO_WINDOW,
        )
        self._drain_thread = threading.Thread(target=self._drain_stderr, daemon=True)
        self._drain_thread.start()
        time.sleep(0.4)
        return self._proc.poll() is None

    def _abort_ffmpeg(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            proc.kill()
            proc.wait(timeout=5)
        except Exception:
            pass

    def _stop_segment(self) -> None:
        proc = self._proc
        self._proc = None
        if self._segment_started_at is not None:
            self._elapsed_frozen += time.monotonic() - self._segment_started_at
            self._segment_started_at = None
        if proc is not None:
            try:
                if proc.poll() is None and proc.stdin:
                    proc.stdin.write(b"q")
                    proc.stdin.flush()
            except OSError:
                pass
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        self._loopback.stop()
        self._mic_capture.stop()
        if self._drain_thread is not None:
            self._drain_thread.join(timeout=2)
            self._drain_thread = None
        if proc is not None and proc.returncode not in (0, None) and proc.returncode != 255:
            if not self._parts or not self._parts[-1].is_file():
                raise RecorderError(self.last_stderr() or f"FFmpeg exit {proc.returncode}")
        self._mux_audio_if_needed()

    def _mux_audio_if_needed(self) -> None:
        if not self._parts:
            return
        mic_wav = self._mic_wav_path
        sys_wav = self._wav_path
        self._mic_wav_path = None
        self._wav_path = None
        usable_mic = (
            mic_wav
            if mic_wav is not None and mic_wav.is_file() and mic_wav.stat().st_size >= 64
            else None
        )
        usable_sys = (
            sys_wav
            if sys_wav is not None and sys_wav.is_file() and sys_wav.stat().st_size >= 64
            else None
        )
        if usable_mic is None and usable_sys is None:
            return
        assert self._cfg is not None
        video = self._parts[-1]
        mixed = video.with_name(video.stem + "_mix.mp4")
        cmd = build_mux_audio_command(
            _require_ffmpeg(),
            video,
            mixed,
            mic_wav=usable_mic,
            sys_wav=usable_sys,
            noise_cancel=bool(self._cfg.noise_cancel and usable_mic is not None),
        )
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=120,
        )
        if proc.returncode == 0 and mixed.is_file() and mixed.stat().st_size > 0:
            video.unlink(missing_ok=True)
            mixed.rename(video)

    def _concat(self, parts: list[Path], dest: Path) -> None:
        assert self._session_dir is not None
        list_file = self._session_dir / "concat.txt"
        write_concat_list(list_file, parts)
        cmd = build_concat_command(_require_ffmpeg(), list_file, dest)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=120,
        )
        if proc.returncode != 0 or not dest.is_file():
            raise RecorderError(proc.stderr[-1500:] if proc.stderr else "Concat failed")

    def _drain_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        while True:
            chunk = proc.stderr.readline()
            if not chunk:
                break
            line = chunk.decode("utf-8", errors="replace")
            self._stderr.append(line)
            if len(self._stderr) > 300:
                self._stderr = self._stderr[-150:]

    def _cleanup_session(self) -> None:
        self._loopback.stop()
        self._mic_capture.stop()
        if self._session_dir and self._session_dir.is_dir():
            shutil.rmtree(self._session_dir, ignore_errors=True)
        self._session_dir = None
        self._parts = []
        self._cfg = None
        self._wav_path = None
        self._mic_wav_path = None


def _require_ffmpeg() -> Path:
    path = find_ffmpeg()
    if path is None:
        raise RecorderError(
            "ffmpeg.exe not found. Run python scripts/download_ffmpeg.py"
        )
    return path
