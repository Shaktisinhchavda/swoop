"""What Swoop draws over the desktop: the dive to a target, its marks and the numbers.

Clicks go straight through it, and it is left out of screenshots.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..win import api
from . import look

DIVE, HOLD, FADE = 0.20, 0.7, 0.25


class Overlay(QWidget):
    """One per screen."""

    def __init__(self, screen) -> None:
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.area = screen.geometry()
        self.k = screen.devicePixelRatio()
        # A window the exact size of the screen counts as a full-screen app and silences notifications.
        self.setGeometry(self.area.adjusted(0, 0, 0, -1))
        self.start: QPointF | None = None
        self.goal: QRectF | None = None
        self.label = ""
        self.t0 = 0.0
        self.numbers: list[tuple[QRectF, str]] = []
        self.timer = QTimer(self, interval=16)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, _) -> None:
        api.hide_from_capture(int(self.winId()))

    def local(self, rect: tuple[int, int, int, int]) -> QRectF:
        """Physical screen pixels to this widget's own."""
        left, top, right, bottom = rect
        ox, oy = self.area.x(), self.area.y()
        return QRectF((left - ox) / self.k, (top - oy) / self.k, (right - left) / self.k, (bottom - top) / self.k)

    def holds(self, rect) -> bool:
        return QRectF(self.rect()).contains(self.local(rect).center())

    def dive(self, start: QPointF, rect, label: str) -> None:
        goal = self.local(rect)
        self.start = self.goal.center() if self.goal and time.monotonic() - self.t0 < DIVE + HOLD else start
        self.goal, self.label, self.t0 = goal, label, time.monotonic()
        self.show()
        self.raise_()
        self.timer.start()

    def mark(self, elements) -> None:
        self.numbers = [(self.local(e.rect), str(e.id)) for e in elements if self.holds(e.rect)]
        if self.numbers:
            self.show()
            self.raise_()
        self.update()
        if not self.numbers and not self.goal:
            self.hide()

    def _tick(self) -> None:
        if self.goal and time.monotonic() - self.t0 > DIVE + HOLD + FADE:
            self.goal = None
            self.timer.stop()
            if not self.numbers:
                self.hide()
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.goal:
            self._paint_dive(p, time.monotonic() - self.t0)
        for box, n in self.numbers:
            self._chip(p, box, n)

    def _paint_dive(self, p: QPainter, t: float) -> None:
        """Swoop's own pointer flies to the target and taps it. The person's stays where it is."""
        a, b = self.start, self.goal.center()
        fade = 1 - max(0.0, (t - DIVE - HOLD) / FADE)
        go = look.ease(t / DIVE)
        at = QPointF(a.x() + (b.x() - a.x()) * go, a.y() + (b.y() - a.y()) * go - 26 * math.sin(math.pi * go))
        since = (t - DIVE * 0.9) / 0.42
        if since > 0:
            box = self.goal.adjusted(-3, -3, 3, 3)
            edge = min(9.0, box.height() / 2)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if box.width() < 900 and box.height() < 500:
                for pen in (QPen(look.alpha(look.INK, 0.55 * fade), 4), QPen(look.alpha(look.WHITE, 0.95 * fade), 1.8)):
                    p.setPen(pen)
                    p.drawRoundedRect(box, edge, edge)
            if since < 1:  # the tap
                r = 6 + 24 * (1 - (1 - since) ** 3)
                p.setPen(QPen(look.alpha(look.INK, 0.35 * (1 - since)), 4.5))
                p.drawEllipse(b, r, r)
                p.setPen(QPen(look.alpha(look.WHITE, 1 - since), 2.2))
                p.drawEllipse(b, r, r)
        size = 1 - 0.14 * math.sin(math.pi * max(0.0, min(1.0, since * 1.6)))
        p.save()
        p.translate(at)
        p.scale(size, size)
        pointer = QPainterPath(QPointF(0, 0))
        for x, y in ((0, 19), (5.2, 14.6), (13.2, 14.2)):
            pointer.lineTo(x, y)
        pointer.closeSubpath()
        pen = QPen(look.alpha(look.WHITE, fade), 2.4)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(look.alpha(look.INK, fade))
        p.drawPath(pointer)
        p.restore()

    def _chip(self, p: QPainter, box: QRectF, n: str) -> None:
        font = look.text_font(12, QFont.Weight.DemiBold)
        p.setFont(font)
        w = max(20.0, p.fontMetrics().horizontalAdvance(n) + 10)
        x = min(max(box.left() - 6, 2), self.width() - w - 2)
        y = min(max(box.top() - 8, 2), self.height() - 22)
        chip = QRectF(x, y, w, 19)
        p.setPen(QPen(QColor(17, 21, 27, 200), 1.5))
        p.setBrush(look.WHITE)
        p.drawRoundedRect(chip, 5, 5)
        p.setPen(look.INK)
        p.drawText(chip, Qt.AlignmentFlag.AlignCenter, n)


class Sky:
    """All the overlays together."""

    def __init__(self) -> None:
        self.sheets = [Overlay(s) for s in QGuiApplication.screens()]

    def rebuild(self) -> None:
        """For other screens than before."""
        for sheet in self.sheets:
            sheet.hide()
            sheet.deleteLater()
        self.sheets = [Overlay(s) for s in QGuiApplication.screens()]

    def dive(self, start, rect, label: str) -> None:
        for sheet in self.sheets:
            if sheet.holds(rect):
                sheet.dive(QPointF(sheet.mapFromGlobal(start)), rect, label)
                return

    def mark(self, elements) -> None:
        for sheet in self.sheets:
            sheet.mark(elements)
