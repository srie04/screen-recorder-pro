"""Global hotkeys. Callbacks must marshal to the Tk thread."""

from __future__ import annotations

from collections.abc import Callable

from pynput import keyboard

TOGGLE_COMBO = "<ctrl>+<shift>+r"
PAUSE_COMBO = "<ctrl>+<shift>+p"


class HotkeyListener:
    def __init__(self, on_toggle: Callable[[], None], on_pause: Callable[[], None]) -> None:
        self._listener = keyboard.GlobalHotKeys(
            {
                TOGGLE_COMBO: on_toggle,
                PAUSE_COMBO: on_pause,
            }
        )

    def start(self) -> None:
        self._listener.start()

    def stop(self) -> None:
        self._listener.stop()
