"""Fullscreen click-drag region picker over a dimmed screenshot."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

from PIL import ImageEnhance, ImageGrab, ImageTk

from app.util.win32 import virtual_screen

OnPicked = Callable[[tuple[int, int, int, int] | None], None]


class RegionPicker(tk.Toplevel):
    def __init__(self, master: tk.Misc, on_picked: OnPicked) -> None:
        super().__init__(master)
        self._on_picked = on_picked
        self._start: tuple[int, int] | None = None
        self._rect: int | None = None
        vx, vy, vw, vh = virtual_screen()
        self._origin = (vx, vy)

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry(f"{vw}x{vh}+{vx}+{vy}")
        self.config(cursor="crosshair", bg="black")
        self.lift()
        self.focus_force()

        self._photo: ImageTk.PhotoImage | None = None
        self._canvas = tk.Canvas(self, highlightthickness=0, cursor="crosshair")
        self._canvas.pack(fill="both", expand=True)

        try:
            shot = ImageGrab.grab(bbox=(vx, vy, vx + vw, vy + vh), all_screens=True)
            dim = ImageEnhance.Brightness(shot).enhance(0.45)
            self._photo = ImageTk.PhotoImage(dim)
            self._canvas.create_image(0, 0, image=self._photo, anchor="nw")
        except Exception:
            self._canvas.configure(bg="#111111")

        self._hint = self._canvas.create_text(
            vw // 2,
            40,
            text="Drag to select region  ·  Esc cancel",
            fill="white",
            font=("Segoe UI", 16),
        )
        self._canvas.bind("<ButtonPress-1>", self._down)
        self._canvas.bind("<B1-Motion>", self._drag)
        self._canvas.bind("<ButtonRelease-1>", self._up)
        self.bind("<Escape>", lambda _e: self._finish(None))

    def _down(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        self._start = (event.x, event.y)
        if self._rect is not None:
            self._canvas.delete(self._rect)
        self._rect = self._canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="#3b82f6", width=2
        )

    def _drag(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self._start is None or self._rect is None:
            return
        self._canvas.coords(self._rect, self._start[0], self._start[1], event.x, event.y)

    def _up(self, event: tk.Event) -> None:  # type: ignore[type-arg]
        if self._start is None:
            self._finish(None)
            return
        x0, y0 = self._start
        x1, y1 = event.x, event.y
        vx, vy = self._origin
        x = vx + min(x0, x1)
        y = vy + min(y0, y1)
        w = abs(x1 - x0)
        h = abs(y1 - y0)
        if w < 16 or h < 16:
            self._finish(None)
            return
        self._finish((x, y, w, h))

    def _finish(self, region: tuple[int, int, int, int] | None) -> None:
        cb = self._on_picked
        self.destroy()
        cb(region)
