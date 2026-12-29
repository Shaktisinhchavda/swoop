"""A real conversation on the real YouTube, in a muted Edge with a throw-away profile. Takes the keyboard for about a minute.

    uv run python scripts/live_talk.py ["request" "request" ...]
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
from swoop.agent import Agent, Events
from swoop.config import Config
from swoop.controls import Controls
from swoop.journal import Journal
from swoop.planner import Planner
from swoop.skills import Skills
from swoop.win import api
from swoop.win.apps import Apps
from swoop.win.capture import grab
from swoop.win.eye import Eye
from swoop.win.media import Player
from swoop.win.watch import Keys

TALK = sys.argv[1:] or ["open the video that is best of mozart", "not mozart, beethoven", "go back", "open the second one", "what is the name of this video",
                        "search for lofi beats and open the first video"]


def idle() -> float:
    class Last(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
    last = Last(8, 0)
    api.user32.GetLastInputInfo(ctypes.byref(last))
    return ((api.kernel32.GetTickCount() - last.time) & 0xFFFFFFFF) / 1000


class Out(Events):
    def step(self, text, how): print(f"      {time.time() - t:5.2f} s  {how:7} {text}", flush=True)
    def understood(self, request): print(f"      {time.time() - t:5.2f} s  understood as: {request}", flush=True)
    def ask(self, question): print("      asks:", question); return False


class Own(Apps):
    """Nothing of the person's is touched: sites open in the throw-away browser, and apps don't open at all."""

    def refresh(self): pass

    def open(self, name, new=False):
        found = self.find(name)
        if not found or found[0] != "site":
            raise LookupError(f"Not opening {name} in a test.")
        front = api.foreground()
        subprocess.Popen([str(edge), f"--user-data-dir={tmp / 'profile'}", found[2]])
        self._settle(front.hwnd, front.title, "", 6)
        return found[1]


class OwnPlayer(Player):
    """Only the throw-away browser's video, never what the person has open."""

    async def _session(self):
        s = await super()._session()
        return s if s and "edge" in s.source_app_user_model_id.casefold() else None


class NoSound:
    """The volume of the PC is the person's too."""

    level = 50

    def volume(self, to=None):
        self.level = self.level if to is None else to
        return self.level

    def mute(self, on): ...
    def brightness(self, to=None, by=0): return to or 60 + by


def watch():
    """Every change of the window in front, to see what gets in the way."""
    last = 0
    while True:
        now = api.foreground()
        if now and now.hwnd != last:
            last = now.hwnd
            own = "own" if now.pid == mine.pid else "NOT OURS"
            print(f"                 [front: {own} {now.cls} {now.title[:50] if own == 'own' else ''!r} {now.rect}]", flush=True)
        time.sleep(0.03)


api.dpi_aware()
if idle() < float(os.environ.get("IDLE", 20)):
    sys.exit(f"The PC is in use ({idle():.0f} s since the last key), so not now.")
if (now := Player().now()) and now.playing:
    sys.exit("The PC is in use (something is playing, so someone may be watching), so not now.")
tmp = Path(tempfile.mkdtemp(prefix="swoop-live-"))
edge = next(p for p in (Path(os.environ[v]) / "Microsoft/Edge/Application/msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles")) if p.exists())
mine = subprocess.Popen([str(edge), f"--user-data-dir={tmp / 'profile'}", "--mute-audio", "--no-first-run", "--no-default-browser-check", "--start-maximized", "--disable-sync",
                         "--force-renderer-accessibility", "https://www.youtube.com/results?search_query=music"])
try:
    end, win = time.time() + 20, None
    while time.time() < end and not win:
        time.sleep(0.3)
        win = next((w for w in api.windows() if w.app == "msedge" and "YouTube" in w.title and w.pid == mine.pid), None)
    if not win:
        sys.exit("Edge did not open YouTube")
    time.sleep(2)
    everything = api.windows
    api.windows = lambda: [w for w in everything() if w.pid == mine.pid]  # the others don't exist for this test
    threading.Thread(target=watch, daemon=True).start()
    planner = Planner("qwen3-vl:4b-instruct", keep="5m")
    eye = Eye()
    agent = Agent(Config(), eye, Own(tmp / "apps.json"), planner, Skills(tmp / "skills.json"), Out(), journal=Journal(tmp / "journal.jsonl"))
    agent.controls = Controls(eye, agent.hands, NoSound(), OwnPlayer)
    Keys("", lambda on: None, lambda: None, agent.stop).start()  # Alt+Tab or the mouse ends it
    api.activate(win.hwnd)
    planner.warm(eye.around(eye.look()))
    start = time.time()
    for request in TALK:
        if time.time() - start > 75:
            print("out of time")
            break
        t = time.time()
        print(f"\n> {request}")
        said = agent.run(request, win.hwnd)
        now = api.window(win.hwnd)
        print(f"      {time.time() - t:5.2f} s  says: {said}\n               window: {now.title[:90] if now else 'gone'}")
        if said == "Stopped.":
            print("the person is back, so this ends here")
            break
        if os.environ.get("KEEP") and now and api.foreground() and api.foreground().pid == mine.pid:
            Path(os.environ["KEEP"] + f".{TALK.index(request)}.jpg").write_bytes(grab(now.rect).jpeg)
        time.sleep(0.5)
    keep = os.environ.get("KEEP")
    if keep:
        shutil.copy(tmp / "journal.jsonl", keep)
finally:
    subprocess.run(["taskkill", "/PID", str(mine.pid), "/T", "/F"], capture_output=True)
    time.sleep(1)
    shutil.rmtree(tmp, ignore_errors=True)
