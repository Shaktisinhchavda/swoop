"""Everyday requests, each of which once went to the wrong place."""
import pytest
from conftest import FakePlanner, FakePlayer, el, snap

from swoop import commands, reflex
from swoop.win import api
from swoop.win.media import Playing

YT = ("brave", "x - YouTube - Brave")


@pytest.mark.parametrize("said, n", [("play at 2x speed", 200), ("normal speed", 100), ("double speed", 200), ("speed 1.5", 150), ("play it at 1.25x", 125), ("one point five speed", 150),
                                     ("set the speed to 1.75", 175), ("half speed", 50), ("set the playback speed to normal", 100), ("speed 9", 200)])
def test_speed(said, n):
    assert commands.understand(said) == ("speed", n)


@pytest.mark.parametrize("said", ["play 2 songs", "2", "play half life", "type 1.5", "double click", "go full screen", "play the video", "set volume to 50"])
def test_not_speed(said):
    assert (commands.understand(said) or ("",))[0] != "speed"


def test_speed_is_pressed_from_the_bottom_up(make):
    a = make(snap(*YT, el("button", "Pause")))
    assert a.run("speed 1.5") == "Speed 1.5×."
    assert [k for _, k in a.hands.log] == ["shift+,"] * 8 + ["shift+."] * 5


@pytest.mark.parametrize("said, app, keys", [
    ("go to tab 3", "brave", "ctrl+3"), ("switch to the first tab", "brave", "ctrl+1"), ("last tab", "brave", "ctrl+9"), ("go to the second tab", "code", "alt+2"), ("open the last tab", "code", "alt+0"),
    ("go to the previous page", "brave", "alt+left"), ("select all files", "explorer", "ctrl+a"), ("go up one folder", "explorer", "alt+up"), ("show me the desktop", "whatsapp", "win+d")])
def test_shortcuts(said, app, keys):
    assert commands.shortcut(said, app, "x").keys == keys


@pytest.mark.parametrize("said, step", [("control s", "ctrl+s"), ("alt tab", "alt+tab"), ("control shift p", "ctrl+shift+p")])
def test_a_chord_without_press(said, step):
    assert reflex.one(said).text == step


@pytest.mark.parametrize("said", ["go to the middle", "go to the end", "close without saving", "search my mail for invoice"])
def test_left_to_those_who_look(said):
    assert reflex.one(said) is None


@pytest.mark.parametrize("said", ["dislike the video", "reject", "accept all", "battery percentage", "dark mode on", "restart the computer", "set a timer for 5 minutes", "git commit"])
def test_not_worth_guessing(said):
    assert not commands.guessable(said, *YT)


@pytest.mark.parametrize("said, told", [("Hello.", "Hi."), ("thank you", "Anytime."), ("Goodbye", "Okay."), ("stop listening", "Okay."), ("okay", "Okay."), ("yes", "Okay."), ("yeah, bro", "Okay.")])
def test_talk_does_nothing(make, said, told):
    a = make(snap(*YT, el("button", "Play")), planner=FakePlanner())
    FakePlanner.routes = {said: ("play", 0)}
    try:
        assert a.run(said).startswith(told) and not a.hands.log
    finally:
        FakePlanner.routes = {}


def test_okay_answers_a_dialog(make):
    a = make(snap("notepad", "Notepad", el("button", "OK")), planner=FakePlanner())
    a.run("okay")
    assert a.hands.log[0][0] == "click"


def test_play_it_is_what_stands_still_in_front(make):
    a = make(snap(*YT, el("button", "Play (k)")), planner=FakePlanner())
    FakePlayer.now_ = Playing("Brave", "x", "", False, 0, 100, True, True, True)
    a.run("play it")
    assert FakePlayer.now_.playing


def test_lines_and_files_in_code(make):
    a = make(snap("code", "main.py - Visual Studio Code"), planner=FakePlanner())
    a.run("go to line fifty")
    a.run("open file main.py")
    assert a.hands.log == [("press", "ctrl+g"), ("type", "50"), ("press", "enter"), ("press", "ctrl+p"), ("type", "main.py"), ("press", "enter")]
    assert api  # the window in front is a made-up one
