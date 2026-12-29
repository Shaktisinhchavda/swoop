"""How well a local model finds things by sight. Draws its own window, so nothing private is used.

    uv run python scripts/eval_sight.py qwen3-vl:4b-instruct
"""
import io
import sys
import time

from PIL import Image, ImageDraw, ImageFont

from swoop.planner import ModelError, Planner
from swoop.win.capture import Shot

W, H = 1920, 1080
img = Image.new("RGB", (W, H), "#f3f3f3")
d = ImageDraw.Draw(img)
font = ImageFont.truetype("segoeui.ttf", 20)
d.rectangle((0, 0, W, 48), fill="#ffffff")
d.text((20, 10), "Sketchpad", font=font, fill="#222")
spots = {}
for i, (name, color) in enumerate((("red", "#d92b2b"), ("green", "#2ba84a"), ("blue", "#2b5fd9"), ("yellow", "#f2c21b"), ("purple", "#8a3fd1"))):
    x = 30 + i * 64
    d.ellipse((x, 70, x + 44, 114), fill=color)
    spots[f"the {name} colour circle"] = (x, 70, x + 44, 114)
d.rectangle((40, 160, 1500, 1000), fill="#fff", outline="#ccc")
d.polygon([(700, 700), (820, 480), (940, 700)], fill="#2b5fd9")
spots["the blue triangle on the canvas"] = (700, 480, 940, 700)
for i, name in enumerate(("Undo", "Export", "Layers", "Share")):
    box = (1600, 180 + i * 70, 1800, 230 + i * 70)
    d.rounded_rectangle(box, 8, fill="#e4e8ee", outline="#b9c2cc")
    d.text((box[0] + 60, box[1] + 11), name, font=font, fill="#222")
    spots[f"the {name} button"] = box
x, y = 1850, 24
d.line((x - 8, y - 8, x + 8, y + 8), fill="#222", width=3)
d.line((x - 8, y + 8, x + 8, y - 8), fill="#222", width=3)
spots["the X that closes the window"] = (x - 24, 0, x + 24, 48)



def fresh(n: int) -> Shot:
    """Never the same picture twice: Ollama remembers one it has seen, which looks six times as fast as it is."""
    copy = img.copy()
    ImageDraw.Draw(copy).text((1560, 1040), f"frame {n} {time.time():.3f}", font=font, fill="#888")
    buf = io.BytesIO()
    copy.resize((1024, 576), Image.Resampling.LANCZOS).save(buf, "JPEG", quality=85)
    return Shot(buf.getvalue(), (0, 0), (W, H))


p = Planner(sys.argv[1], keep="2m")
good, ran, start, times = 0, 0, time.time(), []
for what, (l, t, r, b) in spots.items():
    if time.time() - start > 62:
        break
    t0 = time.time()
    try:
        at = p.point(what, fresh(ran))
    except ModelError as e:
        print("error:", e)
        break
    times.append(time.time() - t0)
    ran += 1
    hit = bool(at) and l <= at[0] < r and t <= at[1] < b
    good += hit
    if not hit:
        print(f"  miss  {what}: {at}, it is at {((l + r) // 2, (t + b) // 2)}")
times.sort()
print(f"{sys.argv[1]}: {good}/{ran} found (of {len(spots)}), median {times[len(times) // 2]:.2f} s, first {max(times):.2f} s")
