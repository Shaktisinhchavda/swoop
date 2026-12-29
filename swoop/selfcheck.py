"""swoop selfcheck <file>: does every part of the packed app load? Nothing is recorded, clicked or shown."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _screen():
    from .win.eye import Eye
    return f"{len(Eye().look().elements)} controls"


def _capture():
    from .win import capture
    return f"{len(capture.grab().jpeg) // 1024} KB"


def _media():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager  # noqa: F401

    from .win.media import Player
    return "something is there" if Player().now() else "nothing is there"


def _volume():
    from .win import media
    return f"{media.volume()}%"


def _microphone():
    from .voice import Ears
    return f"{len(Ears.microphones())} microphones"


def _speech():
    import numpy as np
    import sherpa_onnx

    from . import parakeet
    if not parakeet.here():
        return f"sherpa-onnx {sherpa_onnx.__version__}, its model is not here yet"
    return f"heard {parakeet.Parakeet()(np.zeros(parakeet.RATE, np.float32))!r} in silence"


def _whisper():
    import faster_whisper
    return faster_whisper.__version__


def _voice():
    from .voice import Mouth
    return "ready" if Mouth().ready.wait(8) else "no Windows voice"


def _window():
    from PySide6.QtWidgets import QApplication

    from .ui import app, welcome  # noqa: F401
    from .ui.bar import Bar
    qt = QApplication.instance() or QApplication(["swoop", "-platform", "offscreen"])
    bar = Bar()
    wide = bar.grab().width()
    bar.clock.stop()
    return f"{wide} pixels, {qt.platformName()}"


def run(out: str) -> int:
    lines, bad = [], 0
    for part in (_screen, _capture, _media, _volume, _microphone, _speech, _whisper, _voice, _window):
        name = part.__name__[1:]
        try:
            lines.append(f"ok    {name}: {part()}")
        except Exception as e:
            # A machine without a sound card has no volume. A part that is not in the package is another matter.
            missing = isinstance(e, ImportError) or "0x8007007e" in str(e).lower() or "[WinError 126]" in str(e)
            bad += missing
            lines.append(f"{'MISSING' if missing else 'no'}    {name}: {type(e).__name__}: {e}\n{traceback.format_exc(limit=-3) if missing else ''}".rstrip())
    lines.append("complete" if not bad else f"{bad} parts are missing")
    if out:
        Path(out).write_text("\n".join(lines) + "\n", "utf-8")
    if sys.stdout:
        print("\n".join(lines))
    return 1 if bad else 0
