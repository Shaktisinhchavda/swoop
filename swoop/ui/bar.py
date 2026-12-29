"""The handle at the bottom of the screen, and the pill it opens into.

It is on top of whatever the person is doing, so it takes no more room than its words need,
rests as a thin line, and is gone while something fills the screen.
The window itself never changes size: moving and resizing a transparent window every frame
is what makes it flicker. The pill is painted inside it, and clicks fall through the rest.
"""

from __future__ import annotations

import math
import os
import random
import time

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QCursor, QFont, QFontMetricsF, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLineEdit, QMenu, QWidget

from ..win import api
from . import look

TALL = 46  # the pill with one line in it
MOST = 460  # and never wider than this
LEFT, RIGHT = 50, 20  # what lies beside the words: the eye, and air
LINE, ROW = 22, 32
PAD = 40  # room for the shadow
VIEW = 520  # the window
HANDLE = (48.0, 5.0)
MEDIUM = QFont.Weight.Medium


class Spring:
    """Moves to its goal quickly and without a jolt, whatever the frame rate."""

    def __init__(self, value: float, speed: float = 16.0) -> None:
        self.value = self.goal = value
        self.speed, self.pace = speed, 0.0

    def step(self, dt: float) -> float:
        # Critically damped: as fast as it can be without overshooting.
        w, x = self.speed, self.value - self.goal
        k = (self.pace + w * x) * dt
        e = math.exp(-w * dt)
        self.pace, self.value = (self.pace - w * k) * e, self.goal + (x + k) * e
        return self.value

    @property
    def still(self) -> bool:
        return abs(self.value - self.goal) < 0.002 and abs(self.pace) < 0.02


class Bar(QWidget):
    asked = Signal(str)
    stopped = Signal()
    answered = Signal(bool)
    opened = Signal()
    settings = Signal()
    leave = Signal()
    talk = Signal(bool)

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setWindowTitle("Swoop")
        self.mode = "idle"  # idle, typing, listening, working, asking, said
        self.caption = ""
        self.detail = ""
        self.steps: list[tuple[str, str, float]] = []
        self.level = 0.0
        self.levels = [0.0] * 5
        self.ok = True
        self.request = ""  # what this run is about
        self.open = Spring(0.0, 19)  # 0 only the handle, 1 the whole pill
        self.wide, self.high = Spring(120, 22), Spring(TALL, 22)
        self.lids, self.done, self.pupil, self.warm = Spring(1.0, 18), Spring(0.0, 16), Spring(1.0, 18), Spring(0.0, 14)
        self.near, self.there = Spring(0.0, 16), Spring(1.0, 12)  # the pointer is close; the handle is shown at all
        self.gx, self.gy = Spring(0.0, 15), Spring(0.0, 15)
        self.offers = lambda text: []  # what could be said now: (words, what it does, keys)
        self.hints: list[tuple[str, str, str]] = []
        self.pick, self.rows = -1, 5
        self.last = time.monotonic()
        self.look_at: QPointF | None = None
        self.look_until = 0.0
        self.blink_at = time.monotonic() + 3
        self.shut = 0.0
        self.changed = 0.0  # when the words last changed
        self.full_at = 0.0
        self.previous = 0  # the window that had the keyboard when they began to ask
        self.front, self.over = 0, None  # the last window that was not ours, and what is in front now
        self.close_at = 0.0
        self.drag: QPoint | None = None
        self.dragged = False
        self.question, self.asked_at = "", 0.0
        self.moved = False  # they put it somewhere else
        self.settle()
        self.input = QLineEdit(self)
        self.input.setPlaceholderText("What should I do?")
        self.input.setFont(look.text_font(15, MEDIUM))
        self.input.setStyleSheet("QLineEdit{background:transparent;border:none;color:#F7F7F8;selection-background-color:#F7F7F8;"
                                 "selection-color:#0C0C0E;}")
        self.input.returnPressed.connect(self._send)
        self.input.textEdited.connect(self._suggest)
        self.input.installEventFilter(self)
        self.input.hide()
        self.clock = QTimer(self, interval=16)
        self.clock.setTimerType(Qt.TimerType.PreciseTimer)
        self.clock.timeout.connect(self._tick)
        self.clock.start()
        self._place()

    def settle(self) -> None:
        """The middle of the lower edge, or where they dragged it as long as that is still on a screen."""
        spot = self.anchor.toPoint() if self.moved else None
        if spot is None or not any(s.geometry().contains(spot) for s in QGuiApplication.screens()):
            area = QGuiApplication.primaryScreen().availableGeometry()
            self.anchor, self.moved = QPointF(area.center().x(), area.bottom() - 10), False

    def closeEvent(self, e) -> None:
        e.ignore()  # Alt+F4 while it has the keyboard: there is a menu to quit

    def changeEvent(self, e) -> None:
        # They went on with something else. What is half written stays.
        if e.type() == QEvent.Type.ActivationChange and self.mode == "typing" and not self.isActiveWindow() and time.monotonic() - self.changed > 0.6 and not self.input.text():
            self.rest()
        super().changeEvent(e)

    def showEvent(self, _) -> None:
        if not self.visible_in_capture:
            api.hide_from_capture(int(self.winId()))

    visible_in_capture = False  # only for taking pictures of Swoop itself

    # -- states ----------------------------------------------------------------

    def _remember_front(self) -> None:
        self._watch_front()
        self.previous = self.front

    def _watch_front(self) -> None:
        """A click on the line or the tray makes us or the taskbar the front window. What is meant is the one before."""
        front = api.foreground()
        if front and front.pid != os.getpid() and front.cls not in api.TASKBAR:
            self.front = front.hwnd
        self.over = front

    def tap(self) -> None:
        """The talk key, only touched: open, and a second time close again."""
        if self.mode == "typing" and self.isActiveWindow() and not self.input.text():
            self.rest()
        else:
            self.type()

    def type(self, rows: int = 5) -> None:
        """Open for typing and take the keyboard. rows: how many suggestions to show."""
        if self.mode in ("working", "asking"):
            return
        self._remember_front()
        self.input.clear()
        self.rows = rows
        self._suggest("")
        self._mode("typing")
        self.show()
        api.activate(int(self.winId()), 0.4)
        self.input.setFocus()
        self.opened.emit()

    def _suggest(self, text: str) -> None:
        self.pick = -1
        self.hints = self.offers(text)
        self._place()
        self.update()

    def _shown(self) -> list[tuple[int, tuple[str, str, str]]]:
        """The suggestions in view, with their places in the whole list."""
        first = max(0, min(self.pick - self.rows + 2, len(self.hints) - self.rows))
        return list(enumerate(self.hints))[first:first + self.rows]

    def eventFilter(self, of, e) -> bool:
        if of is self.input and e.type() == QEvent.Type.KeyPress and self.hints:
            if e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                step = 1 if e.key() == Qt.Key.Key_Down else -1
                self.pick = max(-1, min(len(self.hints) - 1, self.pick + step))
                self.update()
                return True
            if e.key() == Qt.Key.Key_Tab:  # take the words, to change them
                self.input.setText(self.hints[max(0, self.pick)][0])
                self._suggest(self.input.text())
                return True
        return super().eventFilter(of, e)

    def listen(self) -> None:
        self._remember_front()
        self.caption = ""
        self._mode("listening")

    def work(self, request: str) -> None:
        self.caption, self.request, self.detail, self.steps = request, request, "", []
        self._mode("working")

    def ask(self, question: str) -> None:
        self.caption = self.question = question
        self.asked_at = time.monotonic()
        self._mode("asking")
        api.activate(int(self.winId()), 0.4)  # so Enter and Esc answer it
        self.setFocus()

    def say(self, text: str, ok: bool) -> None:
        self.caption, self.ok = text, ok
        self._mode("said")
        self.close_at = time.monotonic() + min(12, 1.5 + len(text) * 0.045 + (0 if ok else 1.5))

    def status(self, text: str) -> None:
        self.detail = text

    def understood(self, request: str) -> None:
        """A follow-up, in full: so they can see what it was taken to mean."""
        self.caption = self.request = request
        self._place()

    def rest(self) -> None:
        self.steps = []
        self._mode("idle")
        if self.isActiveWindow() and self.previous:  # nobody can type into a thin line
            api.activate(self.previous, 0.3)

    def _mode(self, mode: str) -> None:
        self.mode = mode
        if not self.isVisible():
            self.show()
        self.input.setVisible(mode == "typing" and self.input.isVisible())
        self.close_at = 0.0
        self.changed = time.monotonic()
        self.last = max(self.last, time.monotonic() - 0.03)
        self.clock.setInterval(16)
        self._place()
        self.update()

    def step(self, text: str, how: str) -> None:
        self.steps = [*self.steps, (text, how, time.monotonic())][-5:]
        self.changed = time.monotonic()
        self._place()

    def glance(self, x: float, y: float) -> None:
        """Look at a point on the desktop."""
        self.look_at, self.look_until = QPointF(x, y), time.monotonic() + 0.9

    def eye_center(self) -> QPoint:
        return self.mapToGlobal(self._eye().toPoint())

    # -- geometry --------------------------------------------------------------

    def _words(self) -> str:
        if self.mode == "listening":
            return self.caption or "Listening"
        if self.mode == "working" and self.steps:  # one line: what it is doing now
            text = self.steps[-1][0]
            return text[:1].upper() + text[1:]
        return self.caption

    def _side(self) -> float:
        """Room on the right for what belongs to this mode."""
        return {"listening": 44, "working": 34, "asking": 142}.get(self.mode, 0)

    def _lines(self) -> list[str]:
        """The words, wrapped to at most six lines. While they change quickly, only one, and the newest of it."""
        fm = QFontMetricsF(look.text_font(15, MEDIUM))
        room, words = MOST - LEFT - RIGHT - self._side(), self._words()
        if self.mode in ("listening", "working"):
            side = Qt.TextElideMode.ElideLeft if self.mode == "listening" else Qt.TextElideMode.ElideRight
            return [fm.elidedText(words, side, room)]
        out, line = [], ""
        for word in words.split():
            word = fm.elidedText(word, Qt.TextElideMode.ElideRight, room)
            if line and fm.horizontalAdvance(line + " " + word) > room:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}".strip()
        out.append(line)
        return out if len(out) <= 6 else [*out[:5], out[5] + "…"]

    def _place(self) -> None:
        """How large the pill wants to be. The window only moves when it is dragged."""
        if self.mode == "typing":
            shown = len(self._shown())
            self.wide.goal, self.high.goal = MOST - 60, TALL + (shown * ROW + 14 if shown else 0)
        elif self.mode != "idle":
            lines = self._lines()
            fm = QFontMetricsF(look.text_font(15, MEDIUM))
            self.wide.goal = LEFT + max(fm.horizontalAdvance(t) for t in lines) + self._side() + RIGHT + 2
            self.high.goal = TALL + (len(lines) - 1) * LINE
        if self.open.value < 0.05:
            self.wide.value, self.high.value = self.wide.goal, self.high.goal
        x, y = self.anchor.x() - MOST / 2 - PAD, self.anchor.y() + PAD - VIEW
        if (self.x(), self.y()) != (round(x), round(y)) or self.height() != VIEW:
            self.setGeometry(round(x), round(y), MOST + 2 * PAD, VIEW)

    def _box(self) -> QRectF:
        """The pill itself, inside the window. It grows out of the handle."""
        o = max(0.0, min(1.0, self.open.value))
        w, h = HANDLE[0] + (self.wide.value - HANDLE[0]) * o, HANDLE[1] + (self.high.value - HANDLE[1]) * o
        return QRectF(self.width() / 2 - w / 2, VIEW - PAD - h, w, h)

    def _eye(self) -> QPointF:
        box = self._box()
        return QPointF(box.left() + min(26.0, box.width() / 2), box.bottom() - min(TALL, box.height()) / 2)

    def _reach(self) -> QRectF:
        """Where the handle can be clicked: more than the thin line it is."""
        return QRectF(self.width() / 2 - 46, VIEW - PAD - 16, 92, 26)

    # -- motion ----------------------------------------------------------------

    def _tick(self) -> None:
        now = time.monotonic()
        dt, self.last = min(0.05, now - self.last), now
        mouse = QPointF(self.mapFromGlobal(QCursor.pos()))
        if self.close_at and now > self.close_at and not self._box().contains(mouse):
            self.rest()
        idle = self.mode == "idle"
        if idle and now > self.full_at:  # nothing on top of a film or a game
            self.full_at = now + 0.6
            self._watch_front()
            self.there.goal = 0.0 if self.over and api.is_full(self.over.hwnd) and self._same_screen(self.over) else 1.0
        self.near.goal = float(idle and self.there.goal > 0 and self._reach().contains(mouse))
        self.open.goal = 0.0 if idle else 1.0
        lids, done, pupil, warm = {"typing": (1, 0, 1, 0), "listening": (1, 0, 1.15, 0), "working": (0.80, 0, 0.92, 0), "asking": (1, 0, 1.2, 1)}.get(
            self.mode, (1, 0, 1, 0) if idle else (1, float(len(self._lines()) == 1 and not self.caption.endswith("?")), 1, 0) if self.ok else (0.55, 0, 0.9, 1))
        if self.mode == "listening":
            loud = min(1.0, self.level * 11)
            pupil = 1.0 + 0.45 * loud
            self.levels = [*self.levels[1:], loud] if int(now * 25) != int((now - dt) * 25) else self.levels
        self.shut = 0.0
        if now > self.blink_at:
            t = (now - self.blink_at) / 0.17  # closes faster than it opens
            self.shut = min(1.0, t / 0.36) if t < 0.42 else max(0.0, 1 - (t - 0.42) / 0.58)
            if t >= 1:
                self.blink_at = now + (0.12 if random.random() < 0.14 else random.uniform(2.4, 6.5))
        for spring, goal in ((self.lids, lids), (self.done, done), (self.pupil, pupil), (self.warm, warm)):
            spring.goal = goal
        self._aim(now)
        moving = [self.open, self.wide, self.high, self.lids, self.done, self.pupil, self.warm, self.gx, self.gy, self.near, self.there]
        for spring in moving:
            spring.step(dt)
        ready = self.mode == "typing" and self.open.value > 0.9
        if ready != self.input.isVisible():
            self.input.setVisible(ready)
        if ready:
            box = self._box()
            self.input.setGeometry(round(box.left()) + LEFT - 2, round(box.bottom()) - TALL + 8, round(box.width()) - LEFT - RIGHT, TALL - 16)
            if not self.input.hasFocus() and self.isActiveWindow():
                self.input.setFocus()
        if idle and self.open.value < 0.002:  # at rest: no frames unless the handle itself changes
            self.clock.setInterval(60 if self.near.still and self.there.still else 16)
            if not (self.near.still and self.there.still):
                self.update(self._reach().adjusted(-4, -4, 4, 4).toAlignedRect())
        else:
            # Waiting for a letter or an answer, nothing moves: then a few frames are enough.
            calm = self.mode in ("typing", "asking", "said") and not self.shut and all(s.still for s in moving)
            self.clock.setInterval(60 if calm else 16)
            self.update()

    def _same_screen(self, win) -> bool:
        me = api.window(int(self.winId()))
        if not me:
            return True
        x, y = (me.rect[0] + me.rect[2]) // 2, me.rect[3] - PAD
        return win.rect[0] <= x < win.rect[2] and win.rect[1] <= y < win.rect[3]

    def _aim(self, now: float) -> None:
        """Look at the work, at the words being typed, or at the pointer."""
        eye = QPointF(self.eye_center())
        if now < self.look_until and self.look_at:
            aim, reach = self.look_at, 120.0
        elif self.mode == "working":
            aim, reach = QPointF(eye.x() + 90 * math.sin(now * 2.6), eye.y() - 60), 110.0  # reading the screen
        elif self.mode == "typing":
            aim, reach = QPointF(eye.x() + 60, eye.y() + 4), 80.0
        else:
            aim, reach = QPointF(QCursor.pos()), 380.0
        dx, dy = aim.x() - eye.x(), aim.y() - eye.y()
        far = math.hypot(dx, dy) or 1.0
        pull = min(1.0, far / reach)
        self.gx.goal, self.gy.goal = dx / far * pull, dy / far * pull

    # -- painting ----------------------------------------------------------------

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        now, o = time.monotonic(), max(0.0, min(1.0, self.open.value))
        if o < 0.35:
            self._paint_handle(p, 1 - o / 0.35)
        if o < 0.02:
            return
        body, seen = self._box(), min(1.0, o * 3)
        round_ = min(TALL / 2, body.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, max(1, round(3 * seen))))
        for i in range(17):  # a wide, soft shadow, cheaper than a blur: dense near the pill, nothing at its end
            g = 0.105 * i * i
            down = min(8.0, g * 0.6)  # it sinks as it widens, so that no edge shows under the pill
            p.drawRoundedRect(body.adjusted(-g, -g + down, g, g + down), round_ + g, round_ + g)
        p.setBrush(look.alpha(look.BODY, seen))
        p.drawRoundedRect(body, round_, round_)
        edge = body.adjusted(0.5, 0.5, -0.5, -0.5)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(look.alpha(look.LINE, seen), 1))
        p.drawRoundedRect(edge, round_ - 0.5, round_ - 0.5)
        if self.mode in ("listening", "working"):  # light runs along the edge
            strength = 0.35 + 0.65 * min(1.0, self.level * 11) if self.mode == "listening" else 0.75
            light = QConicalGradient(body.center(), -now * (110 if self.mode == "listening" else 200) % 360)
            for at, a in ((0, 1.0), (0.16, 0.0), (0.5, 0.0), (0.66, 0.0), (1, 1.0)):
                light.setColorAt(at, look.alpha(look.WHITE, a * strength * seen))
            p.setPen(QPen(QBrush(light), 1.5))
            p.drawRoundedRect(edge, round_ - 0.5, round_ - 0.5)
        shown = max(0.0, min(1.0, (o - 0.55) / 0.4))
        look.eye(p, self._eye(), 11.5, gaze=(self.gx.value, self.gy.value), lids=self.lids.value * (1 - self.shut), pupil=self.pupil.value,
                 done=max(0.0, self.done.value), warm=self.warm.value, opacity=shown)
        if shown <= 0 or self.mode == "idle":
            return
        clip = QPainterPath()
        clip.addRoundedRect(body, round_, round_)
        p.setClipPath(clip)
        p.setOpacity(shown)
        if self.mode == "typing":
            self._paint_hints(p)
            return
        self._paint_words(p, body, now)
        if self.mode == "listening":
            self._paint_voice(p, body)
        elif self.mode == "asking":
            self._paint_buttons(p)
        elif self.mode == "working":
            box = self._stop_box()
            hot = box.contains(QPointF(self.mapFromGlobal(QCursor.pos())))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(look.alpha(look.WHITE, 0.18 if hot else 0.08))
            p.drawEllipse(box)
            p.setBrush(look.alpha(look.WHITE, 1 if hot else 0.7))
            p.drawRoundedRect(QRectF(box.center().x() - 4, box.center().y() - 4, 8, 8), 2, 2)

    def _paint_handle(self, p: QPainter, strength: float) -> None:
        strength *= self.there.value
        if strength <= 0.01:
            return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 1))  # as good as nothing, but it can be clicked
        p.drawRoundedRect(self._reach(), 13, 13)
        near = self.near.value
        w, h = HANDLE[0] + 14 * near, HANDLE[1] + 1.5 * near
        line = QRectF(self.width() / 2 - w / 2, VIEW - PAD - h, w, h)
        p.setBrush(QColor(0, 0, 0, round((70 + 40 * near) * strength)))  # so that it shows on white as well
        p.drawRoundedRect(line.adjusted(-1, -1, 1, 1), h, h)
        p.setBrush(look.alpha(look.WHITE, (0.62 + 0.38 * near) * strength))
        p.drawRoundedRect(line, h / 2, h / 2)

    def _paint_words(self, p: QPainter, body: QRectF, now: float) -> None:
        lines, left = self._lines(), body.left() + LEFT
        fresh = min(1.0, (now - self.changed) / 0.16)
        p.setFont(look.text_font(15, MEDIUM))
        color = look.DIM if self.mode == "listening" and not self.caption else look.WHITE
        if self.mode == "working":  # a gleam passes over the words while it works
            x = left - 120 + (now * 260) % (body.width() + 240)
            gleam = QLinearGradient(x, 0, x + 120, 0)
            for at, a in ((0, 0.62), (0.5, 1.0), (1, 0.62)):
                gleam.setColorAt(at, look.alpha(look.WHITE, a * fresh))
            p.setPen(QPen(QBrush(gleam), 1))
        else:
            p.setPen(color)
        top = body.bottom() - TALL / 2 - LINE / 2 - (len(lines) - 1) * LINE + (3 * (1 - fresh) if self.mode == "working" else 0)
        p.save()  # the pill may still be growing to the size of its words
        p.setClipRect(QRectF(left, body.top(), body.width() - LEFT - max(10, self._side() + 6), body.height()), Qt.ClipOperation.IntersectClip)
        for i, line in enumerate(lines):
            p.drawText(QRectF(left, top + i * LINE, MOST, LINE), Qt.AlignmentFlag.AlignVCenter, line)
        p.restore()

    def _hint_row(self, i: int) -> QRectF:
        body = self._box()
        return QRectF(body.left() + 7, body.top() + 7 + i * ROW, body.width() - 14, ROW)

    def _paint_hints(self, p: QPainter) -> None:
        """What can be said here, and the keys that do the same."""
        shown = self._shown()
        mouse = QPointF(self.mapFromGlobal(QCursor.pos()))
        for i, (at, (words, _, keys)) in enumerate(shown):
            row = self._hint_row(i)
            chosen, hot = at == self.pick, row.contains(mouse)
            if chosen or hot:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(look.alpha(look.WHITE, 0.14 if chosen else 0.07))
                p.drawRoundedRect(row, 16, 16)
            p.setFont(look.text_font(14))
            p.setPen(look.alpha(look.WHITE, 1 if chosen or hot else 0.78))
            p.drawText(row.adjusted(16, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, words[:1].upper() + words[1:])
            p.setFont(look.text_font(12))
            p.setPen(look.alpha(look.WHITE, 0.42))
            p.drawText(row.adjusted(0, 0, -14, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, keys)
        if shown:
            y = self._box().bottom() - TALL
            p.setPen(QPen(look.LINE, 1))
            p.drawLine(QPointF(self._box().left() + 20, y), QPointF(self._box().right() - 20, y))

    def _paint_voice(self, p: QPainter, body: QRectF) -> None:
        """The last moments of the voice, newest on the right."""
        x, mid = body.right() - 48, body.bottom() - TALL / 2
        p.setPen(Qt.PenStyle.NoPen)
        for i, loud in enumerate(self.levels):
            h = 3 + 17 * loud
            p.setBrush(look.alpha(look.WHITE, 0.45 + 0.55 * loud))
            p.drawRoundedRect(QRectF(x + i * 6, mid - h / 2, 3, h), 1.5, 1.5)

    def _paint_buttons(self, p: QPainter) -> None:
        for i, (text, main) in enumerate((("No", False), ("Yes", True))):
            box = self._button(i)
            hot = box.contains(QPointF(self.mapFromGlobal(QCursor.pos())))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(look.alpha(look.WHITE, 1 if hot else 0.92) if main else look.alpha(look.WHITE, 0.20 if hot else 0.11))
            p.drawRoundedRect(box, 15, 15)
            p.setFont(look.text_font(14, QFont.Weight.DemiBold))
            p.setPen(look.INK if main else look.WHITE)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def _button(self, i: int) -> QRectF:
        body = self._box()
        return QRectF(body.right() - 8 - (2 - i) * 62, body.bottom() - TALL / 2 - 15, 58, 30)

    def _stop_box(self) -> QRectF:
        body = self._box()
        return QRectF(body.right() - 37, body.bottom() - TALL / 2 - 14, 28, 28)

    # -- input -----------------------------------------------------------------

    def _send(self) -> None:
        text = self.hints[self.pick][0] if 0 <= self.pick < len(self.hints) else self.input.text().strip()
        if text:
            self.asked.emit(text)
        else:
            self.rest()

    def keyPressEvent(self, e) -> None:
        if self.mode == "asking":
            if e.isAutoRepeat() or time.monotonic() - self.asked_at < 0.7:
                return  # that key was meant for whatever they were typing in
            # Tab and Enter can't slip through from whatever they were typing a moment ago.
            if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_N):
                self.answered.emit(False)
            elif e.key() == Qt.Key.Key_Y:
                self.answered.emit(True)
        elif e.key() == Qt.Key.Key_Escape:
            self.rest()
        elif self.mode == "typing" and not self.input.isVisible():  # the pill is still growing, and they type already
            if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._send()
            elif e.key() == Qt.Key.Key_Backspace:
                self.input.backspace()
            elif e.text().isprintable() and e.text():
                self.input.insert(e.text())
                self._suggest(self.input.text())

    def mousePressEvent(self, e) -> None:
        pos = e.position()
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if self.mode == "idle" and not self._reach().contains(pos):
            return
        if self.mode == "asking":
            for i in (0, 1):
                if self._button(i).contains(pos):
                    self.answered.emit(bool(i))
                    return
        if self.mode == "typing":
            for i, (_, hint) in enumerate(self._shown()):
                if self._hint_row(i).contains(pos):
                    self.asked.emit(hint[0])
                    return
        if self.mode == "working" and self._stop_box().contains(pos):
            self.stopped.emit()
            return
        self.drag, self.dragged = e.globalPosition().toPoint(), False

    def mouseMoveEvent(self, e) -> None:
        if self.drag is not None:
            now = e.globalPosition().toPoint()
            if self.dragged or (now - self.drag).manhattanLength() > 5:
                self.anchor += QPointF(now - self.drag)
                self.drag, self.dragged = now, True
                self.moved = True
                self._place()

    def mouseReleaseEvent(self, e) -> None:
        if self.drag is not None and not self.dragged and self.mode in ("idle", "said"):
            self.type()
        elif self.dragged and self.mode == "idle" and self.isActiveWindow() and self.front:
            api.activate(self.front, 0.3)
        self.drag = None

    def contextMenuEvent(self, e) -> None:
        menu = QMenu(self)
        menu.addAction("Settings", self.settings.emit)
        menu.addAction("Quit Swoop", self.leave.emit)
        menu.exec(e.globalPos())
