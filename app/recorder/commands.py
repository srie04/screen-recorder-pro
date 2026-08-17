"""Pure FFmpeg argv builders — no process I/O. Safe to unit test."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RecordConfig:
    fps: int = 30
    quality: str = "1080p"
    region: tuple[int, int, int, int] | None = None
    mic_device: str | None = None
    system_audio_device: str | None = None
    noise_cancel: bool = True
    draw_mouse: bool = True
    video_codec: str = "h264_mf"


NOISE_CANCEL_FILTER = "highpass=f=80,afftdn=nr=15:nf=-25:tn=1"


def even(n: int) -> int:
    if n < 2:
        return 2
    return n if n % 2 == 0 else n - 1


def normalize_region(x: int, y: int, w: int, h: int) -> tuple[int, int, int, int]:
    return x, y, even(w), even(h)


def video_filter(quality: str) -> str:
    if quality == "720p":
        return "scale=-2:720"
    return "scale=trunc(iw/2)*2:trunc(ih/2)*2"


def ddagrab_source(cfg: RecordConfig) -> str:
    """Desktop Duplication source. Honors WDA_EXCLUDEFROMCAPTURE (app window omitted)."""
    parts = [
        f"framerate={cfg.fps}",
        f"draw_mouse={'1' if cfg.draw_mouse else '0'}",
        "output_fmt=bgra",
    ]
    if cfg.region is not None:
        x, y, w, h = normalize_region(*cfg.region)
        parts += [f"offset_x={x}", f"offset_y={y}", f"video_size={w}x{h}"]
    return "ddagrab=" + ":".join(parts) + ",hwdownload,format=bgra"


def build_record_command(
    ffmpeg: Path, output: Path, cfg: RecordConfig, *, backend: str = "dda"
) -> list[str]:
    """Screen only. Mic and system audio are captured via WASAPI and muxed later."""
    cmd: list[str] = [str(ffmpeg), "-y"]
    if backend == "gdi":
        cmd += [
            "-f",
            "gdigrab",
            "-framerate",
            str(cfg.fps),
            "-draw_mouse",
            "1" if cfg.draw_mouse else "0",
        ]
        if cfg.region is not None:
            x, y, w, h = normalize_region(*cfg.region)
            cmd += ["-offset_x", str(x), "-offset_y", str(y), "-video_size", f"{w}x{h}"]
        cmd += ["-i", "desktop"]
    else:
        cmd += ["-f", "lavfi", "-i", ddagrab_source(cfg)]
    cmd += ["-an", "-vf", video_filter(cfg.quality), "-c:v", cfg.video_codec]
    if cfg.video_codec == "h264_mf":
        bitrate = "5000k" if cfg.quality == "720p" else "8000k"
        cmd += ["-pix_fmt", "nv12", "-b:v", bitrate]
    else:
        cmd += ["-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "23"]
    cmd += [str(output)]
    return cmd


def build_mux_audio_command(
    ffmpeg: Path,
    video: Path,
    output: Path,
    *,
    mic_wav: Path | None = None,
    sys_wav: Path | None = None,
    noise_cancel: bool = False,
) -> list[str]:
    if mic_wav is None and sys_wav is None:
        raise ValueError("Need mic_wav and/or sys_wav")
    cmd: list[str] = [str(ffmpeg), "-y", "-i", str(video)]
    mic_idx: int | None = None
    sys_idx: int | None = None
    next_idx = 1
    if mic_wav is not None:
        cmd += ["-i", str(mic_wav)]
        mic_idx = next_idx
        next_idx += 1
    if sys_wav is not None:
        cmd += ["-i", str(sys_wav)]
        sys_idx = next_idx
    if mic_idx is not None and sys_idx is not None:
        if noise_cancel:
            graph = (
                f"[{mic_idx}:a]{NOISE_CANCEL_FILTER}[m];"
                f"[m][{sys_idx}:a]amix=inputs=2:duration=shortest:dropout_transition=0[a]"
            )
        else:
            graph = (
                f"[{mic_idx}:a][{sys_idx}:a]amix=inputs=2:duration=shortest:dropout_transition=0[a]"
            )
        cmd += ["-filter_complex", graph, "-map", "0:v", "-map", "[a]"]
    elif mic_idx is not None:
        if noise_cancel:
            cmd += [
                "-filter_complex",
                f"[{mic_idx}:a]{NOISE_CANCEL_FILTER}[a]",
                "-map",
                "0:v",
                "-map",
                "[a]",
            ]
        else:
            cmd += ["-map", "0:v", "-map", f"{mic_idx}:a"]
    else:
        cmd += ["-map", "0:v", "-map", f"{sys_idx}:a"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(output)]
    return cmd


def build_mux_loopback_command(
    ffmpeg: Path,
    video: Path,
    wav: Path,
    output: Path,
    mix_mic: bool = False,
) -> list[str]:
    del mix_mic
    return build_mux_audio_command(
        ffmpeg, video, output, sys_wav=wav, noise_cancel=False
    )


def build_concat_command(ffmpeg: Path, list_file: Path, output: Path) -> list[str]:
    return [
        str(ffmpeg),
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_file),
        "-c",
        "copy",
        str(output),
    ]


def concat_list_contents(parts: list[Path]) -> str:
    lines = [f"file '{part.as_posix()}'" for part in parts]
    return "\n".join(lines) + "\n"


def write_concat_list(list_file: Path, parts: list[Path]) -> None:
    list_file.write_text(concat_list_contents(parts), encoding="utf-8")


def build_trim_command(
    ffmpeg: Path,
    src: Path,
    dst: Path,
    start: float,
    end: float,
) -> list[str]:
    return [
        str(ffmpeg),
        "-y",
        "-ss",
        f"{start:.3f}",
        "-to",
        f"{end:.3f}",
        "-i",
        str(src),
        "-c",
        "copy",
        str(dst),
    ]


def build_duration_command(ffprobe: Path, src: Path) -> list[str]:
    return [
        str(ffprobe),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "csv=p=0",
        str(src),
    ]


def build_play_command(
    ffplay: Path,
    src: Path,
    start: float | None = None,
    duration: float | None = None,
) -> list[str]:
    cmd = [str(ffplay), "-autoexit", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    if duration is not None:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += [str(src)]
    return cmd
