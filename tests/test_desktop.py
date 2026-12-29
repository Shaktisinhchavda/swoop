"""Real window, real UI Automation, real input. Run with: pytest -m desktop"""
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from swoop.agent import Agent, Events
from swoop.config import Config
from swoop.skills import Skills
from swoop.win import api
from swoop.win.eye import Eye
from swoop.win.media import Player

pytestmark = pytest.mark.desktop


class Yes(Events):
    def __init__(self): self.asked, self.yes = [], False
    def ask(self, q):
        self.asked.append(q)
        return self.yes


class NoApps:
    """Nothing is installed as far as these tests go."""

    def find(self, name): return None
    def running(self, name): return None


def _idle() -> float:
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
    info = Info(8, 0)
    api.user32.GetLastInputInfo(ctypes.byref(info))
    return (api.kernel32.GetTickCount() - info.time) / 1000


@pytest.fixture(scope="module")
def desk(tmp_path_factory):
    api.dpi_aware()
    end = time.time() + float(os.environ.get("SWOOP_IDLE_WAIT", 20))  # don't grab the keyboard from someone who is typing
    while _idle() < 6 and time.time() < end:
        time.sleep(0.3)
    if _idle() < 6:
        pytest.skip("someone is using this PC")
    if (now := Player().now()) and now.playing:
        pytest.skip("something is playing, so someone may be watching")
    log = tmp_path_factory.mktemp("desk") / "log.txt"
    app = subprocess.Popen([sys.executable, str(Path(__file__).with_name("practice.py")), str(log)])
    try:
        end = time.time() + 15
        win = None
        while time.time() < end and not win:
            time.sleep(0.1)
            win = next((w for w in api.windows() if w.title == "Swoop practice"), None)
        assert win, "the practice window did not open"
        assert api.activate(win.hwnd)
        agent = Agent(Config(learn=False), Eye(), NoApps(), None, Skills(log.with_name("skills.json")), Yes())

        def run(text):
            before = log.read_text("utf-8")
            t = time.perf_counter()
            said = agent.run(text, win.hwnd)
            took = time.perf_counter() - t
            time.sleep(0.25)
            print(ascii(f"{text}: {said} ({took * 1000:.0f} ms)"))
            return said, log.read_text("utf-8")[len(before):].splitlines()
        run.log = log
        yield run
    finally:
        app.terminate()


def test_press(desk):
    assert desk("click apply")[1] == ["press Apply"]


def test_check(desk):
    assert desk("tick dark mode")[1] == ["dark True"]


def test_search_replaces_and_submits(desk):
    assert desk("type red kites in the search box")[1] == ["search red kites"]


def test_unicode_and_line_breaks(desk):
    assert desk("click body")[0] == "Clicked Body."
    desk("type नमस्ते, café 🦅")
    end = time.time() + 5  # the window loads two fonts the first time it draws these
    while "café 🦅'" not in desk.log.read_text("utf-8") and time.time() < end:
        time.sleep(0.1)
    assert desk.log.read_text("utf-8").splitlines()[-1] == "body 'नमस्ते, café 🦅'"


def test_twins(desk):
    assert "Which number" in desk("click reply")[0]
    assert desk("2")[1] == ["press Reply"]


def test_double_click(desk):
    assert desk("double click invoice.pdf")[1] == ["open invoice.pdf"]


def test_password_is_left_alone(desk):
    said, happened = desk("type hunter2 in the password field")
    assert "password" in said and happened == []


def test_several_at_once(desk):
    assert desk("click archive, then click apply")[1] == ["press Archive", "press Apply"]


def test_a_missing_control_is_said_plainly(desk):
    assert "can’t find" in desk("click the teleport button")[0]
