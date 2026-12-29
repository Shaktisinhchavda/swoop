"""What Swoop needs, which one of it, and a button to get it. No terminal. Shown at the first start and after another choice."""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from .. import machine, models, ollama, speech
from ..config import Config
from .pick import BOX, BrainBox, EarBox, gb

log = logging.getLogger(__name__)
STYLE = """
#welcome { background: #111113; }
QLabel { color: #F7F7F8; font: 14px 'Segoe UI Variable Text'; }
QLabel#title { font: 600 24px 'Segoe UI Variable Display'; }
QLabel#quiet { color: #A3A3AB; font: 13px 'Segoe UI Variable Text'; }
QPushButton { background: #F7F7F8; color: #111113; border: none; border-radius: 8px; padding: 8px 16px; font: 600 14px 'Segoe UI Variable Text'; }
QPushButton:hover { background: #FFFFFF; }
QPushButton:focus { border: 2px solid #FFB057; }
QPushButton#later { background: #1D1D20; color: #F7F7F8; }
QProgressBar { background: #26262A; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: #F7F7F8; border-radius: 3px; }
""" + BOX


class Row(QWidget):
    """One thing it needs: a mark, what it is, how far it is, and what can be done about it."""

    def __init__(self, title: str, choice: QWidget | None = None) -> None:
        super().__init__()
        self.mark, self.title, self.about = QLabel("○"), QLabel(title), QLabel("")
        self.about.setObjectName("quiet")
        self.about.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 100)
        self.button = QPushButton()
        self.mark.setFixedWidth(20)
        words = QVBoxLayout()
        words.setSpacing(4)
        for w in filter(None, (self.title, choice, self.about, self.bar)):
            words.addWidget(w)
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(10)
        line.addWidget(self.mark, alignment=Qt.AlignmentFlag.AlignTop)
        line.addLayout(words, 1)
        line.addWidget(self.button, alignment=Qt.AlignmentFlag.AlignTop)

    def put(self, about: str, done: bool = False, percent: int | None = None, button: str = "") -> None:
        self.mark.setText("✓" if done else "○")
        self.about.setText(about)
        self.bar.setVisible(percent is not None)
        self.bar.setValue(percent or 0)
        self.button.setVisible(bool(button))
        self.button.setText(button)


class Welcome(QWidget):
    model = Signal(str)  # this one was chosen and is here. Empty: the best for this PC
    speech = Signal(str, str)  # get and use this recogniser, for this language
    _state, _percent, _failed, _pulled = Signal(object), Signal(int), Signal(str), Signal(str)

    def __init__(self, cfg: Config, ears) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowCloseButtonHint | Qt.WindowType.WindowMinimizeButtonHint)
        self.cfg, self.ears = cfg, ears
        self.setObjectName("welcome")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setWindowTitle("Welcome to Swoop")
        self.setStyleSheet(STYLE)
        self.setFixedWidth(560)
        self.models: list[str] | None = None
        self.pulling, self.asking, self.told = "", False, False
        self.trouble = ""
        self.pc = machine.read()
        title = QLabel("Welcome to Swoop")
        about = QLabel(f"A few things to get, once. After that everything runs on this PC, also without internet.\n\nThis PC: {self.pc}.\nWhat fits it best is chosen already.")
        title.setObjectName("title")
        about.setObjectName("quiet")
        about.setWordWrap(True)
        self.brains, self.hearing = BrainBox(cfg.model), EarBox(cfg.voice_model, cfg.language)
        self.engine, self.brain, self.ear = Row("Ollama, which runs the model"), Row("The model", self.brains), Row("Your language, and speech recognition", self.hearing)
        self.how = QLabel(f"Hold <b>{cfg.talk_key.title()}</b> and talk, or tap it and type.")
        self.close_ = QPushButton("Later")
        self.close_.setObjectName("later")
        self.close_.clicked.connect(self.close)
        foot = QHBoxLayout()
        foot.addWidget(self.how, 1)
        foot.addWidget(self.close_)
        page = QVBoxLayout(self)
        page.setContentsMargins(28, 24, 28, 24)
        page.setSpacing(20)
        head = QVBoxLayout()
        head.setSpacing(6)
        head.addWidget(title)
        head.addWidget(about)
        page.addLayout(head)
        for row in (self.engine, self.brain, self.ear):
            page.addWidget(row)
        page.addLayout(foot)
        self.engine.button.clicked.connect(self._get_engine)
        self.brain.button.clicked.connect(self.get_model)
        self.ear.button.clicked.connect(self.get_speech)
        self.brains.changed.connect(self._other)
        self.hearing.changed.connect(self._show_ear)
        self._state.connect(self._show_state)
        self._percent.connect(self._show_percent)
        self._failed.connect(self._show_failed)
        self._pulled.connect(self._got_model)
        self.clock = QTimer(self, interval=2000)
        self.clock.timeout.connect(self._look)
        self._show_state(None)

    # -- looking ---------------------------------------------------------------

    def _look(self) -> None:
        """Ask in the background: a server that is just starting may take its time."""
        if self.asking:
            return
        self.asking = True
        threading.Thread(target=lambda: self._emit(self._state, ollama.installed(self.cfg.ollama)), daemon=True, name="welcome").start()

    def _emit(self, signal, *args) -> None:
        try:
            signal.emit(*args)
        except RuntimeError:  # the window is gone
            pass

    def _wanted(self) -> str:
        """The model in the box. "Best for this PC" is one that can be named, too."""
        return self.brains.value() if self.brains.value() or self.brains.box.currentData() else models.best(self.pc).name

    def _in_use(self) -> str:
        """The model Swoop works with now, if there is one."""
        have = models.pick(self.models or [], self.cfg.model, self.pc)
        return have if have in (self.models or []) else ""

    def _other(self) -> None:
        self.trouble = ""
        self._show_state(self.models)

    def _show_state(self, here: list[str] | None) -> None:
        self.asking, self.models = False, here
        there = here is not None
        self.engine.put("Running" if there else "Installed, but not running" if ollama.program() else "Free, from ollama.com. Install it and come back: this window notices.",
                        there, button="" if there else "Start it" if ollama.program() else "Get Ollama")
        if there:
            self.brains.offer(here)
        wanted, used = self._wanted(), self._in_use()
        if self.pulling:
            pass  # the bar shows how far it is
        elif self.trouble:
            self.brain.put(self.trouble, button="Try again" if there and wanted else "")
        elif not there:
            self.brain.put("Once Ollama runs")
        elif not wanted:
            self.brain.put("Any model that runs in Ollama. Swoop tries it out first.")
        elif wanted == used:
            self.brain.put("Ready", True)
        elif wanted in here:
            self.brain.put("On this PC already", button="Use it")
        else:
            known = models.KNOWN.get(wanted)
            self.brain.put(f"{known.size} GB to download, {known.about}" if known else f"{wanted} is not on this PC yet", button="Download")
        self._show_ear()
        self.close_.setText("Start" if used else "Later")
        self._fit()
        if used and not self.told and not self.pulling:  # it was there, or came some other way
            self.told = True
            self.model.emit(self.cfg.model)

    def _fit(self) -> None:
        """As high as its words need. Qt's own adjustSize forgets that long lines wrap."""
        for part in self.findChildren(QWidget):
            part.ensurePolished()  # one that just appeared doesn't know its size yet
            part.updateGeometry()
        self.layout().activate()
        self.setFixedHeight(self.layout().totalHeightForWidth(self.width()))

    def _show_ear(self) -> None:
        name, language = self.hearing.value()
        name = speech.pick(name, language, self.pc)
        if self.ears.fetching is not None:
            self.ear.put(f"Downloading, {self.ears.fetching}%", percent=self.ears.fetching)
        elif name == self.ears.name and language == self.ears.language and not self.ears.missing():
            self.ear.put("Ready", True)
        elif self.ears.trouble:
            self.ear.put(self.ears.trouble, button="Try again")
        elif speech.where(name):
            self.ear.put("On this PC already", button="Use it")
        else:
            known = speech.KNOWN.get(name)
            self.ear.put(f"{gb(known.size)} to download, {known.about}" if known else "Not on this PC yet", button="Download")
        self.hearing.setEnabled(self.ears.fetching is None)
        self._fit()

    # -- getting ---------------------------------------------------------------

    def _get_engine(self) -> None:
        if not ollama.program():
            QDesktopServices.openUrl(QUrl(ollama.PAGE))
            return
        self.engine.put("Starting")
        threading.Thread(target=ollama.start, args=(self.cfg.ollama,), daemon=True, name="ollama").start()

    def get_speech(self) -> None:
        self.ears.trouble, self.ears.fetching = "", 0
        self.speech.emit(*self.hearing.value())
        self._show_ear()

    def get_model(self) -> None:
        wanted = self._wanted()
        if not wanted or self.pulling:
            return
        self.trouble = ""
        if wanted in (self.models or []):
            self._got_model(wanted)
            return
        self.pulling = wanted
        self.brains.setEnabled(False)
        self._show_percent(0)

        def work():
            try:
                # It goes on when this window is closed, and Swoop is told all the same.
                ollama.pull(self.cfg.ollama, wanted, lambda n: self._emit(self._percent, n))
            except OSError as e:
                log.warning("model: %s", e)
                self._emit(self._failed, str(e))
                return
            self._emit(self._pulled, wanted)
        threading.Thread(target=work, daemon=True, name="pull").start()

    def _got_model(self, name: str) -> None:
        self.pulling, self.told = "", True
        self.brains.setEnabled(True)
        if self.models is not None and name not in self.models:
            self.models.append(name)
        # The best one stays "the best one", so that a better card later on brings a better model.
        self.cfg.model = "" if models.pick(self.models or [], "", self.pc) == name and not self.brains.box.currentData() else name
        self.brains.offer(self.models or [], self.cfg.model)
        self.brains.other.hide()
        self.model.emit(self.cfg.model)
        self._show_state(self.models)

    def _show_percent(self, percent: int) -> None:
        if self.pulling:
            self.brain.put(f"Downloading {self.pulling}, {percent}%", percent=percent)
            self._fit()

    def _show_failed(self, why: str) -> None:
        self.pulling, self.trouble = "", f"{why} Try again: it goes on where it stopped." if "stopped" in why else why
        self.brains.setEnabled(True)
        self._show_state(self.models)

    def choose(self, model: str, voice: str, language: str) -> None:
        """What was picked in the settings."""
        self.brains.offer(self.models or [], model)
        self.hearing.language.setCurrentIndex(max(0, self.hearing.language.findData(language)))
        self.hearing.box.setCurrentIndex(max(0, self.hearing.box.findData(voice)))

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.clock.start()
        self._look()

    def hideEvent(self, e) -> None:
        self.clock.stop()
        super().hideEvent(e)
