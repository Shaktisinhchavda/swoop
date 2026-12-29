"""Draw the icon for the shortcuts: uv run python scripts/icon.py"""
import io
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QPointF
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication

from swoop.ui import look

app = QApplication(["icon", "-platform", "offscreen"])
pix = QPixmap(256, 256)
pix.fill("transparent")
p = QPainter(pix)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
p.setPen("transparent")
p.setBrush(look.INK)
p.drawRoundedRect(4, 4, 248, 248, 70, 70)
look.eye(p, QPointF(128, 128), 80)
p.end()
buf = QBuffer()
buf.open(QBuffer.OpenModeFlag.WriteOnly)
pix.save(buf, "PNG")
image = Image.open(io.BytesIO(bytes(buf.data())))
image.save(Path(__file__).parents[1] / "swoop/ui/swoop.ico", sizes=[(n, n) for n in (16, 20, 24, 32, 48, 64, 128, 256)])
