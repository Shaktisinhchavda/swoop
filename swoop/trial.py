"""Tries out a model Swoop doesn't know: can it choose a step, can it see, and how does it write down a place?

It gets made-up screens and a drawn picture. Nothing of the real screen is used and nothing is clicked.
"""

from __future__ import annotations

import io
import logging
import time
from collections.abc import Callable

from . import machine, models
from .models import Facts, Notes
from .planner import ModelError, Planner, place
from .win.api import Window
from .win.capture import Shot
from .win.eye import Element, Snapshot

log = logging.getLogger(__name__)
SLOW = 3.0  # seconds for a step
LONGEST = 90  # seconds. A model that needs more is too slow to be useful


def _screen(app: str, title: str, *controls: tuple[str, str], texts: tuple[str, ...] = ()) -> Snapshot:
    elements = [Element(i, role, name, (10, 20 * i, 200, 20 * i + 18)) for i, (role, name) in enumerate(controls, 1)]
    return Snapshot(Window(1, title, app, 1, "", (0, 0, 1000, 800)), elements, list(texts))


_NOTES = _screen("notepad", "Untitled - Notepad", ("menuitem", "File"), ("menuitem", "Edit"), ("button", "Settings"), ("button", "Bold"),
                 ("button", "Close tab"), ("button", "Add new tab"), ("field", "Text editor"))
_MENU = _screen("notepad", "Untitled - Notepad", ("menuitem", "New window"), ("menuitem", "Open"), ("menuitem", "Save"), ("menuitem", "Save as"),
                ("menuitem", "Print"), ("menuitem", "Exit"))
_MUSIC = _screen("spotify", "Spotify", ("button", "Home"), ("field", "What do you want to play?"), ("link", "Liked Songs"), ("button", "Next"),
                 ("button", "Enable shuffle"), ("button", "Mute"), texts=("Good evening", "Made for you"))
_PC = _screen("systemsettings", "Settings", ("field", "Find a setting"), ("item", "System"), ("item", "Bluetooth & devices"),
              ("item", "Network & internet"), ("item", "Personalization"), ("item", "Windows Update"), ("button", "Sound"))
_MAIL = _screen("olk", "Inbox - Outlook", ("button", "New mail"), ("field", "Search"), ("item", "GitHub, Your build failed, 8:40"),
                ("item", "Bank, Statement ready, Mon"), ("button", "Delete"), ("button", "Reply"), ("button", "Forward"))
STEPS = ((_MENU, "save this under a different name", "Save as"), (_NOTES, "make a new tab", "Add new tab"),
         (_MUSIC, "silence the music", "Mute"), (_MUSIC, "open my liked songs", "Liked Songs"),
         (_PC, "change my wallpaper", "Personalization"), (_PC, "check for windows updates", "Windows Update"),
         (_MAIL, "open the mail from github", "GitHub"), (_MAIL, "start a new email", "New mail"))


def picture() -> tuple[Shot, dict[str, tuple[int, int, int, int]]]:
    """A drawn window that is wider than high, so that the ways to write a place can be told apart."""
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1024, 576), "#f3f3f3")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default(18)
    d.rectangle((0, 0, 1024, 32), fill="#ffffff")
    d.text((12, 6), "Sketchpad", font=font, fill="#222")
    spots = {}
    for i, (name, color) in enumerate((("red", "#d92b2b"), ("green", "#2ba84a"), ("yellow", "#f2c21b"))):
        spots[f"the {name} circle"] = box = (30 + i * 70, 50, 74 + i * 70, 94)
        d.ellipse(box, fill=color)
    d.rectangle((30, 120, 800, 550), fill="#fff", outline="#ccc")
    d.polygon([(560, 440), (630, 320), (700, 440)], fill="#2b5fd9")
    spots["the blue triangle"] = (560, 320, 700, 440)
    for i, name in enumerate(("Undo", "Export", "Share")):
        spots[f"the {name} button"] = box = (850, 130 + i * 130, 980, 180 + i * 130)
        d.rounded_rectangle(box, 8, fill="#dfe4ea", outline="#9aa5b1")
        d.text((box[0] + 36, box[1] + 14), name, font=font, fill="#222")
    out = io.BytesIO()
    img.save(out, "JPEG", quality=88)
    return Shot(out.getvalue(), (0, 0), img.size), spots


def _hits(boxes: list[tuple[list[int], tuple[int, int, int, int]]], kind: str, shot: Shot) -> int:
    good = 0
    for box, (left, top, right, bottom) in boxes:
        if at := place(box, kind, shot):
            x, y = shot.to_screen(*at)
            good += left - 6 <= x <= right + 6 and top - 6 <= y <= bottom + 6
    return good


def run(planner: Planner, facts: Facts, progress: Callable[[int], None] = lambda percent: None, stop=lambda: False) -> Notes:
    planner.notes = Notes(sees=facts.sees, boxes="")
    planner.warm(_NOTES)
    found = Notes(sees=facts.sees, boxes="", digest=facts.digest)
    start, times, all_ = time.monotonic(), [], len(STEPS) + 7 * facts.sees
    for snap, request, right in STEPS:
        if stop() or time.monotonic() - start > LONGEST:
            break
        t = time.monotonic()
        try:
            choice = planner.next(snap, request, [], stop=stop)
            found.right += bool(choice.element and choice.element.name.startswith(right))
        except ModelError as e:
            log.info("trial of %s, %r: %s", planner.model, request, e)
            if not found.right and found.tries:  # twice in a row: it won't get better
                found.tries += 1
                break
        found.tries += 1
        times.append(time.monotonic() - t)
        progress(found.tries * 100 // all_)
    found.step = round(sorted(times)[len(times) // 2], 2) if times else 0.0
    if facts.sees and found.right and not stop():
        shot, spots = picture()
        boxes = []
        for i, (what, spot) in enumerate(spots.items(), 1):
            if stop() or time.monotonic() - start > LONGEST:
                break
            try:
                if box := planner.box(what, shot, stop):
                    boxes.append((box, spot))
            except ModelError as e:
                log.info("trial of %s, %r: %s", planner.model, what, e)
                break
            progress((len(STEPS) + i) * 100 // all_)
        hits = {kind: _hits(boxes, kind, shot) for kind in ("xy", "yx", "pixels")}
        log.info("trial of %s: %s right, places %s of %s", planner.model, found.right, hits, len(boxes))
        kind = max(hits, key=hits.get)
        if hits[kind] >= 3 and hits[kind] * 2 > len(boxes):  # a slow PC may not get through all of them
            found.boxes = kind
    planner.notes = found
    return found


def verdict(name: str, found: Notes, best: str) -> str:
    """What the trial means, for the person who chose the model."""
    if not found.usable:
        return f"{name} got {found.right} of {found.tries} test steps right, so expect mistakes. {best} suits this PC better: see the settings."
    if found.step > SLOW:
        return f"{name} works, but needs {found.step:.0f} seconds for each step here. {best} is quicker: see the settings."
    if not found.sees or not found.boxes:
        return f"{name} is ready. It can’t find things by sight, only by their name."
    return f"{name} is ready."


def planner(cfg, name: str, say: Callable[[str], None] = lambda text: None, stop=lambda: False) -> Planner:
    """A planner for this model, set up for how it works and what this PC has. One Swoop doesn't know is tried out first, once."""
    pc, facts = machine.read(), models.facts(cfg.ollama, name)
    # More than the card holds would spill into the PC's memory and crawl: then Ollama does the sharing out.
    fits = not facts.size or facts.size + 700 < pc.vram
    notes = models.notes(name, facts.digest)
    made = Planner(name, cfg.ollama, cfg.context, cfg.keep_loaded, notes, fits)
    if notes is None:
        say(f"Trying out {name}, once. This takes a minute or two.")
        found = run(made, facts, stop=stop)
        if not stop():
            if found.right:  # nothing at all may as well be a full graphics card. Next time it gets another chance
                models.remember(name, found)
            say(verdict(name, found, models.best(pc).label))
    return made
