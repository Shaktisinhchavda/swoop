import pytest

from swoop import reflex
from swoop.reflex import Step, compile


def did(text):
    plan = compile(text)
    return [(s.do, s.text or s.target or s.id or s.n) for s in plan.steps], plan.rest


@pytest.mark.parametrize("said, steps", [
    ("open notepad", [("open", "notepad")]),
    ("Hey Swoop, could you please open Spotify for me?", [("open", "Spotify")]),
    ("open notepad and type hello world", [("open", "notepad"), ("type", "hello world")]),
    ("open notepad, type hello, then press enter", [("open", "notepad"), ("type", "hello"), ("press", "enter")]),
    ("go to github.com", [("open", "github.com")]),
    ("press control shift t", [("press", "ctrl+shift+t")]),
    ("press ctrl + s", [("press", "ctrl+s")]),
    ("hit enter three times", [("press", "enter")]),
    ("click Save", [("click", "Save")]),
    ("click on the sign in button", [("click", "sign in button")]),
    ("double click report.docx", [("double", "report.docx")]),
    ("right-click the desktop icon", [("right", "desktop icon")]),
    ("click 12", [("click", 12)]),
    ("scroll down", [("scroll", 7)]),
    ("scroll up a bit", [("scroll", -3)]),
    ("scroll to the bottom", [("press", "ctrl+end")]),
    ("set the volume to 40%", [("volume", 40)]),
    ("set the volume to forty percent", [("volume", 40)]),
    ("work out 12 times 30 in the calculator", [("calculator", "12*30=")]),
    ("type the quick brown fox", [("type", "the quick brown fox")]),
    ("volume up", [("press", "volumeup")]),
    ("next song", [("press", "nexttrack")]),
    ("minimize this window", [("window", "minimize")]),
    ("close this", [("window", "close this")]),
    ("close spotify", [("close", "spotify")]),
    ("what's 12 times 7", [("say", "84")]),
    ("what is 15% of 80", [("say", "12")]),
    ("what time is it?", [("tell", "time")]),
    ("where is the mute button", [("point", "mute")]),
    ("show numbers", [("numbers", 1)]),
    ("google best pizza in surat", [("open", "https://www.google.com/search?q=best+pizza+in+surat")]),
    ("search for lofi beats", [("search", "lofi beats")]),
    ("play lofi beats on youtube", [("open", "https://www.youtube.com/results?search_query=lofi+beats")]),
])
def test_needs_no_model(said, steps):
    assert did(said) == (steps, "")


@pytest.mark.parametrize("said, steps, rest", [
    ("open notepad and write a poem about rain", [("open", "notepad")], "write a poem about rain"),
    ("open spotify and play some daft punk", [("open", "spotify")], "play some daft punk"),
    ("write a short email to asha about friday", [], "write a short email to asha about friday"),
    ("type three sentences about otters", [], "type three sentences about otters"),
    ("email asha that I'll be late", [], "email asha that I'll be late"),
    ("summarize this page", [], "summarize this page"),
    ("what is on my screen", [], "what is on my screen"),
    ("close the dialog", [], "close the dialog"),
])
def test_leaves_the_rest_to_the_model(said, steps, rest):
    assert did(said) == (steps, rest)


def test_quotes_are_typed_as_they_are():
    assert did('type "open the door, and close it"') == ([("type", "open the door, and close it")], "")


def test_a_literal_request_is_marked():
    assert compile("click send").steps == [Step("click", target="send", literal=True)]


@pytest.mark.parametrize("bad", ["__import__('os')", "2**999999", "9**9**9", "1/0", "()", "12"])
def test_sums_only_does_sums(bad):
    assert reflex.sums(bad) is None
