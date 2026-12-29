"""Thin ctypes layer over user32: windows, focus, keyboard and mouse.

Everything is in physical pixels. `dpi_aware()` has to run before the first call.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as w
import os
import re
import time
from dataclasses import dataclass

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")

# Our own input carries this tag, so the hooks can tell it from the person's.
MAGIC = 0x53574F50  # "SWOP"

ULONG_PTR = ctypes.c_size_t


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", ULONG_PTR)]


class _KeyInput(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ULONG_PTR)]


class _Union(ctypes.Union):
    _fields_ = [("mi", _MouseInput), ("ki", _KeyInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _Union)]


user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(_Input), ctypes.c_int]
user32.SendInput.restype = w.UINT
user32.GetForegroundWindow.restype = w.HWND
user32.GetWindow.argtypes, user32.GetWindow.restype = [w.HWND, w.UINT], w.HWND
user32.GetAncestor.argtypes, user32.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
for _name in ("IsWindowVisible", "IsIconic", "IsZoomed", "SetForegroundWindow", "IsWindow", "GetWindowTextLengthW"):
    getattr(user32, _name).argtypes = [w.HWND]
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
dwmapi.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
kernel32.CloseHandle.argtypes = [w.HANDLE]
_ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def dpi_aware() -> None:
    """Per-monitor v2. Harmless if the process (or Qt) already chose."""
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


# -- windows -------------------------------------------------------------------


@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str
    app: str  # executable without .exe, lower case
    pid: int
    cls: str
    rect: tuple[int, int, int, int]


def _text(fn, hwnd: int, size: int = 512) -> str:
    buf = ctypes.create_unicode_buffer(size)
    fn(hwnd, buf, size)
    return buf.value


def process_name(pid: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = w.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return ""
        return os.path.splitext(os.path.basename(buf.value))[0].lower()
    finally:
        kernel32.CloseHandle(handle)


def window(hwnd: int) -> Window | None:
    if not hwnd or not user32.IsWindow(hwnd):
        return None
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    r = w.RECT()
    # The frame people see, without the invisible resize borders.
    if dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    title = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", _text(user32.GetWindowTextW, hwnd))  # Edge hides one in its own name
    return Window(hwnd, title, process_name(pid.value), pid.value,
                  _text(user32.GetClassNameW, hwnd), (r.left, r.top, r.right, r.bottom))


def foreground() -> Window | None:
    return window(user32.GetForegroundWindow() or 0)


def _cloaked(hwnd: int) -> bool:
    flag = w.DWORD()
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(flag), 4)
    return bool(flag.value)


def _each_window():
    found: list[int] = []
    user32.EnumWindows(_ENUM(lambda h, _: found.append(h) or True), 0)
    return found


def windows() -> list[Window]:
    """The windows a person would call open, front to back. Ours are left out."""
    out = []
    for hwnd in _each_window():
        if not user32.IsWindowVisible(hwnd) or _cloaked(hwnd) or not user32.GetWindowTextLengthW(hwnd):
            continue
        if user32.GetWindowLongW(hwnd, -20) & 0x80:  # tool window
            continue
        win = window(hwnd)
        if win and win.pid != os.getpid() and win.cls not in ("Progman", "Shell_TrayWnd"):
            out.append(win)
    return out


_POPUPS = ("#32768", "Xaml_WindowedPopupClass", "Microsoft.UI.Content.PopupWindowSiteBridge", "ComboLBox")


def popups(pid: int) -> list[int]:
    """Open menus and drop-downs: Windows gives them a window of their own."""
    out = []
    for hwnd in _each_window():
        if user32.IsWindowVisible(hwnd) and not _cloaked(hwnd):
            owner = w.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and _text(user32.GetClassNameW, hwnd, 128) in _POPUPS:
                out.append(hwnd)
    return out


def activate(hwnd: int, timeout: float = 1.0) -> bool:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # restore
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if user32.GetForegroundWindow() == hwnd:
            return True
        # Windows only lets the process that had the last input change the front
        # window. A key that means nothing (VK 0xE8 is unassigned) makes that us.
        _send([_key(0xE8), _key(0xE8, up=True)])
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.03)
    return user32.GetForegroundWindow() == hwnd


def show(hwnd: int, how: str) -> None:
    user32.ShowWindow(hwnd, {"minimize": 6, "maximize": 3, "restore": 9}[how])


def close(hwnd: int) -> None:
    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: the app may still ask to save


DESKTOP = {"Progman", "WorkerW"}  # as large as the screen, and yet nothing is full screen
TASKBAR = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland"}


def is_full(hwnd: int) -> bool:
    """Full screen, and not only maximized: that keeps its resizable frame."""
    win = window(hwnd)
    if not win or win.cls in DESKTOP or user32.GetWindowLongW(hwnd, -16) & 0x00040000:
        return False

    class Info(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
    user32.MonitorFromWindow.argtypes, user32.MonitorFromWindow.restype = [w.HWND, w.DWORD], ctypes.c_void_p
    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    info = Info(ctypes.sizeof(Info))
    user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    a, r = info.all, win.rect
    return r[0] <= a.left and r[1] <= a.top and r[2] >= a.right and r[3] >= a.bottom


def box(text: str) -> None:
    """A plain message, for when there is no interface to say it in."""
    user32.MessageBoxW(None, text, "Swoop", 0x40 | 0x10000)  # an information sign, in front


def hide_from_capture(hwnd: int) -> bool:
    """Keep our overlay out of screenshots, so the model never sees its own marks."""
    return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))


# -- input ---------------------------------------------------------------------

VK = {
    "enter": 0x0D, "return": 0x0D, "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
    "escape": 0x1B, "esc": 0x1B, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D, "printscreen": 0x2C, "menu": 0x5D, "capslock": 0x14,
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B, "super": 0x5B,
    "volumeup": 0xAF, "volumedown": 0xAE, "volumemute": 0xAD, "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1,
    "+": 0xBB, "=": 0xBB, "-": 0xBD, ",": 0xBC, ".": 0xBE, "/": 0xBF, ";": 0xBA, "`": 0xC0, "[": 0xDB, "\\": 0xDC,
    "]": 0xDD, "'": 0xDE, **{f"f{i}": 0x6F + i for i in range(1, 25)},
}
MODIFIERS = {"ctrl", "control", "shift", "alt", "win", "windows", "super"}
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5D, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}


def _key(vk: int = 0, scan: int = 0, flags: int = 0, up: bool = False) -> _Input:
    if vk in _EXTENDED:
        flags |= 1
    if vk and not scan:
        scan = user32.MapVirtualKeyW(vk, 0)
    return _Input(1, _Union(ki=_KeyInput(vk, scan, flags | (2 if up else 0), 0, MAGIC)))


def _mouse(flags: int, x: int = 0, y: int = 0, data: int = 0) -> _Input:
    return _Input(0, _Union(mi=_MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, MAGIC)))


class InputBlocked(RuntimeError):
    """Windows refused the input: an elevated window or the secure desktop is in front."""


def _send(events: list[_Input]) -> None:
    if events:
        sent = user32.SendInput(len(events), (_Input * len(events))(*events), ctypes.sizeof(_Input))
        if sent != len(events):
            raise InputBlocked("Windows blocked the input. The window in front may be running as administrator.")


def key_code(name: str) -> int:
    name = name.strip().lower()
    if name not in VK:  # "media_volume_down", "Volume Down", "Esc"
        flat = re.sub(r"[\s_-]|^(?:key|media|audio)_?", "", name)
        name = {"esc": "escape", "del": "delete", "return": "enter", "control": "ctrl", "pgup": "pageup", "pgdn": "pagedown", "playpause": "playpause"}.get(flat, flat) if len(name) > 1 else name
    if name in VK:
        return VK[name]
    if len(name) == 1 and name.isalnum() and name.isascii():
        return ord(name.upper())
    raise ValueError(f"unknown key {name!r}")


def split_keys(chord: str) -> list[str]:
    """'ctrl+shift+t' -> parts. 'ctrl++' keeps the plus key."""
    chord = chord.strip().lower().replace(" ", "")
    if chord == "+":
        return ["+"]
    if chord.endswith("++"):
        return [p for p in chord[:-2].split("+") if p] + ["+"]
    return [p for p in chord.split("+") if p]


def press(chord: str) -> None:
    codes = [key_code(k) for k in split_keys(chord)]
    if not codes:
        raise ValueError("no key")
    # One batch: nothing the person types can land between down and up.
    _send([_key(c) for c in codes] + [_key(c, up=True) for c in reversed(codes)])


def type_text(text: str, stop=lambda: False) -> int:
    """Type as Unicode, in small batches so that Stop lands mid-sentence. Returns characters sent."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    sent = 0
    for i in range(0, len(text), 24):
        if stop():
            break
        events = []
        for ch in text[i:i + 24]:
            if ch in "\n\t":
                vk = 0x0D if ch == "\n" else 0x09
                events += [_key(vk), _key(vk, up=True)]
                continue
            units = ch.encode("utf-16-le")
            astral = len(units) > 2
            if astral:  # some apps take an emoji out of turn, so let what came before it land first
                _send(events)
                events = []
                time.sleep(0.03)
            for j in range(0, len(units), 2):
                code = int.from_bytes(units[j:j + 2], "little")
                events += [_key(0, code, 4), _key(0, code, 4, up=True)]
            if astral:
                _send(events)
                events = []
                time.sleep(0.03)
        _send(events)
        sent += len(text[i:i + 24])
        time.sleep(0.012)
    return sent


def cursor() -> tuple[int, int]:
    p = w.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x: int, y: int) -> None:
    left, top = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    width, height = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    ax = round((x - left) * 65535 / max(width - 1, 1))
    ay = round((y - top) * 65535 / max(height - 1, 1))
    _send([_mouse(0x0001 | 0x8000 | 0x4000, ax, ay)])  # move, absolute, whole virtual desktop


def click(x: int, y: int, button: str = "left", times: int = 1) -> None:
    move(x, y)
    time.sleep(0.02)  # hover states settle; some toolkits ignore an instant press
    down, up = {"left": (2, 4), "right": (8, 16), "middle": (32, 64)}[button]
    for _ in range(times):
        _send([_mouse(down), _mouse(up)])
        time.sleep(0.03)


def drag(x1: int, y1: int, x2: int, y2: int, stop=lambda: False) -> None:
    move(x1, y1)
    time.sleep(0.03)
    _send([_mouse(2)])
    try:
        for i in range(1, 21):
            if stop():
                break
            move(round(x1 + (x2 - x1) * i / 20), round(y1 + (y2 - y1) * i / 20))
            time.sleep(0.01)
    finally:
        _send([_mouse(4)])  # never leave the button held


def scroll(notches: float, x: int | None = None, y: int | None = None) -> None:
    """Positive scrolls down."""
    if x is not None and y is not None:
        move(x, y)
    _send([_mouse(0x0800, data=round(-120 * notches))])
