"""Draw the README's picture of Swoop's states: uv run python scripts/picture.py. Nothing appears on the screen."""
import os
import time
from pathlib import Path

os.environ["QT_SCALE_FACTOR"] = "2"

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from swoop import commands
from swoop.ui import look
from swoop.ui.bar import Bar
from swoop.win import api

app = QApplication(["picture"])
Bar.show, Bar.isVisible = lambda self: None, lambda self: True  # drawn, and never shown
api.activate = lambda *a: True
api.foreground = lambda: None
bar = Bar()
bar.offers = lambda text: commands.offers(text, "brave", "Roses - YouTube - Brave")
STATES = [
    ("At rest: a thin line", lambda: bar.rest()),
    ("Listening", lambda: (bar.listen(), setattr(bar, "caption", "open spotify and play some daft punk"), bar._place())),
    ("Working", lambda: (bar.work("open spotify and play some daft punk"), bar.step('searched "daft punk" in Spotify', "reflex"))),
    ("It asks before anything that can't be undone", lambda: bar.ask("Press “Send”?")),
    ("Done, and it says what was done", lambda: bar.say("Playing “Get Lucky”.", True)),
    ("Typing instead, with what fits the app in front", lambda: (bar.rest(), bar._suggest(""), bar._mode("typing"))),
]
W, ROW = 860, 100
H = 760
sheet = QPixmap(W * 2, H * 2)
sheet.setDevicePixelRatio(2)
p = QPainter(sheet)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
sky = QLinearGradient(0, 0, W, H)
for at, color in ((0, "#DCE6EE"), (0.55, "#C9D5E3"), (1, "#E9DDD3")):
    sky.setColorAt(at, QColor(color))
p.fillRect(0, 0, W, H, sky)
y = 34
for i, (title, enter) in enumerate(STATES):
    enter()
    end = time.time() + 0.9
    while time.time() < end:
        bar.level = 0.07 if bar.mode == "listening" else 0
        bar.blink_at = time.monotonic() + 9
        app.processEvents()
        time.sleep(0.01)
    p.setFont(look.text_font(13))
    p.setPen(QColor("#4A5563"))
    p.drawText(QRectF(0, y - 18, W, 20), Qt.AlignmentFlag.AlignCenter, title)
    box = bar._box().adjusted(-34, -26, 34, 40)
    shot = bar.grab(box.toAlignedRect())
    p.drawPixmap(QPointF((W - box.width()) / 2, y - 14), shot)
    y += ROW if i else 62
p.end()
out = Path(__file__).parents[1] / "docs/states.png"
sheet.save(str(out))
print(out, out.stat().st_size // 1024, "KB", flush=True)
os._exit(0)
