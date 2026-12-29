import pytest

from swoop.models import Notes
from swoop.agent import Agent, Events
from swoop.config import Config
from swoop.controls import Controls
from swoop.planner import Choice
from swoop.skills import Skills
from swoop.win import api
from swoop.win.eye import Element, Snapshot


REAL = api.foreground


def el(role, name, i=1, **more):
    return Element(i, role, name, (10, 30 * i, 210, 30 * i + 24), **more)


def snap(app="notepad", title="Untitled - Notepad", *elements, texts=()):
    for i, e in enumerate(elements, 1):
        e.id = i
        e.rect = (10, 30 * i, 210, 30 * i + 24)
    return Snapshot(api.Window(7, title, app, 42, "", (0, 0, 800, 600)), list(elements), list(texts))


class FakeEye:
    def __init__(self, *screens):
        self.screens = list(screens)
        self.password = False
        self.invoked = []
        self.at_front = 7
        self.others, self.behind = [], None

    def look(self, limit=120, window=None):
        return self.behind if window else self.screens[0]

    def around(self, snap):
        snap.others = self.others
        return snap

    def next(self):
        if len(self.screens) > 1:
            self.screens.pop(0)

    def still_there(self, element):
        return element.center

    def invoke(self, element):
        if element.invokable:
            self.invoked.append(element.name)
            self.next()
            return True
        return False

    def front(self):
        return self.at_front

    def focus_page(self):
        return True

    def password_focused(self):
        return self.password


class FakeHands:
    def __init__(self, eye):
        self.eye, self.log = eye, []

    def click(self, x, y, button="left", times=1):
        self.log.append(("click", x, y, button, times))
        self.eye.next()

    def press(self, keys):
        self.log.append(("press", keys))
        self.eye.next()

    def type_text(self, text, stop=lambda: False):
        self.log.append(("type", text))
        self.eye.next()
        return len(text)

    def scroll(self, n, x=None, y=None):
        self.log.append(("scroll", n))

    def activate(self, hwnd):
        return True

    def close(self, hwnd):
        self.log.append(("close", hwnd))

    def show(self, hwnd, how):
        self.log.append(("show", how))


class FakeApps:
    known = {"notepad", "spotify", "calculator", "google chrome"}

    def __init__(self):
        self.opened = []

    def find(self, name):
        name = name.lower()
        if "://" in name:
            return "site", name, name
        return ("app", name, name) if name in self.known else None

    missing = False

    def open(self, name, new=False):
        if self.missing:
            raise LookupError(f"I couldn’t find “{name}” on this PC.")
        self.opened.append(name)
        return name

    def running(self, name):
        return None


class FakePlanner:
    def __init__(self, *choices):
        self.choices, self.asked, self.at, self.quick, self.notes = list(choices), [], None, None, Notes()
        self.meaning, self.verdicts, self.resolved, self.earlier, self.could_finish = {}, [], [], "", []

    def next(self, snap, request, done, note="", stop=lambda: False, avoid=frozenset(), earlier="", can_finish=True, can_open=True):
        self.could_open = can_open
        self.earlier = earlier
        self.could_finish.append(can_finish)
        self.avoided = avoid
        self.asked.append((request, list(done), note))
        step, target = self.choices.pop(0)
        element = next((e for e in snap.elements if e.name == target), None) if target else None
        return Choice(step, element)

    def answer_from_text(self, request, snap, stop=lambda: False):
        return self.quick

    routes = {}

    def route(self, request, commands, where, stop=lambda: False):
        return self.routes.get(request)

    def resolve(self, request, earlier, stop=lambda: False):
        self.resolved.append((request, earlier))
        return self.meaning.get(request, request)

    def check(self, request, snap, done, stop=lambda: False):
        return self.verdicts.pop(0) if self.verdicts else (True, "", "")

    def answer(self, request, snap, shot, stop=lambda: False, on_text=None, earlier=""):
        return "an answer"

    def point(self, what, shot, stop=lambda: False):
        return self.at


class FakeSound:
    level, muted, light = 50, False, 60

    def volume(self, to=None):
        if to is not None:
            self.level = max(0, min(100, to))
        return self.level

    def mute(self, on):
        self.muted = on

    def brightness(self, to=None, by=0):
        self.light = to if to is not None else self.light + by
        return self.light


class FakePlayer:
    """One media session, shared by everyone who asks for it."""

    now_ = None

    def __init__(self, front="", playing=True, title=""): ...

    owns_ = True

    def owns(self, player):
        return self.owns_

    def now(self):
        return FakePlayer.now_

    def tell(self, what, seconds=0):
        n = FakePlayer.now_
        if what in ("play", "pause"):
            n.playing = what == "play"
        elif what == "seek":
            n.at = seconds
        else:
            n.title = f"the {what} one"
        return True

    def become(self, playing, longest=0):
        return FakePlayer.now_.playing == playing


class Log(Events):
    def __init__(self, yes=False):
        self.yes, self.asked, self.steps, self.marked, self.finished = yes, [], [], [], []

    def ask(self, question):
        self.asked.append(question)
        return self.yes

    def step(self, text, how):
        self.steps.append((text, how))

    def marks(self, elements):
        self.marked = elements

    def finish(self, ok, text):
        self.finished.append((ok, text))


@pytest.fixture
def make(tmp_path, monkeypatch):
    class Still:
        def mark(self): ...
        def taken(self): return False
    monkeypatch.setattr("swoop.agent.Takeover", Still)
    monkeypatch.setattr("swoop.agent.capture.grab", lambda rect=None: None)
    monkeypatch.setattr("swoop.agent.api.windows", lambda: [])

    def build(*screens, planner=None, yes=False, **cfg):
        eye = FakeEye(*screens)
        if api.foreground is REAL:  # never what the person happens to have open while the tests run
            monkeypatch.setattr(api, "foreground", lambda: eye.screens[0].window)
        agent = Agent(Config(**cfg), eye, FakeApps(), planner, Skills(tmp_path / "skills.json"), Log(yes), FakeHands(eye))
        agent.pace = 0.1
        agent.controls = Controls(eye, agent.hands, FakeSound(), FakePlayer)
        FakePlayer.now_ = None
        return agent
    return build
