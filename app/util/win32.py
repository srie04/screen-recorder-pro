"""Windows helpers: DPI, virtual screen, hidden subprocess flags."""

from __future__ import annotations

import ctypes
import subprocess
import sys
from ctypes import wintypes

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def set_dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def virtual_screen() -> tuple[int, int, int, int]:
    """Return (x, y, width, height) of the virtual desktop."""
    if sys.platform != "win32":
        return (0, 0, 1920, 1080)
    user32 = ctypes.windll.user32
    x = int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN))
    y = int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN))
    w = int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
    h = int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
    return x, y, w, h


WDA_NONE = 0
WDA_EXCLUDEFROMCAPTURE = 0x00000011
GWL_HWNDPARENT = -8


def native_hwnd(widget) -> int:
    inner = int(widget.winfo_id())
    parent = int(ctypes.windll.user32.GetParent(inner))
    return parent or inner


def _hwnds_for(widget) -> set[int]:
    inner = int(widget.winfo_id())
    return {inner, native_hwnd(widget)}


def exclude_from_capture(widget, exclude: bool = True) -> None:
    """Hide window from screen capture (DXGI / ddagrab). User still sees it."""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.SetWindowDisplayAffinity.restype = wintypes.BOOL
    affinity = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
    for hwnd in _hwnds_for(widget):
        user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), affinity)


def detach_from_owner(widget) -> None:
    """Unown Tk toplevel from parent so it stays visible when parent minimizes."""
    if sys.platform != "win32":
        return
    hwnd = native_hwnd(widget)
    user32 = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.SetWindowLongPtrW(handle, GWL_HWNDPARENT, 0)
    else:
        user32.SetWindowLongW(handle, GWL_HWNDPARENT, 0)
