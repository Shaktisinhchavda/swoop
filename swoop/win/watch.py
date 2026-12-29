"""The person always wins: Esc twice, or taking the mouse, stops a run. Also the talk key."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import logging
import queue
import threading
import time
from typing import Callable

from . import api

log = logging.getLogger(__name__)
_PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, w.WPARAM, w.LPARAM)
TALK_KEYS = {"right ctrl": 0xA3, "right alt": 0xA5, "right shift": 0xA1, "caps lock": 0x14, "f9": 0x78, "f8": 0x77,
             "scroll lock": 0x91, "pause": 0x13}


class _Person:
    switched = 0.0  # when they last went to another window with Alt+Tab or the Windows key


person = _Person()


class _Hook(ctypes.Structure):
    _fields_ = [("vk", w.DWORD), ("scan", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class Keys(threading.Thread):
    """One low-level keyboard hook. It keeps nothing: it looks for Esc and the talk key only."""

    HOLD = 0.22  # shorter is a tap

    def __init__(self, talk: str, on_talk: Callable[[bool], None], on_tap: Callable[[], None],
                 on_stop: Callable[[], None], on_touch: Callable[[bool], None] = lambda down: None) -> None:
        super().__init__(daemon=True, name="keys")
        self.talk = TALK_KEYS.get(talk, 0xA3)
        self.on_talk, self.on_tap, self.on_stop = on_talk, on_tap, on_stop
        self.on_touch = on_touch  # the talk key went down (they may talk already), or it was only a tap after all
        self.down_at = 0.0
        self.talking = False
        self.spoiled = False  # another key came with it: that was a shortcut
        self.last_esc = 0.0
        self.esc_down = False
        self.timer: threading.Timer | None = None
        self.queue: queue.SimpleQueue = queue.SimpleQueue()
        threading.Thread(target=self._work, daemon=True, name="key events").start()

    def handle(self, vk: int, down: bool, now: float) -> None:
        if vk == 0x1B:
            if down and not self.esc_down:
                if now - self.last_esc < 0.5:
                    self.last_esc = 0.0
                    self._later(self.on_stop)
                else:
                    self.last_esc = now
            self.esc_down = down
        if vk != self.talk:
            if down and self.down_at and not self.talking and not self.spoiled:
                self.spoiled = True
                self._later(self.on_touch, False)
            return
        if down and not self.down_at:
            self.down_at, self.spoiled = now, False
            self.timer = threading.Timer(self.HOLD, self._held)
            self.timer.daemon = True
            self.timer.start()
            self._later(self.on_touch, True)
        elif not down and self.down_at:
            if self.timer:
                self.timer.cancel()
            tapped, self.down_at = not self.talking and not self.spoiled, 0.0
            if self.talking:
                self.talking = False
                self._later(self.on_talk, False)
            elif tapped:
                self._later(self.on_touch, False)
                self._later(self.on_tap)

    def _is_down(self) -> bool:
        return bool(api.user32.GetAsyncKeyState(self.talk) & 0x8000)

    def _held(self) -> None:
        if self.down_at and not self.spoiled:
            self.talking = True
            self._later(self.on_talk, True)

    def _later(self, fn, *args) -> None:
        # Windows drops a hook that takes long, so nothing real happens inside it.
        self.queue.put((fn, args))

    def _work(self) -> None:
        """One after the other: a microphone must not be closed before it was opened."""
        while True:
            try:
                fn, args = self.queue.get(timeout=0.4 if self.down_at else None)
            except queue.Empty:
                # Let go while a password prompt or the lock screen had the keyboard: nobody told us.
                if self.down_at and not self._is_down():
                    self.handle(self.talk, False, time.monotonic())
                continue
            try:
                fn(*args)
            except Exception:
                log.exception("key event")

    def run(self) -> None:
        u = api.user32
        u.SetWindowsHookExW.argtypes = [ctypes.c_int, _PROC, w.HINSTANCE, w.DWORD]
        u.SetWindowsHookExW.restype = ctypes.c_void_p
        u.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, w.WPARAM, w.LPARAM]
        u.CallNextHookEx.restype = ctypes.c_ssize_t

        def proc(code, wparam, lparam):
            if code == 0:
                info = ctypes.cast(lparam, ctypes.POINTER(_Hook)).contents
                if info.extra != api.MAGIC:
                    down, now = wparam in (0x100, 0x104), time.monotonic()
                    if down and (info.vk in (0x5B, 0x5C) or info.vk == 0x09 and info.flags & 0x20):
                        person.switched = now
                    self.handle(info.vk, down, now)
            return u.CallNextHookEx(None, code, wparam, lparam)

        self._proc = _PROC(proc)  # keep it alive
        if not u.SetWindowsHookExW(13, self._proc, None, 0):
            log.error("no keyboard hook: Esc and the talk key will not work")
            return
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass


class Takeover:
    """Notices the person clicking, sweeping the mouse away, or going to another window, while Swoop is working.

    A nudge of the mouse doesn't count: hands rest on it, and most steps don't need it."""

    LIMIT = 400

    def __init__(self) -> None:
        self.since = time.monotonic()
        self.mark()

    def mark(self) -> None:
        self.at = api.cursor()
        self._clicked()  # what was clicked until now is not news

    @staticmethod
    def _clicked() -> bool:
        """A button is down, or was pressed since the last look."""
        return any([api.user32.GetAsyncKeyState(button) & 0x8001 for button in (1, 2)])

    def taken(self) -> bool:
        if person.switched > self.since or self._clicked():
            return True
        x, y = api.cursor()
        return abs(x - self.at[0]) + abs(y - self.at[1]) > self.LIMIT
