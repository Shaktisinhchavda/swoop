"""Puts the pieces together: eye, ears, planner, bar and overlay."""

from __future__ import annotations

import logging
import os
import sys
import threading

from PySide6.QtCore import QObject, QPointF, QTimer, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFormLayout, QLabel, QMenu, QPushButton,
                               QSystemTrayIcon, QVBoxLayout)

from .. import commands, machine, models, reflex, speech, trial, voice
from ..agent import Agent, Events
from ..config import HOME, Config
from ..journal import Handler, Journal
from ..ollama import installed
from ..ollama import start as start_ollama
from ..skills import Skills
from ..win import api, startup
from ..win.apps import Apps
from ..win.eye import Eye
from ..win.watch import TALK_KEYS, Keys
from . import look
from .bar import Bar
from .overlay import Sky
from .pick import BOX, BrainBox, EarBox
from .welcome import Welcome

log = logging.getLogger(__name__)


class Bridge(QObject, Events):
    """Carries the agent's events from its thread to the interface's."""

    s_status, s_step, s_target = Signal(str), Signal(str, str), Signal(object, str)
    s_marks, s_partial, s_ask, s_finish = Signal(object), Signal(str), Signal(str), Signal(bool, str)
    s_heard, s_talk, s_tap, s_stop = Signal(str), Signal(bool, object), Signal(), Signal()
    s_said, s_trouble, s_understood = Signal(str), Signal(str), Signal(str)
    s_setup = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._reply = threading.Event()
        self._yes = False
        self.waiting = False

    def status(self, text): self.s_status.emit(text)
    def step(self, text, how): self.s_step.emit(text, how)
    def understood(self, request): self.s_understood.emit(request)
    def target(self, rect, label): self.s_target.emit(rect, label)
    def marks(self, elements): self.s_marks.emit(list(elements))
    def partial(self, text): self.s_partial.emit(text)
    def finish(self, ok, text): self.s_finish.emit(ok, text)

    def ask(self, question: str) -> bool:
        self._reply.clear()
        self._yes, self.waiting = False, True
        self.s_ask.emit(question)
        self._reply.wait(60)  # silence means no
        self.waiting = False
        return self._yes

    def reply(self, yes: bool) -> None:
        self._yes = yes
        self._reply.set()


class App(QObject):
    def __init__(self, cfg: Config) -> None:
        super().__init__()
        self.cfg = cfg
        self.bridge = b = Bridge()
        self.eye = Eye()
        self.sky = Sky()
        self.bar = Bar()
        self.apps = Apps(HOME / "apps.json")
        self.skills = Skills(HOME / "skills.json")
        self.journal = Journal(HOME / "journal.jsonl" if cfg.journal else None)
        logging.getLogger("swoop").addHandler(Handler(self.journal))
        self.agent = Agent(cfg, self.eye, self.apps, None, self.skills, b, journal=self.journal)
        self.ears = voice.Ears(cfg.voice_model, cfg.language, cfg.mic)
        self.mouth = voice.Mouth()
        self.by_voice = False
        self.hints = ""
        self.welcome: Welcome | None = None
        self.round = 0  # which recording is the latest
        self.loading = threading.Lock()
        self.choice = 0  # which choice of a model is the latest

        b.s_step.connect(self.bar.step)
        b.s_status.connect(self.bar.status)
        b.s_understood.connect(self.bar.understood)
        b.s_target.connect(self._target)
        b.s_marks.connect(self.sky.mark)
        b.s_partial.connect(self._partial)
        b.s_ask.connect(self._ask)
        b.s_finish.connect(self._finish)
        b.s_heard.connect(self._heard)
        b.s_said.connect(self._said)
        b.s_talk.connect(self._talk)
        b.s_tap.connect(self.bar.tap)
        b.s_stop.connect(self._stop)
        b.s_trouble.connect(self._trouble)
        b.s_setup.connect(self._welcome)
        self.bar.offers = self._offers
        self.bar.asked.connect(self._typed)
        self.bar.stopped.connect(self._stop)
        self.bar.answered.connect(self._answer)
        self.bar.opened.connect(self._prepare)
        self.bar.settings.connect(self.open_settings)
        self.bar.leave.connect(QApplication.quit)

        self.keys = Keys(cfg.talk_key, self._talk_key, b.s_tap.emit, b.s_stop.emit, self._touch)
        self.keys.start()
        self.meter = QTimer(self, interval=33)
        self.meter.timeout.connect(self._level)
        self._tray()
        self.bar.show()
        self.redraw = QTimer(self, interval=500, singleShot=True)  # a new monitor comes with several events
        self.redraw.timeout.connect(self._screens)
        qt = QApplication.instance()
        for changed in (qt.screenAdded, qt.screenRemoved, qt.primaryScreenChanged):
            changed.connect(lambda *_: self.redraw.start())
        self._watch_screens()
        threading.Thread(target=self._load, daemon=True, name="load").start()

    def _watch_screens(self) -> None:
        self.watched = [s for s in QApplication.screens()]
        for s in self.watched:
            s.geometryChanged.connect(self.redraw.start)
            s.availableGeometryChanged.connect(self.redraw.start)

    def _screens(self) -> None:
        """Another resolution, or a monitor came or went."""
        for s in self.watched:
            try:
                s.geometryChanged.disconnect(self.redraw.start)
                s.availableGeometryChanged.disconnect(self.redraw.start)
            except (RuntimeError, TypeError):  # that one is gone
                pass
        self._watch_screens()
        self.sky.rebuild()
        self.bar.settle()
        self.bar._place()

    def _trouble(self, text: str) -> None:
        if self.bridge.waiting:  # the question stays, with its buttons
            self.bar.caption = f"{self.bar.question} ({text})"
            self.bar._place()
        else:
            self.bar.say(text, False)

    # -- starting --------------------------------------------------------------

    def _load(self, again: bool = False) -> None:
        """again: Ollama was not there the last time. Look quietly whether it is now."""
        if again and not self.loading.acquire(blocking=False):
            return
        try:
            self._load_model(again)
        finally:
            if again:
                self.loading.release()

    def _load_model(self, again: bool) -> None:
        if not again:  # hearing does not wait for the model
            threading.Thread(target=self._load_ears, daemon=True, name="ears").start()
        here = installed(self.cfg.ollama)
        if here is None and not again and start_ollama(self.cfg.ollama):  # installed, and only not running yet
            here = installed(self.cfg.ollama)
        name = models.pick(here or [], self.cfg.model)
        if name not in (here or []):
            if not again:
                self.bridge.s_setup.emit()
            return
        self.choice += 1
        mine = self.choice
        planner = trial.planner(self.cfg, name, self.bridge.s_trouble.emit, lambda: mine != self.choice)
        if mine == self.choice:
            self.agent.planner = planner
            planner.warm(self.eye.look())

    def _welcome(self) -> None:
        """Something is missing. A window that gets it, instead of a line about a terminal."""
        if not self.welcome:  # one only: it may still be downloading
            self.welcome = Welcome(self.cfg, self.ears)
            self.welcome.model.connect(self._use_model)
            self.welcome.speech.connect(self._use_ears)
        self.welcome.show()
        self.welcome.raise_()
        self.welcome.activateWindow()

    def _use_model(self, name: str) -> None:
        self.cfg.model = name
        self.cfg.save()
        if self.agent.planner and self.agent.planner.model == name:
            return
        threading.Thread(target=self._load_model, args=(True,), daemon=True, name="load").start()

    def _use_ears(self, name: str, language: str) -> None:
        def work():
            try:
                self.ears.change(name, language)
            except Exception as e:  # the ones there were go on
                log.warning("speech recognition: %s", e)
                self.bridge.s_trouble.emit(f"I couldn’t get that speech recognition. {self.ears.trouble}")
                return
            self.cfg.voice_model, self.cfg.language = name, language
            self.cfg.save()
        threading.Thread(target=work, daemon=True, name="ears").start()

    def _load_ears(self) -> None:
        self.ears.ready()
        if self.ears.missing():  # which one, and in which language, is for the person to say
            self.bridge.s_setup.emit()
            return
        try:
            self.ears.load()
        except Exception as e:
            log.warning("no speech recognition: %s", e)

    def _tray(self) -> None:
        pix = QPixmap(64, 64)
        pix.fill("transparent")
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen("transparent")
        p.setBrush(look.INK)
        p.drawRoundedRect(0, 0, 64, 64, 18, 18)
        look.eye(p, QPointF(32, 32), 20)
        p.end()
        self.icon = QIcon(pix)
        QApplication.setWindowIcon(self.icon)
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip(f"Swoop. Hold {self.cfg.talk_key} to talk, tap it to type.")
        self.menu = QMenu()
        self.menu.addAction("Ask Swoop", lambda: self.bar.type())
        self.menu.addAction("What can I say?", lambda: self.bar.type(12))
        setup = self.menu.addAction("Finish setting up", self._welcome)
        self.menu.aboutToShow.connect(lambda: setup.setVisible(not self.agent.planner))
        self.menu.addAction("Settings", self.open_settings)
        self.menu.addAction("What happened (log)", self.open_log)
        self.menu.addSeparator()
        self.menu.addAction("Quit Swoop", QApplication.quit)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda why: self.bar.type() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    # -- asking ----------------------------------------------------------------

    def _prepare(self) -> None:
        """The person has started to ask. Read the screen into the model's cache meanwhile."""
        if not self.agent.planner:
            threading.Thread(target=self._load, args=(True,), daemon=True, name="load").start()

        def work():
            front = api.window(self.bar.previous) if self.bar.previous else None
            snap = self.eye.around(self.eye.look(window=front))
            self.hints = voice.hints([e.name for e in snap.elements if e.role != "field"])
            planner = self.agent.planner
            if planner and not self.agent.busy.locked():
                planner.warm(snap, self.agent.talk.story())
        threading.Thread(target=work, daemon=True, name="prepare").start()

    def _typed(self, text: str) -> None:
        self.by_voice = False
        self._go(text)

    def _offers(self, text: str) -> list[tuple[str, str, str]]:
        front = api.window(self.bar.previous) if self.bar.previous else None
        return commands.offers(text, front.app if front else "", front.title if front else "")

    def _go(self, text: str) -> None:
        if commands.HELP.fullmatch(reflex.clean(text).strip(" .?!")):
            self.bar.type(12)
            return
        self.bar.work(text)
        threading.Thread(target=self.agent.run, args=(text, self.bar.previous), daemon=True, name="run").start()

    def _touch(self, down: bool) -> None:
        """People talk as they press the key. Waiting to see whether it is a tap used to cost the first word."""
        try:
            self.ears.start() if down else self.ears.drop()
        except Exception as e:
            log.warning("microphone: %s", e)

    def _talk_key(self, on: bool) -> None:
        """In the key's own thread: the recording is handed over at once, because they may press again."""
        self.bridge.s_talk.emit(on, None if on else self.ears.detach())

    def _talk(self, on: bool, take=None) -> None:
        if on:
            self.mouth.hush()
            if self.agent.busy.locked() and not self.bridge.waiting:
                self.agent.stop("you started to talk")  # talking over it means: not that
            if not self.bridge.waiting:
                self.bar.listen()
                self._prepare()
            try:
                self.ears.start(self.bridge.s_heard.emit, self.hints)
            except Exception as e:
                log.warning("microphone: %s", e)
                self._trouble("I can’t use the microphone. Check Windows’ microphone privacy setting.")
                return
            self.round += 1
            self.meter.start()
            return
        self.meter.stop()
        self.bar.level = 0
        mine = self.round
        if not take:
            return  # it never opened, and that was said already

        def work():
            try:
                text = self.ears.finish(self.hints, take)
            except Exception as e:
                log.warning("hearing: %s", e)
                if mine == self.round:
                    self.bridge.s_trouble.emit(str(e) if isinstance(e, LookupError) else "I couldn’t hear that.")
                return
            late = mine != self.round  # they talk again already, and that is what counts
            self.journal.write("heard", text=text or "(nothing)", dropped=late or None)
            if not late:
                self.bridge.s_said.emit(text)
        threading.Thread(target=work, daemon=True, name="hear").start()

    def _heard(self, text: str) -> None:
        if self.bar.mode == "listening":
            self.bar.caption = text
            self.bar._place()

    def _said(self, text: str) -> None:
        if self.bridge.waiting:
            yes = reflex.answer(text)
            # A yes out loud is never enough for what can't be undone.
            if yes is not None and not (yes and "undone" in self.bar.caption):
                self._answer(yes)
            return
        if not text:
            self.bar.rest()
            return
        self.by_voice = True
        self._go(text)

    def _level(self) -> None:
        self.bar.level += (self.ears.level - self.bar.level) * 0.5

    # -- events from the agent -------------------------------------------------

    def _target(self, rect, label: str) -> None:
        self.sky.dive(self.bar.eye_center(), rect, label)
        k = self.bar.devicePixelRatioF()
        self.bar.glance((rect[0] + rect[2]) / 2 / k, (rect[1] + rect[3]) / 2 / k)

    def _partial(self, text: str) -> None:
        self.bar.caption = text
        self.bar._place()

    def _ask(self, question: str) -> None:
        self.bar.ask(question)
        if self.by_voice and self.cfg.speak:
            self.mouth.say(question)

    def _answer(self, yes: bool) -> None:
        self.bridge.reply(yes)
        self.bar._mode("working")

    def _finish(self, ok: bool, text: str) -> None:
        if self.bar.mode == "listening":
            return  # they are already saying the next thing
        self.bar.say(text, ok)
        # Out loud only what they can't see for themselves: an answer, or a problem.
        if self.by_voice and self.cfg.speak and text not in ("Okay.", "Stopped.") and (self.agent.turn.answered or not ok or text.endswith("?")):
            self.mouth.say(text)

    def _stop(self) -> None:
        self.mouth.hush()
        if self.agent.busy.locked():
            self.agent.stop()
            self.bridge.reply(False)
        elif self.agent.choices:
            self.agent._clear()

    def open_log(self) -> None:
        from ..journal import readable

        page = HOME / "journal.txt"
        page.write_text(readable(self.journal.requests(100)) or "Nothing yet.", "utf-8")
        api.ctypes.windll.shell32.ShellExecuteW(None, "open", "notepad.exe", f'"{page}"', None, 1)

    # -- settings --------------------------------------------------------------

    def open_settings(self) -> None:
        d = QDialog()
        d.setWindowTitle("Swoop settings")
        d.setMinimumWidth(420)
        d.setStyleSheet("QDialog{background:#111113} QLabel,QCheckBox{color:#F7F7F8;font:14px 'Segoe UI Variable Text'}"
                        "QPushButton{background:#1D1D20;color:#F7F7F8;border:1px solid #3A3A3F;border-radius:7px;padding:6px 10px;"
                        "font:14px 'Segoe UI Variable Text'}" + BOX +
                        "QPushButton#save{background:#F7F7F8;color:#111113;border:none;font-weight:600}"
                        "QPushButton:focus,QCheckBox:focus{border:1px solid #F7F7F8}")
        form = QFormLayout()
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(18)

        def choose(options: list[tuple[str, str]], now: str) -> QComboBox:
            box = QComboBox()
            for text, value in options:
                box.addItem(text, value)
            if box.findData(now) < 0:  # unplugged, or Ollama is off. Saving must not change it
                box.addItem(f"{now} (not found now)", now)
            box.setCurrentIndex(max(0, box.findData(now)))
            return box

        def tick(text: str, now: bool) -> QCheckBox:
            box = QCheckBox(text)
            box.setChecked(now)
            return box
        here = installed(self.cfg.ollama) or []
        model, hearing = BrainBox(self.cfg.model), EarBox(self.cfg.voice_model, self.cfg.language)
        model.offer(here)
        try:
            mics = list(dict.fromkeys(name for _, name in self.ears.microphones()))
        except Exception:
            mics = []
        mic = choose([("Windows default", "")] + [(m, m) for m in mics], self.cfg.mic)
        key = choose([(k.capitalize(), k) for k in TALK_KEYS], self.cfg.talk_key)
        speak = tick("Answer out loud when I ask out loud", self.cfg.speak)
        quiet = tick("Press buttons without moving my mouse", self.cfg.quiet_hands)
        sight = tick("Ask before clicking something found by sight", self.cfg.confirm_sight)
        learn = tick("Remember what worked, to be faster next time", self.cfg.learn)
        form.addRow("Model", model)
        form.addRow("Speech", hearing)
        form.addRow("Microphone", mic)
        form.addRow("Talk key", key)
        start = tick("Start Swoop with Windows", startup.on())
        for box in (speak, quiet, sight, learn, start):
            form.addRow("", box)
        forget = QPushButton(f"Forget {len(self.skills.items)} learned skills")
        forget.setEnabled(bool(self.skills.items))

        def clear():
            self.skills.items.clear()
            self.skills.save()
            forget.setText("Forgotten")
            forget.setEnabled(False)
        forget.clicked.connect(clear)
        form.addRow("", forget)
        save = QPushButton("Save")
        save.setObjectName("save")
        save.clicked.connect(d.accept)
        layout = QVBoxLayout(d)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(18)
        layout.addLayout(form)
        layout.addWidget(QLabel("Hold the talk key to speak, tap it to type. Esc twice stops everything."))
        layout.addWidget(save)
        if not d.exec():
            return
        c = self.cfg
        c.mic, c.talk_key = mic.currentData(), key.currentData()
        c.speak, c.quiet_hands, c.confirm_sight, c.learn = (b.isChecked() for b in (speak, quiet, sight, learn))
        c.save()
        if start.isChecked() != startup.on():
            try:
                startup.put(start.isChecked())
            except OSError as e:
                log.warning("start with Windows: %s", e)
                self._trouble("Windows didn’t let me change what starts with it.")
        self.ears.mic = c.mic
        self.keys.talk = TALK_KEYS[c.talk_key]
        self.tray.setToolTip(f"Swoop. Hold {c.talk_key} to talk, tap it to type.")
        self._other_choice(here, model.value() if model.value() or model.box.currentData() == "" else c.model, *hearing.value())

    def _other_choice(self, here: list[str], model: str, voice_model: str, language: str) -> None:
        """Chosen in the settings. What isn't here yet is fetched in the setup window, where one can watch it."""
        name = model or models.best(machine.read()).name
        get_model = model != self.cfg.model and name not in here
        other_ears = (voice_model, language) != (self.cfg.voice_model, self.cfg.language)
        get_ears = other_ears and not speech.where(speech.pick(voice_model, language))
        if get_model or get_ears:
            self._welcome()
            self.welcome.models = here
            self.welcome.choose(model, voice_model, language)
        if get_model:
            self.welcome.get_model()
        elif model != self.cfg.model:
            self._use_model(model)
        if get_ears:
            self.welcome.get_speech()
        elif other_ears:
            self._use_ears(voice_model, language)


def main(cfg: Config) -> int:
    # A second copy would fight the first one over the keyboard.
    api.kernel32.CreateMutexW(None, False, "Local\\Swoop")
    if api.ctypes.get_last_error() == 183:
        api.box("Swoop is already running. It is the thin line at the bottom of the screen.\n\nHold the talk key (Right Ctrl, unless you changed it) to talk, tap it to type.")
        return 1
    api.ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Swoop")  # its own icon, not Python's
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName("Swoop")
    qt.setQuitOnLastWindowClosed(False)
    app = App(cfg)
    code = qt.exec()
    app.agent.stop("Swoop was closed")
    app.tray.hide()
    # A window that hangs must not keep the thread that reads it, and with it Swoop, alive: the next start would find it running.
    sys.stdout and sys.stdout.flush()
    os._exit(code)
