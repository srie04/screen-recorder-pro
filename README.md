# Screen Recorder Pro

Windows desktop recorder. Python UI + bundled FFmpeg. Saves MP4.

## Features

- Full screen or region
- Microphone + system audio (WASAPI loopback via PortAudio)
- Pause / resume (segment concat)
- Hotkeys: `Ctrl+Shift+R` start/stop, `Ctrl+Shift+P` pause
- Preview + trim after stop

Local app only. No network, no account.

## Setup

Needs Python 3.11+ on Windows.

```powershell
cd C:\apps\screen+recorder+pro
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
python scripts\download_ffmpeg.py
```

FFmpeg comes from [gyan.dev essentials](https://www.gyan.dev/ffmpeg/builds/) (screen, mic, H.264, mux). System audio uses Windows WASAPI loopback (ctypes), then FFmpeg muxes a WAV into the MP4. This app calls `ffmpeg.exe` as a separate process.

## Run

```powershell
.\.venv\Scripts\python -m app
```

Output default: `%USERPROFILE%\Videos\ScreenRecorderPro`

If system audio is silent: pick the correct playback device, or uncheck **System audio**. Windows may still block loopback for some exclusive-mode apps.

## Tests

```powershell
.\.venv\Scripts\pytest -q
```

## EXE

```powershell
python scripts\download_ffmpeg.py
.\.venv\Scripts\pyinstaller screen_recorder.spec
```

App to run: `release\ScreenRecorderPro.exe`

PyInstaller writes `dist\ScreenRecorderPro.exe`. After a successful build, copy that file to `release\`.

## Quality

- 1080p30 ~ 8 Mbps, Windows Media Foundation H.264 (`h264_mf`)
- 720p30 ~ 5 Mbps
