"""Colours, type and the eye. Black, white and one warm tone for "careful": it sits on top of other people's designs."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

BODY = QColor(12, 12, 14, 246)
INK = QColor(12, 12, 14)
WHITE = QColor(247, 247, 248)
DIM = QColor(247, 247, 248, 128)
LINE = QColor(255, 255, 255, 28)
WARM = QColor(255, 176, 92)


def text_font(px: float, weight=QFont.Weight.Normal) -> QFont:
    f = QFont("Segoe UI Variable Text")
    f.setStyleHint(QFont.StyleHint.SansSerif)
    f.setPixelSize(round(px))
    f.setWeight(weight)
    return f


def alpha(color: QColor, a: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)) * color.alphaF())
    return c


def mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor.fromRgbF(*(max(0.0, min(1.0, x + (y - x) * t)) for x, y in zip(a.getRgbF(), b.getRgbF(), strict=True)))


def eye(p: QPainter, c: QPointF, r: float, *, gaze: tuple[float, float] = (0, 0), lids: float = 1.0, pupil: float = 1.0, done: float = 0.0,
        warm: float = 0.0, opacity: float = 1.0) -> None:
    """One white eye with a black pupil. gaze: where it looks, -1..1. lids: 1 open, 0 shut. pupil: its size, 1 is normal.
    done: 1 turns it into a tick. warm: 1 for a question or a problem."""
    if opacity <= 0:
        return
    p.save()
    p.setOpacity(p.opacity() * min(1.0, opacity))
    if done > 0.4:  # it closes, and the tick is drawn where it was
        go = min(1.0, (done - 0.4) / 0.6)
        a, b, d = (QPointF(c.x() + x * r, c.y() + y * r) for x, y in ((-0.62, 0.04), (-0.18, 0.48), (0.66, -0.46)))
        tick = QPainterPath(a)
        first = min(1.0, go / 0.35)
        tick.lineTo(a + (b - a) * first)
        if go > 0.35:
            tick.lineTo(b + (d - b) * ((go - 0.35) / 0.65))
        pen = QPen(mix(WHITE, WARM, warm), r * 0.22)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(tick)
        p.restore()
        return
    lids *= 1 - done / 0.4
    p.setPen(Qt.PenStyle.NoPen)
    white = QPainterPath()
    white.addEllipse(c, r, r * max(0.10, lids))
    p.setBrush(mix(WHITE, WARM, warm))
    p.drawPath(white)
    if lids > 0.25:
        p.setClipPath(white)
        far = min(1.0, math.hypot(*gaze))
        at = QPointF(c.x() + gaze[0] * r * 0.40, c.y() + gaze[1] * r * 0.36)
        size = r * 0.47 * pupil * (1 - 0.06 * far)
        p.setBrush(INK)
        p.drawEllipse(at, size, size)
        p.setBrush(WHITE)
        p.drawEllipse(at + QPointF(-size * 0.34, -size * 0.36), size * 0.24, size * 0.24)
    p.restore()


def ease(t: float) -> float:
    """A stoop: slow to tip over, then very fast."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t) if t < 0.4 else 1 - (1 - t) ** 2.4 * 1.03 if t < 1 else 1.0


def breathe(t: float) -> float:
    return 0.5 + 0.5 * math.sin(t)
