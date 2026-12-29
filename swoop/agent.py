"""Runs a request: reflexes first, then muscle memory, then the model."""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import replace
from datetime import datetime
from urllib.parse import quote_plus

from . import commands, ground, reflex, safety, talk
from .commands import BROWSERS
from .config import Config
from .controls import Controls
from .journal import Journal
from .planner import MEDIA, ModelError, Planner, against, is_question, named, submits
from .reflex import Step
from .skills import Skill, Skills
from .win import api, capture
from .win.apps import SITES, Apps
from .win.eye import Element, Eye, Snapshot
from .win.watch import Takeover

log = logging.getLogger(__name__)


GOOGLE = "https://www.google.com/search?q="


class Events:
    """What the interface shows. Every method may be called from the worker thread."""

    def status(self, text: str) -> None: ...
    def step(self, text: str, how: str) -> None: ...  # how: reflex, memory or model
    def understood(self, request: str) -> None: ...  # a follow-up, as a request that makes sense alone
    def target(self, rect: tuple[int, int, int, int], label: str) -> None: ...
    def marks(self, elements: list[Element]) -> None: ...
    def partial(self, text: str) -> None: ...
    def ask(self, question: str) -> bool: return False
    def finish(self, ok: bool, text: str) -> None: ...


class Stopped(Exception):
    pass


class Refused(Exception):
    pass


class Agent:
    def __init__(self, cfg: Config, eye: Eye, apps: Apps, planner: Planner | None, skills: Skills,
                 events: Events | None = None, hands=api, journal: Journal | None = None) -> None:
        self.cfg, self.eye, self.apps, self.planner, self.skills = cfg, eye, apps, planner, skills
        self.events = events or Events()
        self.hands = hands
        self.controls = Controls(eye, hands)
        self.busy = threading.Lock()
        self._stop = threading.Event()
        self.takeover: Takeover | None = None
        self.choices: list[Element] = []  # the numbers on screen, if any
        self.chosen_for: Step | None = None
        self.journal = journal or Journal(None)
        self.talk = talk.Talk()
        self.turn = talk.Turn("")
        self.waiting: list[str] = []  # what comes after the choice on screen
        self.learned: Skill | None = None  # by the last run, in case it turns out to be wrong
        self.due: tuple[Snapshot, float] | None = None  # a page that is on its way, and until when to wait for it
        self.told = ""  # what the last direct command reported
        self.corrected = False  # they said "no", and the next thing is what they meant
        self.trusted = True  # the words are the person's own and not a model's reading of them

    # -- stopping --------------------------------------------------------------

    trusted, doubted, asked_for = True, False, ""
    pace = 1.0  # tests look at made-up screens, which need no time to change

    def stop(self, why: str = "Esc or the stop button") -> None:
        if self.busy.locked():
            self.journal.write("stopped", text=why)
        self._stop.set()

    def stopped(self) -> bool:
        if not self._stop.is_set() and self.takeover and self.takeover.taken():
            self.stop("the mouse moved, or another window was chosen")
        return self._stop.is_set()

    def _check(self) -> None:
        if self.stopped():
            raise Stopped

    def _sleep(self, seconds: float) -> None:
        end = time.monotonic() + seconds * self.pace
        while (left := end - time.monotonic()) > 0:
            self._check()
            time.sleep(min(left, 0.03))

    # -- the entry point -------------------------------------------------------

    def run(self, request: str, front: int = 0) -> str:
        """Do it, and return what to tell the person."""
        # Talking over a run stops it. Give it a moment to let go before starting the next.
        if not self.busy.acquire(timeout=3 if self._stop.is_set() else 0):
            text = "I’m still working on the last one. Press Esc twice to stop it."
            self.events.finish(False, text)
            return text
        ok, text, began = False, "", time.monotonic()
        self.turn = turn = talk.Turn(request.strip(), request.strip())
        self.trusted, self.doubted, self.asked_for = True, False, ""
        try:
            self._stop.clear()
            if front and front != api.user32.GetForegroundWindow():
                self.hands.activate(front)
            self.takeover = Takeover()
            win = api.foreground()
            self.journal.write("asked", text=request, window=win.title[:90] if win else "", app=win.app if win else "")
            text = self._route(request.strip())
            ok = True
        except Stopped:
            text = "Stopped."
        except (Refused, ModelError, LookupError, TimeoutError, api.InputBlocked) as e:
            text = str(e)
        except Exception as e:  # the app must outlive one bad run
            log.exception("run failed")
            text = f"Something went wrong ({type(e).__name__})."
        finally:
            self.takeover = None
            turn.ok, turn.result = ok, text
            if not turn.idle:
                self.talk.add(turn)
            self.busy.release()  # first: whatever happens after this, the next request must get through
            self.journal.write("ended", ok=ok, text=text, seconds=round(time.monotonic() - began, 2), left=turn.left)
            self.events.finish(ok, text)
        return text

    def _route(self, request: str) -> str:
        said = reflex.clean(request).rstrip(" .!?")
        if re.fullmatch(r"stop|stop it", said, re.I) and (now := self.controls.player().now()) and now.playing:
            return self._chain(["pause"])  # nothing of ours is running, so they mean what they hear
        if re.fullmatch(r"stop|stop it|cancel|never ?mind|quit it|abort", said, re.I) or not said:
            self._clear()
            self.turn.idle = True
            return "Okay."
        if talk.small(said):
            self.turn.idle = True
            return talk.small(said)
        if self.choices:
            picked = re.fullmatch(r"(?:(?:open|click|tap|press|hit|pick|choose|select|play|take)(?: on)? )?(?:the )?(?:number |#)?(\d+|[a-z]+|\d[a-z]{2})(?: (?:one|1|option|mail|video|result))?",
                                  commands.digits(reflex.TAIL.sub("", said)), re.I)
            n = _PLACES.get(picked[1].lower(), 0) or reflex.number(picked[1], 0) if picked else 0
            n = len(self.choices) if n == -1 else n
            if n and n <= len(self.choices):
                base, after = self.chosen_for or Step("click"), self.waiting
                element = self.choices[n - 1]
                self._clear()
                self._act(Step(base.do, base.text, element.name, literal=True), self.eye.look(), element, "reflex", element.name)
                return self._chain(after) if after else self._report()
        self._clear()
        last = self.talk.last
        if self.corrected and last and not reflex.one(said):
            request = said = f"no, {said}"  # "no" came first, and this is what they meant
        self.corrected = False
        if last and (talk.corrects(said) or talk.corrects(request)):
            self.skills.unlearn(self.learned)  # what they are correcting is nothing to remember
        self.learned = None
        if talk.just_no(said):
            self.turn.idle = self.corrected = True
            return "Tell me what you meant instead."
        if talk.goes_on(said):
            if last and (last.left or not last.ok):
                self.doubted = not last.trusted
                self.turn.request = last.request
                self.turn.did = list(last.did)
                return self._chain(last.left or [last.request], fresh=False)
            if last and re.match(r"(?:keep )?scroll|page (?:up|down)", last.request, re.I):
                return self._chain([last.request])
            if (now := self.controls.player().now()) and not now.playing:
                return self._chain(["play"])
            self.turn.idle = True
            return "That is all done already." if last else "There is nothing to go on with."
        if last and talk.again(said) and not commands.understand(said):  # "play it again" is about the song
            self.doubted = not last.trusted
            return self._chain(reflex.parts(last.request))
        if (phrase := self.skills.teach(said)) is not None:
            return f"Got it. Say “{phrase}” any time."
        return self._chain(reflex.parts(self.skills.routine(said) or request))

    def _chain(self, parts: list[str], fresh: bool = True) -> str:
        """One command after the other. Each may refer to the ones before it."""
        answers: list[str] = []
        meant: list[str] = []
        for i, part in enumerate(parts):
            self._check()
            self.turn.left = parts[i:]  # if this one fails, "keep going" starts here
            request = self._resolve(part, meant) if fresh or i else part
            meant.append(request)
            self.asked_for = request
            if fresh:
                self.turn.request = " and then ".join([*meant, *parts[i + 1:]])
            if answer := self._one(request):
                answers.append(answer)
            if self.choices:
                self.waiting = parts[i + 1:]
                break
        self.turn.left = []
        return " ".join(answers) or self._report()

    def _report(self) -> str:
        """What was done, never just that it was done."""
        did = list(dict.fromkeys(self.turn.did))[-3:]
        if not did:
            return "There was nothing to do."
        text = ", then ".join([", ".join(did[:-1]), did[-1]] if len(did) > 1 else did)
        return text[:1].upper() + text[1:] + "."

    def _resolve(self, part: str, meant: list[str]) -> str:
        """Fill in what "it" and "no, the other one" mean, from what was said before."""
        self.trusted = not self.doubted
        earlier = [*self.talk.told(), *(f'"{m}"' for m in meant)]
        if not earlier or not self.planner or not talk.points_back(part) or commands.understand(part):
            return part
        step = reflex.one(part)
        if step and (step.do not in ("open", "switch", "click", "double", "right", "point", "close") or step.id
                     or re.match(r"(?:first|second|third|fourth|fifth|last) ", step.target)
                     or not talk.points_back(step.text or step.target) and not talk.corrects(part)):
            return part  # "close it" and "save that" are about the window in front
        if _BUY_IT.fullmatch(reflex.clean(part)) or _DO_IT.fullmatch(reflex.clean(part)) and self._fits(part)[1]:
            return part  # "send it" with a Send button right there. What was said before has nothing to do with it
        self.events.status("Thinking")
        new = self.planner.resolve(part, earlier, self.stopped)
        self._check()
        if new.casefold().strip(" .!?") != part.casefold().strip(" .!?"):
            # If only the model says "delete", nobody has said it.
            costly = lambda t: {m[0].casefold() for m in re.finditer(safety.RISKY.pattern + r"|\b(?:close|quit|exit)\b", t, re.I)}  # noqa: E731
            self.trusted = self.trusted and not costly(new) - costly(part)  # "subscribe" is no licence to "send"
            self.turn.trusted = self.turn.trusted and self.trusted
            self.journal.write("understood", text=new, said=part)
            self.events.understood(new)
        return new

    def _one(self, request: str) -> str:
        """The most direct way first: tell Windows, press a shortcut, press a button, and only then plan."""
        win = api.foreground()
        app, title = (win.app, win.title) if win else ("", "")
        if found := commands.understand(request):
            if (told := self._same_word(request, found[0], app, title)) is not None:
                return told
            return self._command(*found)
        bare = re.search(r"^(.+) (?:of|in|on) (?:the |my )?([\w .+-]{2,30}?)[ .!?]*$", request, re.I)
        if bare and win and (found := self.apps.find(bare[2])) and found[0] == "app" and (there := self.apps.running(found[1])) and there.hwnd == win.hwnd:
            if short := commands.shortcut(bare[1], app, title):  # "the other tab of VS Code", with VS Code in front
                return self._shortcut(short, request)
        if short := commands.shortcut(request, app, title):
            return self._shortcut(short, request)
        if commands.on_youtube(app, title) and _COMMENTS.fullmatch(reflex.clean(request)):
            self.events.step("scrolled to the comments", "reflex")
            if not self.controls.to_comments(self._check):
                raise LookupError("I scrolled down, but there are no comments here.")
            if self.takeover:
                self.takeover.mark()
            return "Here are the comments."
        if (told := self._in_code(request, app, win)) is not None:
            return told
        if re.fullmatch(r"play (?:it|that|this)[ .!]*", request, re.I) and (commands.on_youtube(app, title) or app == "spotify"):
            player = self.controls.player(app, playing=False, title=title)
            if (now := player.now()) and player.owns(now.app) and not now.playing:
                return self._command("play", 0)
        if (told := self._seen(request, app, title)) is not None:
            return told
        if what := commands.to_play(request, app, title):
            return self._play(what, commands.on_youtube(app, title))
        if (told := self._write_in(request, win)) is not None:
            return told
        if step := reflex.one(request):
            try:
                return self._reflex(step if self.trusted else replace(step, literal=False))
            except LookupError as miss:
                if not self.planner:
                    raise
                self.journal.write("missed", text=str(miss))
        elif (told := self._button(request)) is not None:
            return told
        if _BUY_IT.fullmatch(reflex.clean(request)):  # with money, nobody goes looking for another way
            raise LookupError("I don’t see a button for that here, so I bought nothing.")
        if reflex.YES_NO.fullmatch(request.strip()):
            self.turn.idle = True
            return "Okay."
        if self.planner and not is_question(request) and (table := commands.guessable(request, app, title)):
            self.events.status("Thinking")
            hit = self.planner.route(request, {n: c.about for n, c in table.items()}, f"{title[:70]} ({app})", self.stopped)
            self._check()
            if hit:
                self.journal.write("understood", text=f"{hit[0]}{f' {hit[1]}' if hit[1] else ''}", said=request)
                if table[hit[0]].keys:
                    return self._shortcut(table[hit[0]], request)
                if not (hit[0] in ("seek", "volume set", "brightness set") and not re.search(r"\d", commands.digits(request))):
                    return self._command(hit[0], hit[1] or (0 if hit[0].endswith("set") else 10))
        return self._think(request)

    def _seen(self, request: str, app: str, title: str) -> str | None:
        """Something they can see and name: "the best day of my life by American authors that is on the screen"."""
        bare = commands.ON_SCREEN.sub("", request.strip(" .!?,"))
        said_so = bare != request.strip(" .!?,")
        if is_question(request):
            return None
        verb = re.match(r"(?:open|play|watch|click(?: on)?|show(?: me)?|select|choose|start)\s+", bare, re.I)
        if not verb and reflex.VERB.match(bare):
            return None  # "delete the invoice on the screen" is not "open" it
        thing = bare[verb.end():] if verb else bare
        if not said_so and (verb or is_question(request) or len(thing.split()) < 3 or reflex.one(request) or re.match(r"[a-z]+ (?:the|this|that|it|my|me|a|to|on|for)\b", thing, re.I)):
            return None  # a sentence with a verb is a command, and has its own ways
        snap = self._fresh()
        element, cover = ground.on_screen(thing, snap.elements, snap.page)
        if not element or cover < (0.6 if said_so else 0.99):
            return None
        self._act(Step("click", target=element.name, literal=self.trusted), snap, element, "reflex")
        if _LASTS.search(element.name) and commands.on_youtube(app, title):
            return self._now_plays(element)
        return ""

    def _now_plays(self, video: Element) -> str:
        self.events.status("Checking")
        name = _LASTS.split(video.name)[0].strip(" ,")
        if not self.controls.plays(video.name):
            raise LookupError(f"I opened “{name}”, but it isn’t playing yet. Say “play” to start it.")
        return f"Playing “{name}”."

    def _play(self, what: str, here: bool) -> str:
        """Search YouTube, take the best match that is a video, and see that it plays."""
        snap = self._fresh() if here else None
        video, cover = ground.best_video(what, snap.elements, snap.page) if snap else (None, 0)
        if not video or cover < (0.75 if len(what.split()) > 3 else 1) or len(what.split()) < 2:  # not on this page already
            box, end = None, time.monotonic() + 2.5
            while here and not box:  # the page may still be loading
                box = next((e for e in snap.elements if e.role in ("field", "combobox") and ground.norm(e.name) == "search"), None)
                if box or time.monotonic() > end:
                    break
                self._sleep(0.2)
                snap = self.eye.look()
            if box:
                self._act(Step("type", what, target=box.name, literal=self.trusted), snap, box, "reflex")
                snap = self.settle(snap, 5.0, new_page=True)
            else:
                from urllib.parse import quote_plus
                self._act(Step("open", "https://www.youtube.com/results?search_query=" + quote_plus(what), literal=self.trusted), Snapshot(api.foreground()), None, "reflex")
                snap = self._fresh()
            end = time.monotonic() + 4
            while not (video := ground.best_video(what, snap.elements, snap.page)[0]) and time.monotonic() < end:
                self._sleep(0.2)
                snap = self.eye.look()
            if not video:
                raise LookupError(f"I found no video for “{what}”.")
        self._act(Step("click", target=video.name, literal=self.trusted), snap, video, "reflex")
        return self._now_plays(video)

    def _same_word(self, request: str, name: str, app: str, title: str) -> str | None:
        """"Next" in a setup window is its Next button, and not the song that plays behind it."""
        word = ground.norm(reflex.clean(request))
        if name not in ("next", "previous", "restart") or word not in ("next", "skip", "previous", "back", "restart") or commands.on_youtube(app, title) or app == "spotify":
            return None
        snap = self._fresh()
        button = next((e for e in snap.elements if e.role in ("button", "link") and ground.norm(e.name) == word), None)
        if not button:
            return None
        self._act(Step("click", target=button.name, literal=self.trusted), snap, button, "reflex")
        return ""

    def _write_in(self, request: str, win) -> str | None:
        """"Write hello in Notepad": there, and not wherever the cursor is, "in Notepad" included."""
        m = re.fullmatch(r"((?:type|write|dictate) .+?) (?:in|into|on) (?:the |my )?([\w .+-]{2,30}?)(?: app| window)?[ .!]*", reflex.clean(request), re.I | re.S)
        found = self.apps.find(m[2]) if m else None
        if not found or found[0] != "app" or m[2].casefold() not in (found[1].casefold(), *found[1].casefold().split()):
            return None
        step, there = reflex.one(m[1]), self.apps.running(found[1])
        if not (there and win and there.hwnd == win.hwnd):
            self._act(Step("open", m[2], literal=True), Snapshot(win), None, "reflex")
            self.settle()
        front = api.foreground()
        if step and step.do == "type" and not step.target and front and front.app in safety.EDITORS:
            self._act(step if self.trusted else replace(step, literal=False), Snapshot(front), None, "reflex")
            return ""
        return self._think(m[1])

    def _in_code(self, request: str, app: str, win) -> str | None:
        """"Go to line 50" and "open file main.py" are a shortcut, the words and Enter."""
        if app not in ("code", "cursor", "windsurf", "vscodium"):
            return None
        said = commands.digits(request.strip(" .!?"))
        line = re.fullmatch(r"(?:go to|jump to|open|show(?: me)?)? ?(?:the )?line (?:number )?(\d+)", said, re.I)
        name = re.fullmatch(r"(?:open|go to|switch to|show(?: me)?) (?:the )?(?:file )?([\w./-]+\.\w{1,5})", said, re.I)
        if not line and not (name and not re.search(r"\.(?:com|org|net|io|in|dev|ai|app)$", name[1], re.I)):
            return None
        here = Snapshot(win)
        self._act(Step("press", "ctrl+g" if line else "ctrl+p", literal=True), here, None, "reflex")
        self._sleep(0.25)
        self._act(Step("type", (line or name)[1], literal=True), here, None, "reflex")
        self._sleep(0.1 if line else 0.6)  # the list of files is still being searched
        self._act(Step("press", "enter", literal=True), here, None, "reflex")
        return f"Line {line[1]}." if line else f"Opened {name[1]}."

    def _command(self, name: str, n: int) -> str:
        self._act(Step("command", name, n=n), Snapshot(api.foreground()), None, "reflex")
        return self.told

    def _shortcut(self, c: commands.Command, request: str = "") -> str:
        # One key for on and off. Where the button tells which it is, "off" never turns it on.
        want = "off" if re.search(r"\b(?:off|hide|disable|remove|no|without)\b", request, re.I) else "on" if re.search(r"\b(?:on|show|enable)\b", request, re.I) else ""
        looks = {"captions": r"subtitles|closed captions|captions", "shuffle": r".*\bshuffle", "repeat": r".*\brepeat"}.get(c.name)
        if want and looks and any(e.state == want for e in self._fresh().elements if e.role in ("button", "checkbox") and re.match(looks, e.name, re.I)):
            return f"{c.name.capitalize()} {'are' if c.name.endswith('s') else 'is'} already {want}."
        if c.needs and not any(e.role in ("tab", "button") and re.search(c.needs, e.name, re.I) for e in self._fresh().elements):
            return "That isn’t open."
        if c.keys.startswith("{") and c.keys.endswith("}"):
            self._act(Step("pagekey", c.keys[1:-1], target=c.name), Snapshot(api.foreground()), None, "reflex")
        else:
            self._act(Step("press", c.keys, target=c.name, literal=self.trusted), Snapshot(api.foreground()), None, "reflex")
        return f"{c.name.capitalize()}."

    def _button(self, request: str) -> str | None:
        """"Like the video", "subscribe", "archive it": a button that starts with that very word."""
        snap, fits = self._fits(request)
        if not fits:
            return None
        element, word = fits[0], ground.norm(reflex.clean(request)).split()[0].strip(".!?")
        if element.state == "on" and word in ("like", "subscribe", "follow", "save", "pin", "star", "bookmark"):
            return "That is on already."
        self._act(Step("click", target=element.name, literal=self.trusted), snap, element, "reflex")
        return f"Pressed {word.capitalize()}."

    def _fits(self, request: str) -> tuple[Snapshot | None, list[Element]]:
        """The one button that these words name, and the screen it is on."""
        words = [w for w in (w.strip(".!?") for w in ground.norm(reflex.clean(request)).split()) if w]  # speech recognition ends with a full stop
        if words and words[0] in ("no", "yes", "ok", "okay", "yeah") and len(words) > 1:
            return None, []  # that is talk. Alone it may well answer a dialog
        if not 1 <= len(words) <= 5 or words[0] in ("open", "go", "play", "search", "find", "type", "write", "the", "a", "my"):
            return None, []
        snap = self._fresh()
        fits = [e for e in snap.elements if e.role in ("button", "checkbox", "menuitem", "tab") and ground.norm(e.name).replace("okay", "ok").split()[:1] == [words[0].replace("okay", "ok")]
                and not against(request, e)]
        thing = [w for w in words[1:] if w not in ("the", "this", "it", "that", "my", "now", "here", "current")]
        if thing:  # "send hi to mummy" is more than pressing Send
            plain = all(w in _PLAIN for w in thing)
            fits = [e for e in fits if all(w in ground.norm(e.name).split() for w in thing)] or [
                e for e in fits if plain and (ground.norm(e.name) == words[0] or any(w in ground.norm(e.name).split() for w in thing))]
        if not thing and (_BUY_IT.fullmatch(reflex.clean(request)) or len({ground.norm(e.name) for e in fits}) > 1):
            # "Buy Now" is what "buy it" means, and never "Buy a Kindle", not even if that is the only one.
            fits = [e for e in fits if ground.norm(e.name) in (words[0], f"{words[0]} now", f"{words[0]} it", f"{words[0]} this")]
        return snap, fits if len({ground.norm(e.name) for e in fits}) == 1 else []

    # -- reflexes --------------------------------------------------------------

    def _reflex(self, step: Step) -> str:
        if step.do in ("say", "tell"):
            self.turn.answered = True
            return step.text if step.do == "say" else _tell(step.text)
        if step.do == "clear":
            return "Okay."
        if step.do == "calculator":
            self._act(Step("open", "calculator", literal=True), Snapshot(api.foreground()), None, "reflex")
            self.settle()
            self._act(Step("press", "escape", literal=True), Snapshot(api.foreground()), None, "reflex")
            self._act(Step("type", step.text, literal=True), Snapshot(api.foreground()), None, "reflex")
            shown = [t for t in self.settle().texts if t.startswith("Display is ")]
            self.turn.answered = bool(shown)
            return shown[0].removeprefix("Display is ") if shown else ""
        if step.do == "numbers":
            snap = self._fresh(200)
            shown = [e for e in snap.elements if e.role in ground.CLICKABLE][:200]
            self._offer(shown, Step("click"))
            return "Say or type a number." if shown else "I can’t find any controls here."
        if step.do == "search":
            snap = self._fresh()
            boxes = [e for e in snap.elements if submits(e) and not re.search(r"address|url|filter", e.name, re.I)]
            if len(boxes) == 1:
                self._act(Step("type", step.text, target=boxes[0].name, literal=True), snap, boxes[0], "reflex")
                return ""
            step = Step("open", GOOGLE + quote_plus(step.text), literal=True)
        if step.do == "window" and step.text == "close this":
            win = api.foreground()
            if win and win.app in commands.TABBED:
                self._act(Step("press", commands.TABBED[win.app], target="close tab", literal=step.literal), Snapshot(win), None, "reflex")
                return "Closed the tab."
            step = replace(step, text="close")
        if step.do == "leave":
            win = api.foreground()
            if win and api.is_full(win.hwnd):
                return self._command("exit full screen", 0)
            back = "alt+left" if win and win.app in BROWSERS | {"explorer"} else "escape"
            self._act(Step("press", back, target="go back" if back != "escape" else "", literal=True), Snapshot(win), None, "reflex")
            return ""
        if step.do == "home":
            return self._home(step.text)
        if step.do in ("switch", "open") and (tab := self._tab(step.text)):
            snap, element = tab
            if element:
                self._act(Step("click", target=element.name, literal=True), snap, element, "reflex")
            return "" if element else "You’re there already."
        if step.do == "open" and " and " in step.text and not self.apps.find(step.text):
            names = [n.strip() for n in re.split(r",| and ", step.text) if n.strip()]
            if all(self.apps.find(n) for n in names):  # "open Spotify and Notepad"
                for n in names:
                    self._reflex(replace(step, text=n))
                return ""
        if step.do == "switch":
            if win := self._window(step.text):
                self._act(Step("switch", win.title, literal=True), Snapshot(api.foreground()), None, "reflex")
                return ""
            step = replace(step, do="open")
        if step.do == "open":
            if not self.apps.find(step.text):  # not an app: maybe something on the screen
                snap = self._fresh()
                if not ground.find(step.text, snap.elements, 84).score:  # "start X" is no licence to press what merely looks like X
                    raise LookupError(f"I don’t know “{step.text}”.")
                return self._ground(Step("click", target=step.text, literal=True), snap)
            self._act(step, Snapshot(api.foreground()), None, "reflex")
            return ""
        if step.do in ("click", "double", "right", "point") or (step.do == "type" and step.target):
            return self._ground(step, self._fresh())
        self._act(step, Snapshot(api.foreground()), None, "reflex")
        return ""

    def _ground(self, step: Step, snap: Snapshot) -> str:
        if step.id:
            element = snap.get(step.id)
            if not element:
                raise LookupError(f"There is no number {step.id} here.")
        else:
            match = ground.find(step.target, snap.elements, page=snap.page)
            if match.others:
                self._offer(match.others, step)
                return f"I see {len(match.others)} of those. Which number?"
            element = match.element
        if not element:
            raise LookupError(f"I can’t find “{step.target}” here.")
        if step.do == "point":
            self.events.target(element.rect, element.name)
            return f"{element.name} is right here."
        self._act(step, snap, element, "reflex")
        return ""

    def _offer(self, elements: list[Element], step: Step) -> None:
        for i, e in enumerate(elements, 1):
            e.id = i
        self.choices, self.chosen_for = elements, step
        self.events.marks(elements)

    def _clear(self) -> None:
        self.waiting = []
        if self.choices:
            self.choices, self.chosen_for = [], None
            self.events.marks([])

    def _tab(self, name: str) -> tuple[Snapshot, Element | None] | None:
        """A browser tab in front that already shows this site. None for the element: it is the tab in front."""
        win = api.foreground()
        name = re.sub(r"^(?:my|the)\s+|\s+(?:tab|page|window|site)$", "", name.casefold().strip(" ."))
        found = self.apps.find(name) if win and win.app in BROWSERS else None
        if not win or win.app not in BROWSERS or found and found[0] != "site" and name not in SITES or "://" in name:
            return None
        known = {"mail": "gmail", "email": "gmail", "inbox": "gmail"}.get(name, name)
        fits = lambda title: bool(re.search(rf"(?<!\w){re.escape(known)}(?!\w)", title.casefold()))  # noqa: E731
        if name in SITES and fits(win.title):
            return Snapshot(win), None
        snap = self._fresh()
        tabs = [e for e in snap.elements if e.role == "tab" and fits(e.name) and (not snap.page or e.center[1] < snap.page[1] or e.center[0] < snap.page[0])]
        return (snap, tabs[0]) if tabs else None

    def _home(self, name: str) -> str:
        """The first page of a site: its inbox, its feed."""
        if name and (tab := self._tab(name)):
            if tab[1]:
                self._act(Step("click", target=tab[1].name, literal=True), *tab, "reflex")
                self.settle(longest=1.2)
        elif name and not (api.foreground() and re.search(rf"\b{re.escape(name)}\b", api.foreground().title, re.I)):
            return self._reflex(Step("open", name, literal=True))
        win = api.foreground()
        if win and api.is_full(win.hwnd):
            self._command("exit full screen", 0)  # there is nothing to press on a film
        snap = self._fresh()
        links = [e for e in snap.elements if e.role in ("link", "button", "tab", "item") and re.match(r"(?:youtube home|inbox|home)(?:\W|$)", e.name, re.I)
                 and (not snap.page or e.center[1] >= snap.page[1])]
        if links:
            self._act(Step("click", target=links[0].name, literal=True), snap, links[0], "reflex")
            return "Back on the main page."
        site = next((url for n, url in SITES.items() if win and win.app in BROWSERS and re.search(rf"\b{re.escape(n)}\b", win.title, re.I)), None)
        if not site:
            raise LookupError("I don’t see a way to the main page here.")
        self._act(Step("press", "ctrl+l", target="address bar", literal=True), Snapshot(win), None, "reflex")
        self._act(Step("type", site, literal=True), Snapshot(win), None, "reflex")
        self._act(Step("press", "enter", literal=True), Snapshot(win), None, "reflex")
        return "Back on the main page."

    @staticmethod
    def _window(name: str, windows: list | None = None):
        """An open window by its app, or by words of its title."""
        name = re.sub(r"\s+(?:window|tab|app|page)$", "", name.casefold().strip())
        here = api.foreground()
        pool = [w for w in (api.windows() if windows is None else windows) if not here or w.hwnd != here.hwnd]
        words = re.findall(r"\w+", name)
        for fits in (lambda w: name in (w.app, re.split(r"\s[-–—|]\s", w.title)[-1].casefold()),
                     lambda w: words and all(re.search(rf"\b{re.escape(x)}\b", w.title.casefold()) for x in words)):
            if found := next(filter(fits, pool), None):
                return found
        return None

    # -- acting ----------------------------------------------------------------

    def _act(self, step: Step, snap: Snapshot, element: Element | None, how: str, request: str = "") -> None:
        """The only way to the hands. Everything passes the safety check here."""
        self._check()
        if step.do == "type" and not step.literal:
            step = replace(step, text=step.text.rstrip("\n"))  # a line end is Enter, and Enter is a step of its own
        verdict = safety.judge(step, snap, element, request or self.asked_for)
        if step.do == "type" and verdict.go != "no" and not (element and element.role != "field"):
            if not element and self.eye.password_focused():
                verdict = safety.Verdict("no", "That’s a password field. Please type it yourself.")
        if verdict.go == "no":
            raise Refused(verdict.why)
        if element:
            self.events.target(element.rect, element.name)
        if verdict.go == "ask":
            front = api.user32.GetForegroundWindow()
            self.events.status("Waiting for you")
            if not self.events.ask(verdict.why):
                raise Refused("Okay, I didn’t.")
            if front:
                self.hands.activate(front)  # the question may have taken the keyboard
            if self.takeover:
                self.takeover.mark()  # they had to use the mouse to answer
        line = past(step, element)
        self.events.step(line, how)
        self.journal.write("did", text=line, how=how, window=snap.title[:60])
        if self.cfg.dry_run:
            self.turn.did.append(line)
            return
        if step.do in ("type", "press", "click", "double", "right") and snap.window and self.eye.front() not in (
                0, snap.window.hwnd):
            # Decided for one window, and another one is in front now. Typing there could go anywhere.
            now = api.foreground()
            if not now or now.pid != snap.window.pid:
                raise LookupError("Another window came to the front.")
        leaves = (step.do == "press" and step.text in ("alt+left", "alt+right") or step.do == "type" and submits(element)
                  or step.do == "click" and element and element.role in ("link", "item") and len(element.name.split()) > 2)
        self._do(step, element)
        self.turn.did.append(line)  # only now: what failed was not done
        self.due = (snap, time.monotonic() + (4.0 if step.do == "type" else 3.0)) if leaves and snap.app in BROWSERS else None
        if self.takeover:
            self.takeover.mark()

    def _type(self, text: str) -> None:
        front = self.eye.front()
        sent = self.hands.type_text(text, lambda: self.stopped() or self.eye.front() != front)
        self._check()
        if sent < len(text):
            raise Refused("Another window came to the front while I was typing, so I stopped.")

    def _do(self, step: Step, element: Element | None) -> None:
        h = self.hands
        if step.do in ("click", "double", "right") or (step.do == "type" and element):
            at = self.eye.still_there(element)
            if not at:
                raise LookupError(f"“{element.name}” has just moved or gone.")
            self._sleep(0.09)  # long enough to see where it goes, and to stop it
            if step.do == "click" and self.cfg.quiet_hands and self.eye.invoke(element):
                return
            h.click(*at, button="right" if step.do == "right" else "left", times=2 if step.do == "double" else 1)
            if step.do != "type":
                return
            self.takeover and self.takeover.mark()
            self._sleep(0.06)
            if self.eye.password_focused():
                raise Refused("That’s a password field. Please type it yourself.")
            if element.value:
                h.press("ctrl+a")
            self._type(step.text)
            if submits(element):
                self._sleep(0.05)
                h.press("enter")
        elif step.do == "type":
            self._type(step.text)
        elif step.do == "command":
            self.told = self.controls.do(step.text, step.n)
        elif step.do == "pagekey":
            self.controls.page_key(step.text)
        elif step.do == "press":
            for _ in range(step.n):
                self._check()
                try:
                    h.press(step.text)
                except ValueError:
                    raise LookupError(f"There is no key called {step.text}.") from None
                if step.n > 1:
                    time.sleep(0.015)
        elif step.do == "scroll":
            win = api.foreground()
            spot = self.controls.scroll_spot(step.target) if step.target else None
            if step.target.startswith("comment") and not spot and win and commands.on_youtube(win.app, win.title) and self.controls.to_comments(self._check):
                return  # scrolled down to them, which is what was wanted
            if step.target and not spot:
                raise LookupError(f"I don’t see the {step.target} here.")
            x, y = spot or ((win.rect[0] + win.rect[2]) // 2, (win.rect[1] + win.rect[3]) // 2) if win else (None, None)
            h.scroll(step.n, x, y)
        elif step.do == "open":
            self.events.status(f"Opening {step.text}" if "://" not in step.text else "Opening")
            self.apps.open(step.text)
        elif step.do == "switch":
            win = next((w for w in api.windows() if w.title == step.text), None) or self._window(step.text)
            if not win or not h.activate(win.hwnd):
                raise LookupError(f"I couldn’t bring “{step.text[:60]}” to the front.")
        elif step.do == "volume":
            h.press("volumedown")
            for _ in range(50):
                h.press("volumedown")
            for _ in range(round(step.n / 2)):
                h.press("volumeup")
        elif step.do == "window":
            win = api.foreground()
            if win:
                h.close(win.hwnd) if step.text == "close" else h.show(win.hwnd, step.text)
        elif step.do == "close":
            found = self.apps.find(step.text)
            win = self.apps.running(found[1] if found else step.text)
            if not win:
                raise LookupError(f"{step.text} isn’t open.")
            h.close(win.hwnd)
        elif step.do == "wait":
            self._sleep(step.n)
        elif step.do == "lock":
            api.user32.LockWorkStation()

    def _fresh(self, limit: int = 120) -> Snapshot:
        """Look, but not at a page that is about to go away."""
        due, self.due = self.due, None
        if due and (left := due[1] - time.monotonic()) > 0:
            return self.settle(due[0], left, new_page=True)
        return self.eye.look(limit)

    def settle(self, before: Snapshot | None = None, longest: float = 1.6, new_page: bool = False) -> Snapshot:
        """Look until the screen has stopped changing. new_page: the old results stay up for a while, so wait for others."""
        longest *= self.pace
        end = time.monotonic() + longest
        last = self.eye.look()
        while time.monotonic() < end:
            self._sleep(0.12)
            snap = self.eye.look()
            # A playing video changes its time forever. The same controls twice is calm enough.
            calm = snap.like(last) > 0.96 and snap.elements
            if calm and before is None:
                return snap
            if calm and new_page and before.app in BROWSERS:
                # Suggestions drop down at once and look like news. A new page has a new title.
                if snap.title != before.title or (snap.like(before) < 0.3 and time.monotonic() > end - longest + 1.5 * self.pace):
                    return snap
            elif calm and (snap.like(before) < 0.9 if new_page else snap.signature() != before.signature()):
                return snap
            last = snap
        return last

    # -- memory and model ------------------------------------------------------

    def _think(self, request: str) -> str:
        self._fresh()
        snap = self.settle(longest=2.5)
        done: list[str] = []
        if self.cfg.learn and (hit := self.skills.recall(request, snap.app)):
            skill, steps = hit
            if self._replay(steps, done, request):
                self.skills.report(skill, True)
                return ""
            self.skills.report(skill, False)
            snap = self.settle()
        if not self.planner:
            raise LookupError("I need the local model for that, and it isn’t set up.")
        if is_question(request):
            return self._answer(request, snap)
        return self._loop(request, snap, done)

    def _answer(self, request: str, snap: Snapshot) -> str:
        self.events.status("Reading the screen")
        self.turn.answered = True
        about = self._asked_about(request, self.eye.around(snap))
        if about:  # another window: its words can be read from behind
            snap = self.eye.look(window=about)
        if quick := self.planner.answer_from_text(request, snap, self.stopped):
            return quick
        self._check()
        if about:
            self._act(Step("switch", about.title, literal=True), snap, None, "model")
            snap = self.settle()
        shot = capture.grab(snap.window.rect if snap.window else None) if self.planner.notes.sees else None
        return self.planner.answer(request, snap, shot, self.stopped, self.events.partial, self.talk.story()) or "I couldn’t tell."

    @staticmethod
    def _asked_about(request: str, snap: Snapshot):
        """The window a question names, if it isn't the one in front."""
        said = request.casefold()
        if re.search(r"\b(?:other|previous|last) (?:window|screen|app)\b", said):
            return snap.others[0] if snap.others else None
        for win in snap.others:
            tail = re.split(r"\s[-–—|]\s", win.title)[-1].casefold().removeprefix("microsoft ").removeprefix("google ")
            if any(len(n) > 3 and re.search(rf"\b(?:in|on|from|of|does|is) (?:the |my )?{re.escape(n)}\b", said) for n in (win.app, tail)):
                return win
        return None

    def _replay(self, steps: list[Step], done: list[str], request: str) -> bool:
        for step in steps:
            snap, element = self.settle(), None
            if step.target:
                end = time.monotonic() + 3
                while not (element := ground.find(step.target, snap.elements, 90).element):
                    if time.monotonic() > end:
                        return False
                    self._sleep(0.15)
                    snap = self.eye.look()
            try:
                self._act(step, snap, element, "memory", request)
            except LookupError:
                return False
            done.append(past(step, element))
        return True

    def _loop(self, request: str, snap: Snapshot, done: list[str]) -> str:
        app, note, history = snap.app, "", []
        tried: dict[int, set[str]] = {}  # what was pressed on each screen
        stuck = doubts = 0
        failed: dict[str, int] = {}  # what could not be done at all, and how often it was tried
        clean = not done  # only a run that went straight there is worth remembering
        for _ in range(self.cfg.max_steps):
            self._check()
            self.events.status("Thinking")
            self.eye.around(snap)
            place = snap.place()
            avoid = frozenset(tried.get(place, ()))
            if avoid:  # back where it has been before: whatever it did there did not help
                stuck, clean = stuck + 1, False
                note = note or f"{', '.join(sorted(avoid))[:120]} did not help. Try a menu or navigation button."
                if stuck > 5:
                    raise LookupError("I’m going in circles, so I stopped. Try saying it another way.")
            # After a "done" that wasn't, with nothing done at all, it has to do something first.
            try:
                choice = self.planner.next(snap, request, done, note, self.stopped, avoid, self.talk.story(), can_finish=bool(done) or not doubts,
                                           can_open=not any(f.startswith("opened") for f in failed))
            except ModelError:
                self._check()  # half an answer, because they said stop
                raise
            self._check()
            step, element, note = choice.step, choice.element, ""
            if step.do == "done":
                self.events.status("Checking")
                finished, seen, missing = self.planner.check(request, snap, done, self.stopped)
                self._check()
                if finished and MEDIA.search(request) and not self.controls.really_plays():
                    finished, missing = False, "it is loaded, but paused"
                self.journal.write("checked", finished=finished, seen=seen, missing=missing, text=step.text)
                if finished:
                    if clean and self.trusted and self.cfg.learn and not self.cfg.dry_run:
                        self.learned = self.skills.learn(request, app, history)
                    return "" if done and _EMPTY.match(step.text) else step.text
                doubts, clean = doubts + 1, False
                if doubts >= 3 or (doubts == 2 and done):
                    raise LookupError((self._report() if done else "I haven’t managed that.") + (f" Still missing: {missing.rstrip('.')}." if missing else
                                      " I can’t tell from the screen whether that is all."))
                note = f"Not finished yet: {missing or 'nothing on the screen shows it'}."
                snap = self.settle(longest=1.0)  # it may only need a moment
                continue
            if step.do == "look":
                step, element = self._by_sight(step, snap), None
                clean = False
            if step.do == "type" and ground.norm(step.text).strip(" .") == ground.norm(request).strip(" ."):
                # It didn't understand, and writes down what it heard.
                if note.startswith("Those are"):
                    raise LookupError(f"I didn’t understand “{request.strip(' .')}”.")
                note = "Those are the person's words to you, not a text to write. Do what they mean."
                continue
            line = past(step, element)
            if done[-2:] == [line, line] or (step.do in ("type", "switch", "open") and done.count(line) >= 2):
                raise LookupError("I’m going in circles, so I stopped. Try saying it another way.")
            if step.do != "sight":
                try:
                    self._act(step, snap, element, "model", request)
                except LookupError as e:
                    self.journal.write("missed", text=str(e))
                    failed[line] = failed.get(line, 0) + 1
                    if failed[line] > 1 or len(failed) > 3:
                        raise
                    note, snap, clean = f"That did not work: {e} Do something else.", self.settle(), False
                    continue
            done.append(line)
            history.append(step)
            if step.do == "click" and element:
                tried.setdefault(place, set()).add(element.name)
                clean = clean and len(element.name.split()) <= 5  # one video or mail among many, not a control to remember
            before = snap
            searched = step.do == "type" and submits(element)
            opened, self.due = bool(self.due), None
            snap = self.settle(before, 5.0 if searched else 3.0 if step.do == "click" else 1.6, new_page=bool(searched or opened))
            video = step.do == "click" and element and re.search(r"\b(?:play|watch|put on|open)\b", request, re.I) and _LASTS.search(element.name)
            if video and self.controls.plays(element.name):
                self.journal.write("checked", finished=True, seen="Windows says it is playing")
                return ""
            if step.do == "click" and element and (opened and re.match(r"(?:open|play|watch|show|go to)\b", request, re.I) or named(request, element)):
                # What was asked for may be on the screen now. Then the model gets no chance to do one thing too many.
                finished, seen, missing = self.planner.check(request, snap, done, self.stopped)
                self._check()
                self.journal.write("checked", finished=finished, seen=seen, missing=missing)
                if finished:
                    return ""
            if snap.signature() == before.signature() and step.do not in ("scroll", "press"):
                note = f"{line} changed nothing. Choose something else."
                clean = False
        raise LookupError("That took more steps than I allow myself. Say “keep going” and I’ll carry on.")

    def _by_sight(self, step: Step, snap: Snapshot) -> Step:
        self.events.status("Looking")
        shot = capture.grab(snap.window.rect if snap.window else None)
        spot = self.planner.point(step.text, shot, self.stopped)
        if not spot:
            raise LookupError(f"I can’t see “{step.text}”.")
        x, y = spot
        under = [e for e in snap.elements if e.rect[0] <= x < e.rect[2] and e.rect[1] <= y < e.rect[3]]
        element = min(under, key=lambda e: (e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1]), default=None)
        if element and element.role not in ("field", "item"):
            self._act(Step("click", target=element.name), snap, element, "model")
        else:
            self.events.target((x - 14, y - 14, x + 14, y + 14), step.text)
            if self.cfg.confirm_sight or safety.RISKY.search(step.text):
                if not self.events.ask(f"Click “{step.text}” here?"):
                    raise Refused("Okay, I didn’t.")
                if snap.window:
                    self.hands.activate(snap.window.hwnd)
                self.takeover and self.takeover.mark()
            line = f"clicked {step.text} by sight"
            self.events.step(line, "model")
            self.journal.write("did", text=line, how="sight", at_pixel=[x, y])
            self.turn.did.append(line)
            if not self.cfg.dry_run:
                self._check()
                self.hands.click(x, y)
                self.takeover and self.takeover.mark()
        return Step("sight", step.text)


_PLAIN = {"video", "song", "mail", "email", "message", "page", "post", "photo", "image", "picture", "file", "chat", "comment", "channel", "tweet", "reel", "draft"}
_BUY_IT = re.compile(r"(?:buy|order|purchase|pay(?: for)?|check ?out)(?: (?:it|this|that|them|these|one))?(?: now)?[ .!]*", re.I)
_DO_IT = re.compile(r"[a-z]+ (?:it|this|that)(?: now)?[ .!]*", re.I)
_COMMENTS = re.compile(r"(?:open|show|see|read|view|go to|scroll(?: down)? to|take me to)(?: me)?(?: up)? (?:the |its )?comments?(?: section)?[ .!?]*", re.I)
_PLACES = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "forth": 4, "fifth": 5, "5th": 5, "sixth": 6, "6th": 6, "seventh": 7, "7th": 7,
           "eighth": 8, "8th": 8, "ninth": 9, "9th": 9, "last": -1}
_LASTS = re.compile(r"\b\d+ (?:hours?|minutes?|seconds?)\b", re.I)  # how a video says its length


def past(step: Step, element: Element | None = None) -> str:
    """What was done, for the person and for the model's next turn."""
    name = element.name if element else step.target
    text = step.text if len(step.text) < 80 else step.text[:77] + "…"
    if step.do == "command":
        return f"{text} {step.n}" if text in ("volume set", "brightness set", "seek", "forward", "rewind") else text
    if step.do in ("press", "pagekey") and step.target:
        return f"{step.target} ({step.text})"
    if step.do == "type":
        verb = "searched" if submits(element) else "typed"
        return f'{verb} "{text}" in {name}' if name else f'wrote "{text}"'
    return {"click": f"clicked {name}", "double": f"double-clicked {name}", "right": f"right-clicked {name}",
            "press": f"pressed {text}" + (f" ×{step.n}" if step.n > 1 else ""),
            "open": _opened(step.text), "switch": f"switched to {text}", "scroll": f"scrolled {'down' if step.n > 0 else 'up'}{' in the ' + step.target if step.target else ''}",
            "sight": f"clicked {text}", "window": f"{text.removesuffix('e')}ed the window", "close": f"closed {text}",
            "volume": f"set the volume to {step.n}%", "wait": f"waited {step.n} s"}.get(step.do, step.do)


def _opened(text: str) -> str:
    for name, url in reflex.SEARCHES.items():
        if text.startswith(url):
            from urllib.parse import unquote_plus
            return f"searched {_NAMES.get(name, name.title())} for “{unquote_plus(text.removeprefix(url))}”"
    return f"opened {_place(text if len(text) < 80 else text[:77] + '…')}"


_NAMES = {"youtube": "YouTube", "github": "GitHub"}


def _place(text: str) -> str:
    """A web address the way a person would say it."""
    if m := re.match(r"https?://(?:www\.)?([^/]+)/.*?[?&](?:q|search_query)=([^&]+)", text):
        from urllib.parse import unquote_plus
        return f"{m[1].removesuffix('.com')} for “{unquote_plus(m[2])}”"
    return re.sub(r"^https?://(?:www\.)?|/$", "", text)


# The model's way of saying nothing.
_EMPTY = re.compile(r"\s*(?:(?:it(?:'s| is)|all|that(?:'s| is)|the (?:task|request) (?:is|has been)|everything (?:is|has been))? ?"
                    r"(?:done|finished|completed?|ok(?:ay)?|set|ready)\b.{0,24}|)$", re.I)


def _tell(what: str) -> str:
    now = datetime.now()
    if what == "time":
        return f"It’s {now:%I:%M %p}.".replace("’s 0", "’s ")
    if what == "date":
        return f"It’s {now:%A}, {now.day} {now:%B %Y}."
    import ctypes

    class Power(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                    ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
    p = Power()
    api.kernel32.GetSystemPowerStatus(ctypes.byref(p))
    if p.percent > 100:
        return "This PC has no battery."
    return f"{p.percent}%{', plugged in' if p.ac == 1 else ''}."

