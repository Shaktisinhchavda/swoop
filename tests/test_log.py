"""What went wrong in a real session, in the words that were really said."""
import pytest
from conftest import FakePlanner, FakePlayer, el, snap

from swoop import commands, ground, planner, reflex
from swoop.reflex import Step
from swoop.voice import tidy
from swoop.win import api
from swoop.win.media import Playing

YT = "The Chainsmokers - Roses - YouTube - Microsoft Edge"


def video(**more):
    return snap("msedge", YT, el("button", "Pause (k)", invokable=True), el("button", "like this video along with 1,216,249 other people", invokable=True),
                el("button", "Dislike this video", invokable=True), el("button", "Subscribe to The Chainsmokers.", invokable=True), el("button", "Settings"), **more)


def playing(**more):
    base = dict(app="MSEdge", title="Roses", artist="The Chainsmokers", playing=True, at=100.0, length=231.0, can_next=True, can_previous=False, can_seek=True)
    FakePlayer.now_ = Playing(**{**base, **more})
    return FakePlayer.now_


@pytest.fixture
def front(monkeypatch):
    def put(app, title):
        monkeypatch.setattr(api, "foreground", lambda: api.Window(7, title, app, 42, "", (0, 0, 800, 600)))
        monkeypatch.setattr(api, "is_full", lambda hwnd: False)
    return put


def test_volume_goes_to_windows_and_not_through_menus(make, front):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    assert a.run("You turn down the volume to thirty percent.") == "Volume down from 50% to 30%."
    assert a.run("turn it up") == "Volume up from 30% to 40%." and not a.planner.asked and not a.hands.log


@pytest.mark.parametrize("said", ["stop the video.", "Part the video.", "pause", "pause it"])
def test_stops_the_video(make, front, said):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    now = playing()
    assert a.run(said) == "Paused." and not now.playing
    assert a.run(said) == "It’s already paused." and not now.playing  # a second time must not start it


def test_start_the_video_never_presses_dislike(make, front):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    now = playing(playing=False)
    a.run("Start the video.")
    assert now.playing and not a.eye.invoked


def test_like_is_like_once(make, front):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    a.run("like the video")
    assert a.eye.invoked == ["like this video along with 1,216,249 other people"] and not a.planner.asked


def test_a_chain_of_like_and_start(make, front):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    now = playing(playing=False)
    a.run("like the video and start the video.")
    assert len(a.eye.invoked) == 1 and now.playing


@pytest.mark.parametrize("said, at", [("' skip to one minute.", 60), ("skip ahead thirty seconds", 130), ("go back ten seconds", 90), ("restart the video", 0)])
def test_jumps_in_the_video(make, front, said, at):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    now = playing()
    a.run(said)
    assert now.at == at


def test_skip_is_the_next_one(make, front):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    playing()
    assert a.run("skip the video") == "Now “the next one”."


def test_exit_full_screen_closes_nothing(make, front):
    front("brave", YT)
    a = make(video(), planner=FakePlanner())
    assert a.run("Exit full screen.") == "It isn’t full screen."
    assert not a.hands.log


def test_an_unknown_key_does_not_end_the_run(make, front):
    assert api.key_code("media_volume_down") == api.VK["volumedown"]
    with pytest.raises(ValueError):
        api.key_code("warp_drive")


def test_the_same_failure_is_not_repeated(make, front):
    front("msedge", YT)
    miss = (Step("open", "Brauxyz"), None)
    a = make(video(), planner=FakePlanner(*[miss] * 9))
    a.apps.missing = True
    a.run("bring up the brauxyz thing")
    assert len(a.planner.asked) <= 2


@pytest.mark.parametrize("raw, want", [("Uh stop the video.", "stop the video"), ("' skip to one minute.", "skip to one minute"),
                                       ("Open the calculator and uh do it", "open the calculator and do it")])
def test_thinking_aloud_is_dropped(raw, want):
    assert tidy(raw).lower().strip(" .") == want


def test_the_opposite_is_never_offered():
    names = [e for e in video().elements if planner.against("like the video", e)]
    assert [e.name for e in names] == ["Dislike this video"]


def test_a_word_every_video_has_is_no_name():
    assert not ground.find("the video", video().elements).score


def test_two_words_that_are_one():
    pool = snap("brave", "Inbox", el("link", "Dropbox, 3 new jobs"), el("link", "LinkedIn, invitations")).elements
    assert ground.find("drop box mail", pool).element.name.startswith("Dropbox")


def test_not_whatsapp_is_not_a_second_request():
    assert [p.strip(" .") for p in reflex.parts("Go back to the mail, not WhatsApp.")] == ["Go back to the mail"]


@pytest.mark.parametrize("said", ["play roses by the chainsmokers", "go back to the mail", "skip dinner plans", "start notepad", "open the video", "history of india",
                                  "play the video of cats", "next monday", "stop"])
def test_what_is_no_command(said):
    assert commands.understand(said) is None and commands.shortcut(said, "brave", "x - YouTube - Brave") is None


@pytest.mark.parametrize("app, title, said, keys", [("brave", "Shop - Brave", "open a new tab", "ctrl+t"), ("brave", "Shop - Brave", "close this tab", "ctrl+w"),
                                                    ("brave", "Shop - Brave", "reload the page", "f5"), ("code", "a.py", "open the terminal", "ctrl+`"),
                                                    ("explorer", "Docs", "create a new folder", "ctrl+shift+n"), ("notepad", "x", "show the desktop", "win+d"),
                                                    ("msedge", YT, "turn on subtitles", "{c}")])
def test_shortcuts_of_the_app_in_front(app, title, said, keys):
    assert commands.shortcut(said, app, title).keys == keys


def test_every_shortcut_is_made_of_real_keys():
    for app, title in (("brave", YT), ("code", ""), ("explorer", ""), ("winword", ""), ("notepad", ""), ("spotify", "")):
        for c in commands.shortcuts(app, title):
            assert all(api.key_code(k) for k in api.split_keys(c.keys.strip("{}"))), c


@pytest.mark.parametrize("app, title", [("brave", YT), ("brave", "Shop - Brave"), ("code", ""), ("explorer", ""), ("winword", ""), ("notepad", ""), ("spotify", ""), ("", "")])
def test_whatever_is_offered_is_understood(app, title):
    offered = commands.offers("", app, title)
    assert len(offered) > 10
    for words, _, _ in offered:
        assert commands.understand(words) or commands.shortcut(words, app, title), words


def test_offers_follow_what_is_typed():
    assert commands.offers("full", "brave", YT)[0][0] == "full screen"
    assert commands.offers("", "brave", YT)[0][0] == "pause"
    assert commands.offers("open the mail from asha and reply", "brave", YT) == []


def test_a_nudge_of_the_mouse_is_no_takeover(monkeypatch):
    from swoop.win import watch
    at, pressed = [100, 100], [0]
    monkeypatch.setattr(watch.api, "cursor", lambda: tuple(at))
    monkeypatch.setattr(watch.Takeover, "_clicked", staticmethod(lambda: bool(pressed[0])))
    t = watch.Takeover()
    at[0] += 120
    assert not t.taken()
    pressed[0] = 1
    assert t.taken()
    pressed[0] = 0
    at[0] += 400
    assert t.taken()


def test_a_jump_past_the_end_is_said_and_not_done(make, front):
    front("msedge", YT)
    a = make(video(), planner=FakePlanner())
    now = playing(length=20.0, at=3.0)
    assert "only 0:20 long" in a.run("skip to one minute") and now.at == 3.0


RESULTS = [el("link", "Lo-Fi Beats"), el("link", "Light at the end of the tunnel 3 minutes, 46 seconds"), el("link", "just with my guitar 3 minutes, 18 seconds"),
           el("link", "Best of lofi hip hop 2021 [beats to relax/study to] 6 hours, 10 minutes")]


@pytest.mark.parametrize("want, first_word", [("lofi beats", "Best"), ("just with my guitar", "just"), ("some band nobody knows", "Light")])
def test_the_video_that_is_meant(want, first_word):
    assert ground.best_video(want, RESULTS)[0].name.startswith(first_word)


def test_playing_something_needs_no_model(make, front, monkeypatch):
    name = "The Chainsmokers - Roses 3 minutes, 51 seconds"
    front("msedge", YT)
    a = make(snap("msedge", "YouTube", el("combobox", "Search")), snap("msedge", "roses - YouTube", el("link", "Roses are red forever 2 minutes, 10 seconds"), el("link", name)),
             planner=FakePlanner())
    playing()
    monkeypatch.setattr(a, "settle", lambda *x, **k: a.eye.look())
    said = a.run("Play the Roses by the Chain Smoker.")
    assert said == "Playing “The Chainsmokers - Roses”."
    assert not a.planner.asked


@pytest.mark.parametrize("said", ["play the second one", "play the first video", "play it", "play something calm", "play daft punk on spotify", "play a game"])
def test_what_is_no_search_for_a_video(said):
    assert commands.to_play(said, "msedge", YT) is None


def test_play_elsewhere_only_when_youtube_is_named():
    assert commands.to_play("play daft punk", "notepad", "x") is None
    assert commands.to_play("play daft punk on youtube", "notepad", "x") == "daft punk"


GMAIL = "Inbox (1,234) - someone@example.com - Gmail"


def tabs(title, *more):
    return snap("brave", title + " - Brave", el("tab", GMAIL, invokable=True), el("tab", "Dropbox - Brave Search", invokable=True), *more)


@pytest.mark.parametrize("said", ["Now go to my mail.", "Go back to the mail.", "Go back to the mail, not WhatsApp.", "Open my mail from here.", "open gmail"])
def test_the_mail_is_the_tab_that_is_open(make, front, said):
    front("brave", "Dropbox - Brave Search - Brave")
    a = make(tabs("Dropbox - Brave Search"), planner=FakePlanner())
    a.run(said)
    assert a.eye.invoked == [GMAIL] and not a.apps.opened and not a.planner.asked


def test_already_in_the_mail(make, front):
    front("brave", GMAIL + " - Brave")
    a = make(tabs(GMAIL), planner=FakePlanner())
    assert a.run("open my mail") == "You’re there already." and not a.eye.invoked


def test_back_to_the_main_screen_of_the_mail(make, front):
    front("brave", "Your parcel is on its way - someone@example.com - Gmail - Brave")
    a = make(snap("brave", "Your parcel is on its way - someone@example.com - Gmail - Brave", el("link", "Inbox 1234 unread", invokable=True)), planner=FakePlanner())
    a.run(tidy("Exit uh and come back to the main screen of the mail."))
    assert a.eye.invoked == ["Inbox 1234 unread"] and ("press", "ctrl+w") not in a.hands.log


def test_a_mail_in_the_list_is_opened_there(make, front):
    front("brave", GMAIL + " - Brave")
    a = make(tabs(GMAIL, el("item", "Dropbox, 3 new jobs for you", invokable=True), el("item", "LinkedIn, invitations", invokable=True)), planner=FakePlanner())
    a.run(tidy("Uh open the drop box uh mail."))
    assert a.eye.invoked == ["Dropbox, 3 new jobs for you"]


def test_misheard_names_of_apps(tmp_path):
    from swoop.win.apps import Apps
    apps = Apps.__new__(Apps)
    apps.index = {"brave": "x", "notepad": "y", "spotify": "z", "calculator": "c"}
    assert Apps.find(apps, "Brau")[1] == "brave"
    assert Apps.find(apps, "brand new thing") is None and Apps.find(apps, "report") is None


@pytest.mark.parametrize("said, up", [("Scroll down more.", False), ("Scroll up a little bit.", True), ("scroll down a bit more", False)])
def test_scrolling_more(said, up):
    step = reflex.one(said)
    assert step.do == "scroll" and (step.n < 0) == up


def test_paused_is_not_playing_whatever_the_button_says(make, front):
    front("spotify", "Spotify")
    a = make(video(), planner=FakePlanner((Step("press", "k"), None), (Step("done", "The video is playing."), None)))
    now = playing(playing=False, app="Spotify.exe")
    a.run("play the roses by the chain smoker")
    assert now.playing


def test_what_should_play_is_never_guessed_to_be_a_command():
    for said in ("play lofi beats", "play something calm", "put on some jazz", "play the one with halsey"):
        assert not commands.guessable(said, "msedge", YT)


def test_the_player_that_was_paused_is_the_one_checked():
    from types import SimpleNamespace as N

    from swoop.win.media import Player
    state = {"MSEdge": 4, "Brave.X": 4}
    sessions = [N(source_app_user_model_id=n, get_playback_info=lambda n=n: N(playback_status=state[n])) for n in state]
    p = Player("msedge")
    assert p.choose(sessions, "Brave.X").source_app_user_model_id == "MSEdge"
    state["MSEdge"] = 5
    assert p.choose(sessions, "Brave.X").source_app_user_model_id == "MSEdge"
    assert Player("msedge").choose(sessions, "").source_app_user_model_id == "Brave.X"  # a new "pause" is about what can be heard


@pytest.mark.parametrize("title, yes", [("Roses - YouTube - Brave", True), ("Roses - YouTube and 1 more page - Personal - Microsoft Edge", True), ("YouTube", True),
                                        ("(3) Roses - YouTube and 12 more pages - Microsoft\u200b Edge", True), ("How YouTube works - Wikipedia - Brave", False)])
def test_knows_youtube_by_its_title(title, yes):
    assert commands.on_youtube("msedge", title) == yes
