"""The third real session: mail, VS Code, and talking to it like to a friend."""
import pytest
from conftest import FakePlanner, FakePlayer, el, snap

from swoop import commands, ground, planner, reflex
from swoop.voice import tidy
from swoop.win import api
from swoop.win.eye import Element, arrange
from swoop.win.media import Playing

GMAIL = "Inbox (57) - me@example.com - Mail - Brave"
CODE = "cmd - project - Visual Studio Code"


@pytest.fixture
def front(monkeypatch):
    def put(app, title):
        monkeypatch.setattr(api, "foreground", lambda: api.Window(7, title, app, 42, "", (0, 0, 800, 600)))
        monkeypatch.setattr(api, "is_full", lambda hwnd: False)
    return put


def mails():
    return [el("link", "Mail, 57 unread messages"), el("link", "Inbox 57 unread"), el("item", "unread, GitHub, Build failed, 13:40, Run 88"),
            el("item", "unread, build-alert, Build one, 13:24, details"), el("item", "Asha, Lunch on Friday, Dec 28"), el("item", "build-alert, Build two, 12:35, details")]


@pytest.mark.parametrize("said, name", [("Open the first mail.", "GitHub"), ("open the second mail", "Build one"), ("open the last mail", "Build two"), ("open the latest mail", "GitHub"),
                                        ("Open the first mail of Build alert.", "Build one"), ("open the second mail from build alert", "Build two"), ("open the first mail from asha", "Lunch")])
def test_which_mail(make, front, said, name):
    front("brave", GMAIL)
    a = make(snap("brave", GMAIL, *mails()), planner=FakePlanner())
    a.run(said)
    assert name in a.events.steps[-1][0] and not a.planner.asked


@pytest.mark.parametrize("said, n", [("Fourth one.", 4), ("the second one", 2), ("4", 4), ("number three", 3), ("last one", 5), ("open the third one", 3)])
def test_choosing_from_what_was_numbered(make, front, said, n):
    front("brave", GMAIL)
    a = make(snap("brave", GMAIL, *[el("button", "Reply") for _ in range(5)]), planner=FakePlanner())
    assert "Which number" in a.run("click reply")
    a.run(said)
    assert a.hands.log[-1][2] == 30 * n + 12


def test_the_row_opens_and_the_box_ticks():
    name = "unread, build-alert , Build-1 , has attachment, 12:35 , more"
    row, box = Element(0, "item", name, (300, 200, 1800, 240)), Element(0, "checkbox", name, (320, 210, 340, 230))
    out = arrange([row, box])
    assert {e.role: e.name[:5] for e in out} == {"item": "unrea", "checkbox": "Tick:"}


def test_yeah_yeah_is_no_command(make, front):
    front("msedge", "YouTube")
    assert reflex.parts("Yeah yeah, play that.") == ["play that."]
    assert reflex.parts("No, no, write SSH") == ["write SSH"]
    a = make(snap("code", CODE, el("button", "No Problems")), planner=FakePlanner())
    a.run("No, no, write SSH")
    assert a.hands.log == [("type", "SSH")]


def test_play_does_not_start_another_window(make, front):
    front("msedge", "YouTube")
    a = make(snap("msedge", "YouTube", el("link", "Home")), planner=FakePlanner())
    FakePlayer.now_ = Playing("Brave", "A stream", "", False, 0, 100, True, True, True)
    FakePlayer.owns_ = False
    try:
        a.run("play")
        assert not FakePlayer.now_.playing
    finally:
        FakePlayer.owns_ = True


@pytest.mark.parametrize("app, key", [("code", "ctrl+f4"), ("brave", "ctrl+w"), ("explorer", "ctrl+w")])
def test_close_this_is_one_tab(make, front, app, key):
    front(app, "x")
    a = make(snap(app, "x", el("tab", "x")))
    assert a.run("close this") == "Closed the tab." and a.hands.log == [("press", key)]


def test_close_the_window_is_the_window(make, front):
    front("code", CODE)
    a = make(snap("code", CODE))
    a.run("close this window")
    assert a.hands.log == [("close", 7)]


def test_closing_the_problems_panel(make, front):
    front("code", CODE)
    a = make(snap("code", CODE, el("tab", "Problems (Ctrl+Shift+M)")), planner=FakePlanner())
    a.run("close down the problems window.")
    assert a.hands.log == [("press", "ctrl+j")]
    a.eye.screens = [snap("code", CODE, el("tab", "main.py"))]
    assert a.run("close the terminal") == "That isn’t open." and len(a.hands.log) == 1


def test_the_model_never_sees_the_x_of_the_window():
    s = snap("code", CODE, el("button", "Close"))
    s.elements[0].rect = (740, 0, 800, 30)
    assert planner._is_title_bar(s.elements[0], s)
    s.elements[0].rect = (300, 200, 340, 230)
    assert not planner._is_title_bar(s.elements[0], s)


@pytest.mark.parametrize("said, do", [("click enter.", "press"), ("Scroll down to the l down bottom.", "press"), ("scroll to the very bottom", "press"), ("Scroll down the comments more.", "scroll"),
                                      ("Let's go open the comments.", "open"), ("bro open spotify", "open"), ("scroll down bro", "scroll")])
def test_simple_words_need_no_model(said, do):
    assert reflex.one(said).do == do


def test_not_without_a_comma():
    assert reflex.parts("Scroll down the comments bro not the video") == ["Scroll down the comments"]
    assert reflex.parts("play to be or not to be") == ["play to be or not to be"]
    assert reflex.parts("write I am not the boss") == ["write I am not the boss"]


def test_where_on_the_screen():
    some = [el("button", "cmd"), el("button", "cmd")]
    some[0].rect, some[1].rect = (700, 500, 760, 520), (10, 10, 60, 30)
    assert ground.find("CMD on the top left corner", some).element is some[1]
    assert ground.find("cmd at the bottom right", some).element is some[0]
    assert ground.where("log in") == ("log in", None) and ground.where("bring to top")[0] == "bring"


@pytest.mark.parametrize("raw, want", [("Right SS it.", "Write SS it."), ("right click the file", "right click the file"), ("right now", "right now"), ("Right hello world", "Write hello world")])
def test_right_or_write(raw, want):
    assert tidy(raw) == want


def test_another_tab_in_code():
    assert commands.shortcut("open the another tab", "code", CODE).keys == "ctrl+pagedown"


def test_the_words_themselves_are_not_typed(make, front):
    from swoop.reflex import Step
    front("code", CODE)
    a = make(snap("code", CODE, el("field", "Terminal")), planner=FakePlanner(*[(Step("type", "Fried ess it"), None)] * 4))
    a.run("Fried ess it.")
    assert not a.hands.log


def test_volume_says_which_way(make, front):
    front("msedge", "YouTube")
    a = make(snap("msedge", "YouTube"))
    a.controls.sound.level = 14
    assert a.run("Volume down to thirty percent.") == "Volume up from 14% to 30%."
    assert a.run("Volume down to 30%") == "The volume is already 30%."


def test_the_video_on_the_screen_with_two_words_for_one():
    from test_log2 import FEED
    roses = el("link", "The Chainsmokers - Roses (Official Lyric Video) ft. ROZES 3 minutes, 51 seconds")
    assert ground.on_screen("chain smoker roses", [*FEED, roses])[0] is roses
    assert commands.to_play("play the chain smoker roses that is on the screen?", "msedge", "YouTube") == "chain smoker roses"


@pytest.mark.parametrize("said", ["Let's go open the comments.", "show comments", "scroll to comments", "Scroll down the comments bro not the video"])
def test_comments_load_only_when_scrolled_to(make, front, said):
    front("brave", "x - YouTube - Brave")
    a = make(snap("brave", "x - YouTube - Brave", el("button", "Pause (k)")), planner=FakePlanner())
    a.hands.scroll = lambda n, x=None, y=None: (a.hands.log.append(("scroll", n)), len(a.hands.log) == 2 and setattr(a.eye, "screens", [snap("brave", "x - YouTube - Brave", el("field", "Add a comment..."))]))
    a.run(said)
    assert a.hands.log == [("scroll", -5)] * 2 and a.events.finished[-1][0] and not a.planner.asked


def test_a_video_without_comments_says_so(make, front):
    front("brave", "x - YouTube - Brave")
    a = make(snap("brave", "x - YouTube - Brave", el("button", "Pause (k)")), planner=FakePlanner())
    a.controls.to_comments = lambda stop: False
    assert "no comments" in a.run("open the comments")
