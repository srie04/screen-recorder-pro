# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onefile spec. From repo root: pyinstaller screen_recorder.spec"""

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = collect_data_files("customtkinter")
ffmpeg_dir = os.path.join("vendor", "ffmpeg")
for name in ("ffmpeg.exe", "ffprobe.exe", "ffplay.exe"):
    src = os.path.join(ffmpeg_dir, name)
    if os.path.isfile(src):
        datas.append((src, "ffmpeg"))

hiddenimports = collect_submodules("app") + [
    "pynput.keyboard._win32",
    "pynput.mouse._win32",
    "PIL._tkinter_finder",
    "customtkinter",
]

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="ScreenRecorderPro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
