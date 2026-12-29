"""What filming the demo brought up: a spoken yes that was not heard as one, and a search in the wrong place."""
import pytest
from conftest import el, snap

from swoop import reflex
from swoop.talk import Turn


@pytest.mark.parametrize("said", ["Yes.", "Yes", "yes!", "Yeah.", "Yep.", "Yes please.", "Yes, please.", "Okay, yes.", "Yes, do it.", "Do it.",
                                  "Go ahead.", "Sure.", "Send it.", "Confirm.", "Yes, send it.", "Hey Swoop, yes."])
def test_a_clear_yes(said):
    assert reflex.answer(said) is True


@pytest.mark.parametrize("said", ["No.", "Nope.", "No, don't.", "No no no.", "Cancel.", "Stop.", "Don't.", "Don’t send it.", "Do not send it.", "Wait.",
                                  "Um, no.", "Now", "Know.", "Okay, cancel.", "Never mind.", "No, yes was wrong."])
def test_a_no(said):
    assert reflex.answer(said) is False


@pytest.mark.parametrize("said", ["", "Okay.", "Hmm.", "Yes but not now.", "Yes, wait, no.", "What does it say?", "Yesterday.", "Yes to the first one.",
                                  "I am not sure.", "Please.", "Did you send it?"])
def test_anything_else_is_no_answer(said):
    assert reflex.answer(said) is None


def steps(text):
    return [reflex.one(p) for p in reflex.parts(text)]


@pytest.mark.parametrize("said, url", [
    ("Go to Wikipedia and search for black holes.", "https://en.wikipedia.org/w/index.php?search=black+holes"),
    ("open wikipedia, and look up Ada Lovelace", "https://en.wikipedia.org/w/index.php?search=Ada+Lovelace"),
    ("Open Amazon and search for a usb c cable.", "https://www.amazon.com/s?k=a+usb+c+cable"),
    ("go to github and look up ollama", "https://github.com/search?q=ollama"),
    ("open youtube and search for lofi beats", "https://www.youtube.com/results?search_query=lofi+beats"),
    ("search wikipedia for black holes", "https://en.wikipedia.org/w/index.php?search=black+holes"),
    ("search for black holes on wikipedia", "https://en.wikipedia.org/w/index.php?search=black+holes"),
    ("find running shoes on amazon", "https://www.amazon.com/s?k=running+shoes"),
])
def test_a_search_goes_where_they_said(said, url):
    (step,) = steps(said)
    assert (step.do, step.text) == ("open", url)


def test_what_comes_after_is_kept():
    first, second = reflex.parts("open youtube and search for lofi beats and open the first video")
    assert first == "search youtube for lofi beats" and second == "open the first video"


@pytest.mark.parametrize("said, first", [("open brave and search for cats", "open brave"), ("open spotify and search for jazz", "open spotify"),
                                         ("open wikipedia and google black holes", "open wikipedia"), ("open youtube and search for cats on google", "open youtube")])
def test_other_chains_stay_two(said, first):
    out = reflex.parts(said)
    assert len(out) == 2 and out[0].casefold() == first


@pytest.mark.parametrize("said", ["search for report in outlook", "find the settings button", "search this page for prices"])
def test_other_searches_stay_as_they_were(said):
    (step,) = steps(said)
    assert not step or "http" not in step.text


def test_a_search_is_told_as_one():
    from swoop.agent import past

    assert past(steps("go to wikipedia and search for black holes")[0]) == "searched Wikipedia for “black holes”"
    assert past(steps("search for lofi beats on youtube")[0]) == "searched YouTube for “lofi beats”"
    assert past(reflex.Step("open", "https://example.com/a")) == "opened example.com/a"


class Muddled:
    """A model that makes "it" mean whatever was said before."""

    def __init__(self):
        self.asked = []

    def resolve(self, request, earlier, stop=lambda: False):
        self.asked.append(request)
        return "Send Wikipedia search for black holes."

    def __getattr__(self, name):
        def never(*a, **k):
            raise AssertionError(f"the model was asked: {name}")
        return never


def screens(name):
    return (snap("msedge", "New message - Mail", el("button", "Back"), el("field", "Subject"), el("button", name)),
            snap("msedge", "Message sent - Mail", el("button", "Back")))


def test_send_it_means_what_is_on_the_screen(make):
    """It was told as "Send Wikipedia search for black holes", pressed Send, and went on to look for black holes."""
    planner = Muddled()
    agent = make(*screens("Send"), planner=planner)
    agent.talk.add(Turn("go to wikipedia and search for black holes", did=["searched Wikipedia for “black holes”"], ok=True))
    assert agent.run("Send it.") == "Pressed Send."
    assert planner.asked == [] and agent.turn.did == ["clicked Send"]


@pytest.mark.parametrize("yes", [False, True])
def test_buying_asks_even_when_they_said_buy(make, yes):
    agent = make(*screens("Buy now"), planner=Muddled(), yes=yes)
    agent.talk.add(Turn("go to wikipedia and search for black holes", did=["searched Wikipedia for “black holes”"], ok=True))
    said = agent.run("Buy it.")
    assert "undone" in agent.events.asked[0]
    assert (said, agent.turn.did) == (("Pressed Buy.", ["clicked Buy now"]) if yes else ("Okay, I didn’t.", []))


def test_without_such_a_button_the_model_is_asked(make):
    planner = Muddled()
    agent = make(snap("msedge", "Mail", el("button", "Back")), planner=planner)
    agent.talk.add(Turn("write to sam", did=["wrote \"hi\""], ok=True))
    agent.run("Send it.")
    assert planner.asked == ["Send it."]


@pytest.mark.parametrize("said, name", [("Like it.", "Like"), ("Archive it.", "Archive"), ("Submit this.", "Submit"), ("Subscribe.", "Subscribe"), ("Send!", "Send")])
def test_a_full_stop_is_no_other_word(make, said, name):
    agent = make(*screens(name), planner=Muddled())
    agent.run(said)
    assert agent.turn.did == [f"clicked {name}"]


def test_without_a_buy_button_nothing_is_tried(make):
    planner = Muddled()
    agent = make(snap("msedge", "Lamp - Shop", el("button", "Add to List"), el("button", "Add this page to favorites")), planner=planner)
    agent.talk.add(Turn("search amazon for lamps", did=["searched Amazon for “lamps”"], ok=True))
    assert "bought nothing" in agent.run("Buy it.")
    assert planner.asked == [] and agent.turn.did == []


PAGE = (5, 100, 1915, 1074)


def at(role, name, left, top, right, bottom):
    from swoop.win.eye import Element

    return Element(0, role, name, (left, top, right, bottom))


SHOP = [at("link", "Manage favorites now", 734, 83, 887, 118), at("link", "Hello, sign in Account & Lists", 1502, 106, 1653, 169),
        *[at("link", f"Apply {n} filter to narrow results", 20, 494 + 30 * i, 140, 528 + 30 * i) for i, n in enumerate(("Oak", "Brass", "Steel", "Glass"))],
        at("item", "Desk lamp in brass with a long arm $40 See options", 328, 368, 1891, 693), at("link", "Desk lamp in brass with a long arm", 651, 379, 1565, 410),
        at("link", "669 ratings", 770, 445, 806, 463), at("link", "Paperback", 651, 475, 738, 498), at("link", "See options", 652, 515, 954, 553),
        at("link", "Floor lamp with a paper shade, two sizes, bulb included", 651, 703, 1565, 794), at("link", "See options", 652, 874, 954, 912),
        at("link", "Skip to main search results", 5, 1050, 216, 1076)]
CODE = [at("link", "Manage favorites now", 734, 83, 887, 118), *[at("link", n, 25, 260 + 40 * i, 336, 300 + 40 * i) for i, n in enumerate(
            ("Code (12) results", "Repositories (142k) results", "Issues (273k) results", "Pull requests (7) results"))],
        at("link", "someone/lamp", 464, 281, 598, 311), at("link", "python", 427, 353, 471, 381), at("link", "Star", 1316, 286, 1390, 321),
        at("link", "someone/lamp-tools", 464, 479, 671, 509), at("link", "javascript", 427, 551, 501, 579), at("link", "Star", 1316, 484, 1390, 519),
        at("link", "another/lampshade", 464, 677, 691, 707)]


@pytest.mark.parametrize("page, first, second", [(SHOP, "Desk lamp in brass with a long arm", "Floor lamp with a paper shade, two sizes, bulb included"),
                                                 (CODE, "someone/lamp", "someone/lamp-tools")])
@pytest.mark.parametrize("word", ["result", "one", "item"])
def test_the_first_result_is_one(page, first, second, word):
    """On a shop it used to be a link of the browser's own favorites bar, hidden behind the page."""
    from swoop import ground

    assert ground.find(f"first {word}", page, page=PAGE).element.name == first
    assert ground.find(f"second {word}", page, page=PAGE).element.name == second


def test_updated_hours_ago_is_no_video():
    from swoop import ground

    rows = [at("link", f"Model {n}, 7B, updated {i + 2} hours ago", 701, 289 + 101 * i, 1730, 364 + 101 * i) for i, n in enumerate(("one", "two", "three"))]
    rows.insert(0, at("link", "Model zero, 7B, updated 21 days ago", 701, 188, 1730, 263))
    assert ground.find("first result", rows, page=PAGE).element.name.startswith("Model zero")


def test_buy_it_is_the_plain_button(make):
    agent = make(snap("msedge", "A book - Shop", el("button", "Buy a Reader"), el("button", "Add to cart"), el("button", "Buy Now")), planner=Muddled())
    assert agent.run("Buy it.") == "Okay, I didn’t."
    assert agent.events.asked == ["Press “Buy Now”? This can’t be undone."]


def test_buy_it_never_takes_the_next_best(make):
    agent = make(snap("msedge", "A book - Shop", el("button", "Buy a Reader"), el("button", "Add to List")), planner=Muddled())
    assert "bought nothing" in agent.run("Buy it.")
    assert agent.turn.did == []
