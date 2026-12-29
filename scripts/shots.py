"""Draw every state of the interface to PNG files: uv run python scripts/shots.py <folder>"""
import sys
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from swoop import commands
from swoop.ui.bar import Bar
from swoop.ui.overlay import Overlay

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
app = QApplication([])
bar = Bar()
bar.offers = lambda text: commands.offers(text, "brave", "Roses - YouTube - Brave")
states = {
    "idle": lambda: bar.rest(),
    "listening": lambda: (bar.listen(), setattr(bar, "caption", "open spotify and play some daft"), setattr(bar, "level", 0.07), bar._place()),
    "working": lambda: (bar.work("open spotify and play some daft punk"), bar.status("Checking"), bar.step("opened spotify", "reflex"),
                        bar.step('searched "daft punk" in What do you want to play?', "model"), bar.step("clicked Play", "memory")),
    "asking": lambda: (bar.work("email asha"), bar.step('typed "asha@example.com" in To', "model"), setattr(bar, "caption", "Press “Send”?"), bar._mode("asking")),
    "typing": lambda: (bar.rest(), bar._suggest(""), bar._mode("typing")),
    "chosen": lambda: (bar.rest(), bar.input.setText("full"), bar._suggest("s"), setattr(bar, "pick", 1), bar._mode("typing")),
    "trouble": lambda: (bar.rest(), bar.say("Clicked Home. Still missing: press Save.", False)),
    "said": lambda: (bar.rest(), bar.say("Two shoes are in stock: Trail Runner at ₹4,999 and City Walker at ₹2,499. The second one is cheaper and ships tomorrow.", True)),
}
sheet = QPixmap(1180, 1400)
sheet.fill(QColor(196, 205, 214))
p = QPainter(sheet)
y = 10
for name, enter in states.items():
    enter()
    end = time.time() + 0.5
    while time.time() < end:
        if name == "listening":
            bar.level = 0.07
        app.processEvents()
        time.sleep(0.01)
    shot = bar.grab(bar._box().adjusted(-28, -24, 28, 28).toAlignedRect())
    shot.save(str(out / f"{name}.png"))
    p.drawPixmap(QPoint(10, y), shot)
    y += round(shot.height() / shot.devicePixelRatio()) + 6
screen = QGuiApplication.primaryScreen()
o = Overlay(screen)
k = o.k
o.numbers = [(o.local((round(x * k), round(60 * k), round((x + 90) * k), round(90 * k))), str(i)) for i, x in enumerate((640, 760, 880), 1)]
for i, t in enumerate((0.09, 0.4)):
    o.start, o.goal = QPointF(660, 330 + 260 * i), o.local((round(980 * k), round((190 + 260 * i) * k), round(1100 * k), round((224 + 260 * i) * k)))
    img = QPixmap(1180, 860)
    img.fill(QColor(0, 0, 0, 0))
    q = QPainter(img)
    q.setRenderHint(QPainter.RenderHint.Antialiasing)
    o._paint_dive(q, t)
    if not i:
        for box, n in o.numbers:
            o._chip(q, box, n)
    q.end()
    p.drawPixmap(0, 0, img)
p.end()
sheet.save(str(out / "sheet.png"))
