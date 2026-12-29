"""Found by reading the code against itself: each of these did something wrong, some of it something dangerous."""
import pytest
from conftest import FakePlanner, FakePlayer, el, snap

from swoop import commands, ground, reflex, safety
from swoop.planner import is_question
from swoop.reflex import Step
from swoop.win.media import Playing

CHAT = ("whatsapp", "WhatsApp")
WEB = ("brave", "Shop - Brave")


class Model(FakePlanner):
    """Gives up at once, so that a test sees that the request got as far as the model."""

    def next(self, snap, request, *a, **k):
        self.asked.append(request)
        raise LookupError("model")


@pytest.mark.parametrize("said", ["send hi to mummy", "delete the mail from github", "delete the third mail", "delete the last word", "delete everything", "reply ok to priya", "forward this to asha", "save as pdf"])
def test_a_button_is_not_half_a_sentence(make, said):
    a = make(snap(*CHAT, *[el("button", n) for n in ("Send", "Delete", "Reply", "Forward", "Save")]), planner=Model())
    a.run(said)
    assert not a.hands.log and a.planner.asked


@pytest.mark.parametrize("said, name", [("delete this mail", "Delete"), ("like the video", "Like this video"), ("archive it", "Archive"), ("send it", "Send")])
def test_a_button_and_nothing_more(make, said, name):
    a = make(snap(*CHAT, el("button", name)), planner=Model())
    a.run(said)
    assert a.hands.log[0][0] == "click" and not a.planner.asked


@pytest.mark.parametrize("said, there", [("click install", "Uninstall"), ("click subscribe", "Unsubscribe"), ("click follow", "Unfollow"), ("click connect", "Disconnect"), ("click save", "Don't save"),
                                         ("click enable", "Disable"), ("click order", "Cancel order")])
def test_never_the_opposite(make, said, there):
    a = make(snap(*WEB, el("button", there)), planner=Model())
    a.run(said)
    assert not a.hands.log


@pytest.mark.parametrize("said, there", [("click the photo", "Delete photo"), ("open playlist", "Delete playlist"), ("click on priya", "Call Priya")])
def test_a_risk_nobody_named_is_asked_about(make, said, there):
    a = make(snap(*WEB, el("button", there)), planner=Model())
    a.run(said)
    assert not a.hands.log and a.events.asked


@pytest.mark.parametrize("said, there", [("click don't save", "Don't save"), ("click uninstall", "Uninstall"), ("click cancel", "Cancel"), ("click unsubscribe", "Unsubscribe")])
def test_what_was_named_is_pressed(make, said, there):
    a = make(snap(*WEB, el("button", there)), planner=Model())
    a.run(said)
    assert a.hands.log and not a.events.asked


def test_a_long_title_is_no_risk():
    link = el("link", "How to install Windows and delete junk files in 2026")
    assert safety.judge(Step("click", target="first result", literal=True), snap(*WEB, link), link).go == "yes"


def test_continue_plays_on(make):
    a = make(snap("spotify", "Spotify", el("button", "Home")), planner=Model())
    FakePlayer.now_ = Playing("Spotify", "A song", "", True, 0, 100, True, True, True)
    a.run("pause")
    a.run("continue")
    assert FakePlayer.now_.playing


@pytest.mark.parametrize("again", ["continue", "keep going", "play it again", "play again"])
def test_nothing_is_sent_twice(make, again):
    a = make(snap(*CHAT, el("button", "Send")), planner=Model())
    a.run("click send")
    a.run(again)
    assert len(a.hands.log) == 1


def test_keep_going_scrolls_on(make):
    a = make(snap(*WEB, el("button", "Home")))
    a.run("scroll down")
    a.run("keep going")
    assert len(a.hands.log) == 2


def test_a_no_is_not_forgotten(make):
    a = make(snap(*CHAT, el("button", "Archive"), el("button", "Delete")), planner=Model())
    a.planner.meaning = {"no, the other one": "click delete"}
    a.run("click archive")
    a.run("no, the other one")
    a.run("try again")
    assert len(a.events.asked) == 2 and len(a.hands.log) == 1


@pytest.mark.parametrize("said, n", [("how do i save and quit", 1), ("what happens if i save and close this", 1), ("google how to copy and paste", 1), ("search for how to open and close a file", 1),
                                     ("search for lofi and play the first one", 2), ("google cats and open the first result", 2), ("open brave and close spotify", 2), ("google how to bake bread and then open notepad", 2)])
def test_where_one_command_ends(said, n):
    assert len(reflex.parts(said)) == n


@pytest.mark.parametrize("said", ["reply saying i will come on monday, not today", "search for shoes, not nike", "send a mail to asha saying i am fine, not sick"])
def test_not_inside_a_message(said):
    assert " ".join(reflex.parts(said)) == said


@pytest.mark.parametrize("said, n", [("twenty one", 21), ("click twenty one", 21), ("number twenty three", 23), ("two please", 2), ("press 2", 2), ("the second one", 2), ("21", 21)])
def test_numbers_as_they_are_said(make, said, n):
    a = make(snap(*WEB, *[el("button", f"B{i}") for i in range(1, 31)]), planner=Model())
    a.run("show numbers")
    a.run(said)
    assert a.events.steps[-1][0] == f"clicked B{n}"


def test_the_model_does_not_press_enter_by_the_back_door(make):
    a = make(snap(*CHAT, el("field", "Message")), planner=FakePlanner((Step("type", "I will not come\n"), None), (Step("done", "Done."), None)))
    a.run("tell them something nice")
    assert a.hands.log == [("type", "I will not come")]
    assert safety.judge(Step("type", "a\nb"), snap(*CHAT)).go == "ask"
    assert safety.judge(Step("type", "a\nb"), snap("notepad", "x")).go == "yes"


def test_what_failed_was_not_done(make):
    a = make(snap(*WEB, el("button", "Home")), planner=FakePlanner((Step("click"), "Home"), (Step("done", ""), None)))
    assert "Closed" not in a.run("close spotify")


@pytest.mark.parametrize("said", ["what does this error mean on my screen", "explain the error 404 on the screen", "delete the old invoice on the screen"])
def test_on_the_screen_is_not_always_a_click(make, said):
    a = make(snap(*WEB, el("link", "What does error 404 mean and how to fix"), el("link", "Old invoice March")), planner=Model())
    a.run(said)
    assert not a.hands.log


@pytest.mark.parametrize("said, text", [("write please call me back, thank you", "please call me back, thank you"), ("type see you right now", "see you right now"), ("type are you coming?", "are you coming?"),
                                        ("type thank you", "thank you"), ("Write SSH.", "SSH"), ("type hello please", "hello")])
def test_dictation_keeps_its_ending(said, text):
    assert reflex.one(said).text == text


@pytest.mark.parametrize("said", ["write a mail to hr", "write me a mail", "write a leave application", "write an apology to asha"])
def test_what_has_to_be_thought_up(said):
    assert reflex.one(said) is None


def test_writing_in_an_app(make):
    a = make(snap("notepad", "Untitled - Notepad"), planner=Model())
    a.run("write hello world in notepad")
    assert a.apps.opened == ["notepad"] and a.hands.log == [("type", "hello world")]
    a.run("write i will be there in the morning")
    assert a.hands.log[-1] == ("type", "i will be there in the morning")


def test_next_is_the_button_in_a_setup(make):
    a = make(snap("setup", "Setup Wizard", el("button", "Back"), el("button", "Next >")), planner=Model())
    FakePlayer.now_ = Playing("Spotify", "A song", "", True, 0, 100, True, True, True)
    a.run("next")
    assert a.hands.log[0][0] == "click" and FakePlayer.now_.title == "A song"


@pytest.mark.parametrize("said, name", [("next one", "next"), ("play the next one", "next"), ("skip this one", "next"), ("previous one", "previous"), ("post the video", None), ("change this", None)])
def test_media_words(said, name):
    assert (commands.understand(said) or (None,))[0] == name


@pytest.mark.parametrize("said", ["where is the taj mahal", "how to uninstall this app", "how can i change the font", "should i update this"])
def test_questions(said):
    assert is_question(said)


def test_off_does_not_turn_it_on(make):
    a = make(snap("brave", "x - YouTube - Brave", el("button", "Subtitles/closed captions (c)", state="off")), planner=Model())
    assert a.run("turn off subtitles") == "Captions are already off." and not a.hands.log
    a.run("turn on subtitles")
    assert a.hands.log == [("press", "c")]


def test_for_good_is_always_asked(make):
    a = make(snap("explorer", "Files"))
    a.run("press shift delete")
    assert a.events.asked and not a.hands.log


def test_google_things():
    assert reflex.one("google maps").text == "google maps" and "search?q=cats" in reflex.one("google cats").text


def test_opposites():
    assert ground.reverses("install", "uninstall") and ground.reverses("dislike", "like") and not ground.reverses("like", "like this video") and not ground.reverses("do", "undo")


def test_one_risky_word_does_not_stand_for_another(make):
    a = make(snap(*CHAT, el("button", "Send"), el("button", "Home")), planner=Model())
    a.planner.meaning = {"subscribe to it": "click send"}
    a.run("click home")
    a.run("subscribe to it")
    assert a.events.asked and len(a.hands.log) == 1


@pytest.mark.parametrize("said, same", [("no no, reduce volume", "reduce volume"), ("no no, new tab", "new tab"), ("go to tab 3 now", "go to tab 3"), ("let's go to 5 minutes", "go to 5 minutes"), ("let's go home", "go home"),
                                        ("play lofi beats bro", "play lofi beats"), ("play the next video now", "play the next video"), ("play apocalypse now", "play apocalypse now"), ("type hello bro", "type hello bro"),
                                        ("no, the other one", "no, the other one")])
def test_words_around_the_command(said, same):
    assert reflex.clean(said) == same
