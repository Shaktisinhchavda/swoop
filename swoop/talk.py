"""What was said and done before, so that "no, the other one" means something.

A follow-up is first turned into a request that makes sense alone. After that every layer
below, reflexes and learned skills included, can treat it like any other request.
"""

from __future__ import annotations

import re
import time
from collections import deque
from dataclasses import dataclass, field

_POINTER = re.compile(
    r"\b(?:it|them|those|him|her|he|she|they|same|instead|also|(?:an)?other)\b"
    r"|\b(?:there|too|again|that|ones?|that one)$"
    r"|^\w+ (?:up |to |for |on |in |from |with )?that\b(?! i\b| is\b| has\b| was\b)"
    r"|\bones? (?:that|with|from|by|in|on|under|over|below|above)\b|\b(?:in|from|on) there\b", re.I)
_CORRECTION = re.compile(r"^(?:no|nope|not|wrong|actually|sorry|i (?:mean|meant|said|wanted)|(?:what|how) about|or|rather)\b|,? not \w+(?: \w+)?$", re.I)
_AGAIN = re.compile(r"(?:(?:do|say|try|run|repeat|play)(?: it| that| this)? )?(?:once )?(?:again|one more time|once more)|repeat(?: that| it)?|same again", re.I)
_ON = re.compile(r"(?:keep going|go on|carry on|continue|resume that|finish (?:it|that|the job)|do the rest|and then)", re.I)
_WRONG = re.compile(r"(?:no|nope|wrong|that'?s (?:wrong|not (?:it|right|what i (?:said|asked|meant|wanted)))|not that(?: one)?|not this(?: one)?)", re.I)


_SMALL_TALK = [
    (re.compile(r"(?:hello|hi|hey)(?: there)?|good (?:morning|afternoon|evening)|how are you(?: doing)?(?: today)?|what'?s up", re.I), "Hi. Tell me what to open, play or do."),
    (re.compile(r"(?:thanks|thank you)(?: so much| a lot| very much)?|(?:very |that'?s )?(?:nice|great|good|cool|perfect|awesome|good job|good work|well done)", re.I), "Anytime."),
    (re.compile(r"(?:good ?)?bye(?: bye)?|good night|(?:stop|don'?t) listen(?:ing)?|go away|that'?s (?:all|it)|nothing", re.I), "Okay."),
]


def small(text: str) -> str | None:
    """An answer to talk that asks for nothing. A model would look for something to press."""
    return next((answer for pattern, answer in _SMALL_TALK if pattern.fullmatch(text.strip(" .,!?"))), None)


def points_back(text: str) -> bool:
    return bool(_POINTER.search(text) or _CORRECTION.search(text))


def corrects(text: str) -> bool:
    return bool(_CORRECTION.search(text) or _WRONG.fullmatch(text))


def again(text: str) -> bool:
    return bool(_AGAIN.fullmatch(text))


def goes_on(text: str) -> bool:
    return bool(_ON.fullmatch(text))


def just_no(text: str) -> bool:
    return bool(_WRONG.fullmatch(text))


@dataclass
class Turn:
    said: str
    request: str = ""  # what it was understood as
    did: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)  # parts that were not reached
    result: str = ""
    ok: bool = False
    idle: bool = False  # "stop", "no": nothing to refer to later
    trusted: bool = True  # False: the model put a costly word into it that nobody said
    answered: bool = False  # the result is information, not a report
    at: float = field(default_factory=time.monotonic)


class Talk:
    FRESH = 15 * 60  # later than this, "it" means something else

    def __init__(self) -> None:
        self.turns: deque[Turn] = deque(maxlen=12)

    def add(self, turn: Turn) -> None:
        self.turns.append(turn)

    def recent(self, n: int = 5) -> list[Turn]:
        now = time.monotonic()
        return [t for t in self.turns if now - t.at < self.FRESH][-n:]

    @property
    def last(self) -> Turn | None:
        return next(iter(self.recent(1)), None)

    def told(self, n: int = 5) -> list[str]:
        """The earlier requests, for understanding the next one."""
        return [f'"{t.request or t.said}"' + (f" (answer: {t.result[:140]})" if t.answered and t.ok else "") for t in self.recent(n)]

    def story(self, n: int = 3) -> str:
        """What happened lately, for the model that chooses steps."""
        lines = []
        for t in self.recent(n):
            did = "; ".join(t.did[-4:]) or t.result[:80] or "nothing"
            lines.append(f'- "{(t.request or t.said)[:120]}": {did[:200]}{"" if t.ok else " (not finished)"}')
        return "\n".join(lines)


_SMALL = set("the a an my of to in on for and with from at by is are be it that this open play search find show video results result page one ones "
             "app window current new please".split())


def faithful(new: str, *sources: str) -> bool:
    """A small model may add things nobody said. Then its version is not used."""
    known = " ".join(sources).casefold()
    words = [w for w in re.findall(r"[\w@.+#'-]+", new.casefold()) if w not in _SMALL and len(w) > 2]
    if not words:
        return bool(new.strip())
    fresh = [w for w in words if w.strip(".'-") not in known and w.rstrip("s") not in known]
    return len(fresh) <= max(1, len(words) // 5)
