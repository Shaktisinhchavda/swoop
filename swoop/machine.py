"""What this PC has: the graphics card and its memory, the memory, the processor."""

from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from dataclasses import dataclass
from functools import lru_cache

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Machine:
    card: str = ""  # empty: none with memory of its own
    vram: int = 0  # MB
    ram: int = 0  # MB
    cores: int = 1

    def __str__(self) -> str:
        card = f"{self.card}, {round(self.vram / 1024)} GB" if self.card else "no graphics card with its own memory"
        return f"{card} · {-(-self.ram // 2048) * 2} GB of memory"


class _Desc(ctypes.Structure):
    _fields_ = [("name", wintypes.WCHAR * 128), ("vendor", wintypes.UINT), ("device", wintypes.UINT), ("sub", wintypes.UINT),
                ("revision", wintypes.UINT), ("dedicated", ctypes.c_size_t), ("system", ctypes.c_size_t), ("shared", ctypes.c_size_t),
                ("luid", ctypes.c_int64)]


class _Memory(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [(n, ctypes.c_uint64) for n in "abcdefg"]


def _call(this: ctypes.c_void_p, at: int, *args, types=()) -> int:
    """The method at this place in a COM object's table."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[at])(this, *args)


def cards() -> list[tuple[str, int]]:
    """Every graphics card of any maker, with the megabytes of memory it has to itself. Windows knows, without any tool."""
    factory = ctypes.c_void_p()
    iid = (ctypes.c_ubyte * 16).from_buffer_copy(bytes.fromhex("78ae0a776ff2ba4da829253c83d1b387"))  # IDXGIFactory1
    if ctypes.WinDLL("dxgi").CreateDXGIFactory1(iid, ctypes.byref(factory)):
        return []
    out: list[tuple[str, int]] = []
    try:
        for i in range(16):
            adapter, desc = ctypes.c_void_p(), _Desc()
            if _call(factory, 7, i, ctypes.byref(adapter), types=(wintypes.UINT, ctypes.c_void_p)):
                break
            try:
                if not _call(adapter, 8, ctypes.byref(desc), types=(ctypes.c_void_p,)) and desc.vendor != 0x1414:  # Microsoft's is no card
                    out.append((desc.name, desc.dedicated >> 20))
            finally:
                _call(adapter, 2)
    finally:
        _call(factory, 2)
    return out


@lru_cache(1)
def read() -> Machine:
    name, vram = "", 0
    try:
        name, vram = max(cards(), key=lambda c: c[1], default=("", 0))
    except OSError as e:
        log.warning("graphics card: %s", e)
    if vram < 1500:  # built into the processor: it borrows the PC's memory, and is no faster for this
        name, vram = "", 0
    memory = _Memory(length=ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    return Machine(name, vram, memory.a >> 20, os.cpu_count() or 1)
