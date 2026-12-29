"""The second real session, where YouTube was the installed app: a window that is only ever called "YouTube"."""
import time
from types import SimpleNamespace as N

import pytest
from conftest import FakePlanner, FakePlayer, el, snap

from swoop import commands, ground, reflex
from swoop.controls import Controls
from swoop.win import api, apps, media, watch
from swoop.win.media import Playing

DAY = "American Authors - Best Day Of My Life 3 minutes, 15 seconds"
FEED = [el("link", "Mix - American Authors - Best Day Of My Life"), el("link", DAY), el("link", "American Authors"),
        el("link", "Best of lofi hip hop 2021 6 hours, 10 minutes"), el("button", "Search with your voice")]


@pytest.fixture
def app_window(monkeypatch):
    monkeypatch.setattr(api, "foreground", lambda: api.Window(7, "YouTube", "msedge", 42, "", (0, 0, 800, 600)))
    monkeypatch.setattr(api, "is_full", lambda hwnd: False)


def playing(title, on=True, length=195.0):
    FakePlayer.now_ = Playing("www.youtube.com-54E21B02!App", title, "American Authors", on, 3.0, length, True, False, True)


@pytest.mark.parametrize("said", ["the American youth authors best of best day of my life on the screen.", "A best day of my life by American authors that is on this screen.",
                                  "Play American auth play Best Dog of My Life by American authors.", "play best day of my life by american authors"])
def test_what_they_see_and_name_is_played(make, app_window, said):
    a = make(snap("msedge", "YouTube", *FEED), planner=FakePlanner())
    playing("American Authors - Best Day Of My Life")
    assert a.run(said) == "Playing “American Authors - Best Day Of My Life”."
    assert not a.planner.asked and all(h[0] == "click" for h in a.hands.log)


@pytest.mark.parametrize("said", ["turn on dark mode", "what is the best day of my life about", "write best day of my life", "send the best day to asha", "make the text larger"])
def test_a_command_is_not_taken_for_a_name(make, app_window, said):
    a = make(snap("msedge", "YouTube", *FEED), planner=FakePlanner())
    assert a._seen(said, "msedge", "YouTube") is None and not a.hands.log


def test_the_youtube_app_has_a_player_of_its_own():
    sessions = [N(source_app_user_model_id=n, get_playback_info=lambda: N(playback_status=4)) for n in ("Brave.X", "www.youtube.com-54E21B02!App")]
    assert media.Player("msedge", title="YouTube").choose(sessions, "Brave.X").source_app_user_model_id.startswith("www.youtube")
    assert media.Player("brave", title="Roses - YouTube - Brave").choose(sessions, "").source_app_user_model_id == "Brave.X"


def test_an_advert_first_still_counts_as_playing(app_window, monkeypatch):
    playing("Buy this phone", length=20.0)
    c = Controls(N(look=lambda: snap("msedge", "YouTube")), None, None, FakePlayer)
    start = time.monotonic()
    assert c.plays(DAY) and time.monotonic() - start < 3


@pytest.mark.parametrize("said, up", [("Scroll down the comments.", False), ("scroll up in the comments", True), ("Scroll down the comments, not the video", False), ("scroll the comments", False)])
def test_scrolls_where_the_comments_are(make, app_window, said, up):
    a = make(snap("msedge", "YouTube", el("button", "Pause (k)"), el("button", "Comments, keyboard shortcut (Shift + 3)"), el("field", "Add a comment...")), planner=FakePlanner())
    where = []
    a.hands.scroll = lambda n, x=None, y=None: where.append((n, x, y))
    a.run(said)
    assert where[0][1:] == a.eye.screens[0].elements[2].center and (where[0][0] < 0) == up and not a.planner.asked


def test_scrolling_what_is_not_there_says_so(make, app_window):
    a = make(snap("msedge", "YouTube", el("button", "Pause (k)")))
    assert "don’t see the comments" in a.run("scroll down the comments")


@pytest.mark.parametrize("said", ["Open YouTube and brave", "open youtube in brave"])
def test_a_site_in_a_browser(said, monkeypatch):
    monkeypatch.setattr(apps, "_browser", lambda name: rf"C:\{name}.exe")
    a = apps.Apps.__new__(apps.Apps)
    a.index = {"youtube": "pwa", "brave": "x"}
    a.ready = lambda: None
    assert a.find(reflex.one(said).text) == ("browser", "youtube in brave", r"C:\brave.exe|https://www.youtube.com")


def test_two_apps_at_once(make):
    a = make(snap("notepad", "x"))
    a.run("open spotify and calculator")
    assert a.apps.opened == ["spotify", "calculator"]


def test_a_lost_first_word_is_still_understood():
    assert reflex.one("to YouTube.").do == "switch"


def test_home_in_the_youtube_app(make, app_window):
    a = make(snap("msedge", "YouTube", el("link", "YouTube Home", invokable=True)), planner=FakePlanner())
    assert a.run("come to main screen") == "Back on the main page." and a.eye.invoked == ["YouTube Home"]


def test_voice_search_is_never_offered():
    from swoop.planner import _MIC
    assert _MIC.search("Search with your voice") and not _MIC.search("Search")


def test_listens_from_the_first_moment_and_drops_a_tap():
    log = []
    k = watch.Keys("right ctrl", lambda on: log.append(("talk", on)), lambda: log.append("tap"), lambda: None, lambda down: log.append(("mic", down)))
    k._later = lambda fn, *a: fn(*a)
    k.handle(0xA3, True, 10)
    assert log == [("mic", True)]
    k.handle(0xA3, False, 10.1)
    assert log == [("mic", True), ("mic", False), "tap"]
    log.clear()
    k.handle(0xA3, True, 11)
    time.sleep(0.3)
    k.handle(0xA3, False, 11.4)
    assert log == [("mic", True), ("talk", True), ("talk", False)]


def test_same_words_twice_are_no_choice():
    assert ground.on_screen("best day life american authors", FEED)[0].name == DAY
    assert commands.on_youtube("msedge", "YouTube")
