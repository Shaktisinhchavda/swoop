"""The boxes to choose a model, a language and a speech recogniser with. Setup and settings share them."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout, QWidget

from .. import machine, models, ollama, speech

BOX = """
QComboBox, QLineEdit { background: #1D1D20; color: #F7F7F8; border: 1px solid #3A3A3F; border-radius: 7px; padding: 6px 10px; min-height: 20px; font: 14px 'Segoe UI Variable Text'; }
QComboBox:focus, QLineEdit:focus { border: 1px solid #F7F7F8; }
QComboBox QAbstractItemView { background: #1D1D20; color: #F7F7F8; selection-background-color: #F7F7F8; selection-color: #111113; }
"""
OTHER = "\0other"


def fill(box: QComboBox, options: list[tuple[str, str]], now: str, gone: str = "not found now") -> None:
    """New options, the same choice, and no signal."""
    box.blockSignals(True)
    box.clear()
    for text, value in options:
        box.addItem(text, value)
    if box.findData(now) < 0:  # unplugged, or Ollama is off. Saving must not change it
        box.addItem(f"{now} ({gone})", now)
    box.setCurrentIndex(box.findData(now))
    box.blockSignals(False)


def gb(mb: float) -> str:
    return f"{mb / 1024:.1f} GB" if mb >= 1000 else f"{mb:.0f} MB"


def brains(here: list[str], pc: machine.Machine) -> list[tuple[str, str]]:
    """The best one, then what is here, then what could be fetched."""
    best = models.best(pc)
    out = [(f"{best.label}, best for this PC", "")]
    for name in here:
        if "embed" not in name:
            out.append((f"{models.KNOWN[name].label}, on this PC" if name in models.KNOWN else f"{name}, on this PC", name))
    for b in models.BRAINS:
        if b.name not in here and b is not best:
            slow = " (slow on this PC)" if b.vram > pc.vram and b is not models.SMALLEST else ""
            out.append((f"{b.label}, {b.size} GB to download{slow}", b.name))
    return [*out, ("Another model from Ollama…", OTHER)]


class BrainBox(QWidget):
    changed = Signal()

    def __init__(self, now: str = "") -> None:
        super().__init__()
        self.box, self.other = QComboBox(), QLineEdit()
        self.box.setAccessibleName("Model")
        self.box.setMinimumContentsLength(24)
        self.other.setAccessibleName("Name of the model")
        self.other.setPlaceholderText("Its name on ollama.com, such as gemma4:e4b")
        self.other.hide()
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(6)
        page.addWidget(self.box)
        page.addWidget(self.other)
        self.offered: list[tuple[str, str]] = []
        self.offer([], now)
        self.box.currentIndexChanged.connect(self._turn)
        self.other.textChanged.connect(self.changed)

    def offer(self, here: list[str], now: str | None = None) -> None:
        now = self.box.currentData() if now is None else now
        options = brains(here, machine.read())
        if options != self.offered or now != self.box.currentData():  # else a list that is open would close
            self.offered = options
            fill(self.box, options, now, "not on this PC")

    def _turn(self) -> None:
        self.other.setVisible(self.box.currentData() == OTHER)
        self.changed.emit()

    def value(self) -> str:
        """Empty: the best for this PC."""
        chosen = self.box.currentData()
        return ollama.name(self.other.text()) if chosen == OTHER else chosen


class EarBox(QWidget):
    changed = Signal()

    def __init__(self, now: str = "", language: str = "en") -> None:
        super().__init__()
        self.language, self.box = QComboBox(), QComboBox()
        self.language.setAccessibleName("Language you speak")
        self.box.setAccessibleName("Speech recognition")
        self.box.setMinimumContentsLength(24)
        fill(self.language, [(n, k) for k, n in speech.LANGUAGES.items()] + [("Any, found while you talk", "")], language)
        self._fill(now)
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(6)
        page.addWidget(self.language)
        page.addWidget(self.box)
        self.language.currentIndexChanged.connect(self._other_language)
        self.box.currentIndexChanged.connect(self.changed)

    def _fill(self, now: str) -> None:
        """Only those that know the language."""
        language = self.language.currentData()
        best = speech.best(machine.read(), language)
        options = [(f"{best.label}, best for this PC", "")]
        options += [(f"{e.label}, {gb(e.size)}: {e.about}", e.name) for e in speech.EARS if e.knows(language)]
        if now in speech.KNOWN and not speech.KNOWN[now].knows(language):
            now = ""
        fill(self.box, options, now)

    def _other_language(self) -> None:
        self._fill(self.box.currentData())
        self.changed.emit()

    def value(self) -> tuple[str, str]:
        """The recogniser, empty for the best one, and the language, empty for any."""
        return self.box.currentData(), self.language.currentData()
