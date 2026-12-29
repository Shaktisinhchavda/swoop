"""Start with Windows: one value under the current user's Run key."""

from __future__ import annotations

import sys
import winreg
from pathlib import Path

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Swoop"


def command() -> str:
    python = Path(sys.executable)
    if getattr(sys, "frozen", False):
        return f'"{python}"'  # Swoop.exe itself
    quiet = python.with_name("pythonw.exe")  # without a console window
    return f'"{quiet if quiet.exists() else python}" -m swoop'


def on(name: str = NAME) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return bool(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return False


def put(want: bool, name: str = NAME) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        if want:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command())
        elif on(name):
            winreg.DeleteValue(key, name)
