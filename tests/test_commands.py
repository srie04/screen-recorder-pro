from pathlib import Path

from app.recorder.commands import (
    RecordConfig,
    build_concat_command,
    build_duration_command,
    build_mux_audio_command,
    build_mux_loopback_command,
    build_play_command,
    build_record_command,
    build_trim_command,
    concat_list_contents,
    even,
    normalize_region,
    video_filter,
    NOISE_CANCEL_FILTER,
)
from app.recorder.devices import classify_mics, parse_dshow_audio_devices

FFMPEG = Path("C:/tools/ffmpeg.exe")
FFPROBE = Path("C:/tools/ffprobe.exe")
FFPLAY = Path("C:/tools/ffplay.exe")
OUT = Path("C:/out/clip.mp4")
WAV = Path("C:/tmp/part.wav")


def test_even_rounds_down_to_even() -> None:
    assert even(0) == 2
    assert even(1) == 2
    assert even(1920) == 1920
    assert even(1081) == 1080


def test_normalize_region_even_size() -> None:
    assert normalize_region(10, 20, 333, 111) == (10, 20, 332, 110)


def test_video_filter_quality() -> None:
    assert video_filter("720p") == "scale=-2:720"
    assert "trunc(iw/2)" in video_filter("1080p")


def test_fullscreen_command_uses_ddagrab() -> None:
    cmd = build_record_command(FFMPEG, OUT, RecordConfig())
    assert cmd[0] == str(FFMPEG)
    assert "-f" in cmd and "lavfi" in cmd
    src = cmd[cmd.index("-i") + 1]
    assert src.startswith("ddagrab=")
    assert "hwdownload" in src
    assert "gdigrab" not in cmd
    assert "-an" in cmd
    assert "-c:v" in cmd and "h264_mf" in cmd
    assert str(OUT) == cmd[-1]


def test_region_command_includes_offset_and_even_size() -> None:
    cfg = RecordConfig(region=(100, 50, 641, 481))
    cmd = build_record_command(FFMPEG, OUT, cfg)
    src = cmd[cmd.index("-i") + 1]
    assert "offset_x=100" in src
    assert "offset_y=50" in src
    assert "video_size=640x480" in src


def test_gdi_fallback_command() -> None:
    cmd = build_record_command(FFMPEG, OUT, RecordConfig(), backend="gdi")
    assert "gdigrab" in cmd
    assert cmd[cmd.index("-i") + 1] == "desktop"


def test_mic_stays_out_of_ffmpeg_record_command() -> None:
    cfg = RecordConfig(mic_device="Microphone (Realtek)")
    cmd = build_record_command(FFMPEG, OUT, cfg)
    assert "dshow" not in cmd
    assert "-an" in cmd
    assert "aac" not in cmd


def test_system_audio_not_in_ffmpeg_record_command() -> None:
    cfg = RecordConfig(system_audio_device="Speakers")
    cmd = build_record_command(FFMPEG, OUT, cfg)
    assert "wasapi" not in cmd
    assert "-an" in cmd


def test_mux_loopback_without_mic() -> None:
    cmd = build_mux_loopback_command(FFMPEG, OUT, WAV, Path("C:/out/mix.mp4"), mix_mic=False)
    assert "-map" in cmd
    assert "1:a" in cmd
    assert "-shortest" in cmd
    assert "copy" in cmd


def test_mux_mic_and_system_with_noise_cancel() -> None:
    mic = Path("C:/tmp/mic.wav")
    cmd = build_mux_audio_command(
        FFMPEG, OUT, Path("C:/out/mix.mp4"), mic_wav=mic, sys_wav=WAV, noise_cancel=True
    )
    joined = " ".join(cmd)
    assert NOISE_CANCEL_FILTER in joined
    assert "amix=inputs=2" in joined
    assert str(mic) in cmd
    assert str(WAV) in cmd


def test_mux_mic_only_noise_cancel() -> None:
    mic = Path("C:/tmp/mic.wav")
    cmd = build_mux_audio_command(
        FFMPEG, OUT, Path("C:/out/mix.mp4"), mic_wav=mic, noise_cancel=True
    )
    joined = " ".join(cmd)
    assert NOISE_CANCEL_FILTER in joined
    assert "amix" not in joined


def test_720p_sets_scale_and_lower_bitrate() -> None:
    cmd = build_record_command(FFMPEG, OUT, RecordConfig(quality="720p"))
    assert "scale=-2:720" in cmd
    assert "5000k" in cmd


def test_concat_list_and_command() -> None:
    parts = [Path("C:/tmp/part_001.mp4"), Path("C:/tmp/part_002.mp4")]
    text = concat_list_contents(parts)
    assert "file 'C:/tmp/part_001.mp4'" in text
    assert "file 'C:/tmp/part_002.mp4'" in text
    list_file = Path("C:/tmp/concat.txt")
    cmd = build_concat_command(FFMPEG, list_file, OUT)
    assert cmd[cmd.index("-f") + 1] == "concat"
    assert "-c" in cmd and "copy" in cmd


def test_trim_command_uses_ss_to_copy() -> None:
    cmd = build_trim_command(FFMPEG, OUT, Path("C:/out/trim.mp4"), 1.5, 8.25)
    assert cmd[cmd.index("-ss") + 1] == "1.500"
    assert cmd[cmd.index("-to") + 1] == "8.250"
    assert "-c" in cmd and "copy" in cmd


def test_duration_and_play_commands() -> None:
    dur = build_duration_command(FFPROBE, OUT)
    assert "format=duration" in dur
    play = build_play_command(FFPLAY, OUT, start=2.0, duration=5.0)
    assert play[0] == str(FFPLAY)
    assert play[play.index("-ss") + 1] == "2.000"
    assert play[play.index("-t") + 1] == "5.000"


def test_parse_dshow_audio_devices_ffmpeg9() -> None:
    stderr = """
[in#0 @ 000] "HD Webcam" (video)
[in#0 @ 000]   Alternative name "@device_pnp_\\\\?\\usb#vid"
[in#0 @ 000] "Microphone Array (Intel Smart Sound)" (audio)
[in#0 @ 000]   Alternative name "@device_cm_{33D9A762}"
"""
    names = parse_dshow_audio_devices(stderr)
    assert names == ["Microphone Array (Intel Smart Sound)"]


def test_parse_dshow_audio_devices() -> None:
    stderr = """
[dshow @ 000] DirectShow video devices
[dshow @ 000]  "USB Camera"
[dshow @ 000] DirectShow audio devices
[dshow @ 000]  "Microphone (Realtek(R) Audio)"
[dshow @ 000]     Alternative name "@device_cm_{33D9A762}"
[dshow @ 000]  "Stereo Mix (Realtek(R) Audio)"
"""
    names = parse_dshow_audio_devices(stderr)
    assert names == [
        "Microphone (Realtek(R) Audio)",
        "Stereo Mix (Realtek(R) Audio)",
    ]


def test_classify_mics_skips_stereo_mix() -> None:
    mics = classify_mics(["Microphone (Realtek)", "Stereo Mix (Realtek)", "Cable Output"])
    assert "Microphone (Realtek)" in mics
    assert "Stereo Mix (Realtek)" not in mics
