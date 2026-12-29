import pytest
from conftest import el, snap

from swoop import ground, safety
from swoop.reflex import Step
from swoop.skills import Skills


def test_exact_name_beats_longer_one():
    s = snap("a", "a", el("button", "Save as"), el("button", "Save (Ctrl+S)"), el("button", "Save all"))
    assert ground.find("save", s.elements).element.name == "Save (Ctrl+S)"


def test_twins_are_offered_not_guessed():
    s = snap("a", "a", el("button", "Reply"), el("button", "Reply"), el("button", "Delete"))
    m = ground.find("reply", s.elements)
    assert m.element is None and len(m.others) == 2


def test_kind_and_order():
    s = snap("a", "a", el("field", "Search"), el("button", "Search"), el("item", "one.pdf"), el("item", "two.pdf"))
    assert ground.find("search button", s.elements).element.role == "button"
    assert ground.find("the search box".removeprefix("the "), s.elements).element.role == "field"
    assert ground.find("second item", s.elements).element.name == "two.pdf"


def test_short_names_need_a_whole_word():
    s = snap("a", "a", el("button", "Bookmark"), el("button", "Look"))
    assert ground.find("ok", s.elements).element is None


def test_other_words_for_the_same_thing():
    s = snap("a", "a", el("button", "Settings"), el("button", "Share"))
    assert ground.find("preferences", s.elements).element.name == "Settings"


def test_the_mail_from_someone():
    s = snap("olk", "Inbox", el("item", "Asha Rao, Lunch on Friday?, 9:12"), el("item", "GitHub, Your build failed, 8:40"))
    assert ground.find("mail from github", s.elements).element.name.startswith("GitHub")
    assert ground.find("mail from nobody", s.elements).element is None


S = snap("olk", "Outlook", el("button", "Send"))


@pytest.mark.parametrize("step, element, go", [
    (Step("click"), el("button", "Send"), "ask"),
    (Step("click", target="the arrow", literal=True), el("button", "Send"), "ask"),
    (Step("click", literal=True), el("button", "Place your order"), "ask"),
    (Step("click", literal=True), el("button", "Empty Recycle Bin"), "ask"),
    (Step("click"), el("button", "Sort"), "yes"),
    (Step("click"), el("item", "Delete old files, a note"), "yes"),
    (Step("type", "x", literal=True), el("field", "PIN", password=True), "no"),
    (Step("type", "4111 1111 1111 1111", literal=True), None, "no"),
    (Step("press", "alt+f4"), None, "ask"),
    (Step("press", "ctrl+s"), None, "yes"),
    (Step("open", "evil.example.com"), None, "ask"),
])
def test_who_decides(step, element, go):
    assert safety.judge(step, S, element, "tidy my inbox").go == go


def test_they_said_send():
    assert safety.judge(Step("click", target="send", literal=True), S, S.elements[0], "now send it").go == "yes"


def test_enter_that_may_send_asks():
    assert safety.judge(Step("press", "enter"), S, None, "send hi to mom").go == "ask"
    assert safety.judge(Step("press", "enter"), S, None, "search for shoes").go == "yes"


def test_terminals_and_password_managers():
    assert safety.judge(Step("type", "rm -rf /"), snap("windowsterminal", "Terminal"), None).go == "ask"
    assert safety.judge(Step("click"), snap("keepassxc", "KeePassXC"), el("button", "Copy")).go == "no"


STEPS = [Step("open", "spotify"), Step("type", "daft punk", target="Search"), Step("click", target="Play")]


def test_learns_with_blanks(tmp_path):
    sk = Skills(tmp_path / "s.json")
    assert sk.learn("Play Daft Punk on Spotify", "explorer", STEPS).request == "play {0} on spotify"
    _, steps = Skills(tmp_path / "s.json").recall("play Miles Davis on spotify", "whatever")
    assert [s.text or s.target for s in steps] == ["spotify", "Miles Davis", "Play"]
    assert not any(s.literal for s in steps)  # remembered steps still ask before anything risky


def test_does_not_learn_words_the_model_made_up(tmp_path):
    sk = Skills(tmp_path / "s.json")
    assert sk.learn("write a poem", "notepad", [Step("type", "Rain falls on stone")]) is None


def test_an_app_skill_stays_in_its_app(tmp_path):
    sk = Skills(tmp_path / "s.json")
    sk.learn("turn on shuffle", "spotify", [Step("click", target="Enable shuffle")])
    assert sk.recall("turn on shuffle", "spotify") and not sk.recall("turn on shuffle", "vlc")


def test_forgets_what_stops_working(tmp_path):
    sk = Skills(tmp_path / "s.json")
    skill = sk.learn("turn on shuffle", "spotify", [Step("click", target="Enable shuffle")])
    sk.report(skill, False)
    sk.report(skill, False)
    assert not sk.recall("turn on shuffle", "spotify")


def test_routines(tmp_path):
    sk = Skills(tmp_path / "s.json")
    assert sk.teach("when I say movie time, set volume to 40 and open netflix") == "movie time"
    assert sk.routine("Movie time!") == "set volume to 40 and open netflix"
