"""Screenshots for the vision model: one window, scaled to what a small model can afford."""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass


@dataclass
class Shot:
    jpeg: bytes
    origin: tuple[int, int]
    size: tuple[int, int]  # in physical pixels, before scaling

    @property
    def b64(self) -> str:
        return base64.b64encode(self.jpeg).decode()

    @property
    def pixels(self) -> tuple[int, int]:
        """Of the picture itself, after scaling."""
        from PIL import Image

        return Image.open(io.BytesIO(self.jpeg)).size

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        """A point in thousandths of the picture, in screen pixels."""
        x, y = min(max(x, 0), 1000), min(max(y, 0), 1000)
        return (round(self.origin[0] + x * (self.size[0] - 1) / 1000),
                round(self.origin[1] + y * (self.size[1] - 1) / 1000))


def grab(rect: tuple[int, int, int, int] | None = None, longest: int = 1024) -> Shot:
    import mss
    from PIL import Image

    with mss.mss() as sct:
        full = sct.monitors[0]
        if rect:
            left, top = max(rect[0], full["left"]), max(rect[1], full["top"])
            right = min(rect[2], full["left"] + full["width"])
            bottom = min(rect[3], full["top"] + full["height"])
            box = {"left": left, "top": top, "width": right - left, "height": bottom - top}
        if not rect or box["width"] < 32 or box["height"] < 32:
            box = sct.monitors[1]
        raw = sct.grab(box)
    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    scale = longest / max(img.size)
    if scale < 1:
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return Shot(out.getvalue(), (box["left"], box["top"]), (box["width"], box["height"]))
