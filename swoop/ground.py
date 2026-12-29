"""From words to a control on screen, without a model."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .win.eye import CLICKABLE, Element

_KIND = {"button": {"button", "link", "tab"}, "link": {"link"}, "tab": {"tab"}, "checkbox": {"checkbox"},
         "box": {"field", "combobox", "checkbox"}, "field": {"field", "combobox"}, "bar": {"field", "combobox"},
         "menu": {"menuitem", "button", "combobox"}, "option": {"radio", "item", "menuitem"},
         "icon": {"button", "link", "item"}, "dropdown": {"combobox"}}
_SAME = [{"settings", "preferences", "options"}, {"search", "find"}, {"close", "dismiss"}, {"ok", "okay"},
         {"sign in", "log in", "login"}, {"sign out", "log out", "logout"}, {"delete", "remove"},
         {"new", "create", "compose"}, {"send", "submit"}, {"menu", "more", "more options"}]


def norm(text: str) -> str:
    text = re.sub(r"\((?:ctrl|alt|shift|win)[^)]*\)|\b(?:ctrl|alt|shift)\+\S+", " ", text.casefold())  # "Save (Ctrl+S)"
    text = text.replace("&", " and ") if " & " in text else text.replace("&", "")
    return " ".join(re.sub(r"[^\w\s+#.%-]", " ", text).split())


_GENERIC = set("the a an my this that one from of for by about with to in on named called mail email message chat file folder document "
               "video song page link button item result".split())


_NOT = re.compile(r"\b(?:don t|do not|not|never|cancel)\b")
_TURNED = [("enable", "disable"), ("allow", "block"), ("accept", "decline"), ("lock", "unlock"), ("show", "hide"), ("open", "close"), ("start", "stop"), ("join", "leave")]


def reverses(want: str, name: str) -> bool:
    """"Install" and "Uninstall" look alike and are the very opposite. Both as norm() gives them."""
    a, b = set(want.split()), set(name.split())
    for one, other in ((a, b), (b, a)):
        if any(p + w in other and p + w not in one for w in one if len(w) > 2 for p in ("un", "dis")):
            return True
    return any(x in a and y in b and x not in b and y not in a or y in a and x in b and y not in b and x not in a for x, y in _TURNED) or bool(
        _NOT.search(name) and not _NOT.search(want) and a & b and len(b) < 6)


def _by_words(want: str, pool: list[Element]) -> list[Element]:
    """"The mail from GitHub": the only control that has all the words that say something."""
    pool = [e for e in pool if not reverses(want, norm(e.name))]
    words = [w for w in want.split() if w not in _GENERIC]
    if not words or max(map(len, words)) < 3:
        return []
    joined = "".join(words)
    if len(words) > 1 and len(joined) > 5:  # "drop box" is Dropbox
        if hits := [e for e in pool if joined in norm(e.name).replace(" ", "")]:
            return hits
    if len(words) == len(want.split()):
        return []
    return [e for e in pool if all(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", norm(e.name)) for w in words)]


@dataclass
class Match:
    element: Element | None = None
    others: list[Element] = field(default_factory=list)  # as good as each other: ask
    score: float = 0


def _score(want: str, element: Element) -> float:
    name = norm(element.name)
    if not name or reverses(want, name):
        return 0
    if name == want:
        return 100
    for group in _SAME:
        if want in group and name in group:
            return 93
    words = name.split()
    if name.startswith(want + " "):
        return 92 - min(len(words), 12) * 0.5
    if re.search(rf"(?<!\w){re.escape(want)}(?!\w)", name):
        return 86 - min(len(words), 14) * 0.5
    if len(want) < 4:  # "OK" must not find "Book"
        return 0
    return fuzz.ratio(want, name) * 0.9


_LENGTH = re.compile(r"\b\d+ (?:hours?|minutes?|seconds?)\b(?! ago)", re.I)


_WHEN = re.compile(r"\b\d{1,2}[:.]\d{2}\b|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d{1,2}\b|\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|yesterday", re.I)


def _in_view(e: Element, page: tuple[int, int, int, int]) -> bool:
    """On the page. A browser's hidden favorites bar lies half behind its top edge."""
    (x, y), high = e.center, max(1, e.rect[3] - e.rect[1])
    return page[0] <= x < page[2] and page[1] <= y < page[3] and page[1] - e.rect[1] < high * 0.25


def _column(elements: list[Element], page: tuple[int, int, int, int]) -> list[Element]:
    """The results of a search page. They stand under each other with something in between; menus and filters are packed."""
    links = [e for e in elements if e.role == "link" and _in_view(e, page) and e.name.strip()]
    ends: dict[tuple[str, str], int] = {}
    for e in links:
        w = norm(e.name).split() or [""]
        ends[w[0], w[-1]] = ends.get((w[0], w[-1]), 0) + (len(w) > 2)
    best, most = [], 0
    for first in links:
        column = sorted((e for e in links if abs(e.rect[0] - first.rect[0]) <= 2), key=lambda e: e.rect[1])
        # "Apply Sony filter to narrow results", "Apply Bose filter to narrow results"
        column = [e for e in column if ends[(w := norm(e.name).split() or [""])[0], w[-1]] < 3]
        wide = max((e.rect[2] - e.rect[0] for e in column), default=0)
        full = [e for e in column if e.rect[2] - e.rect[0] >= wide - 2]
        column = full if len(full) > 1 else column  # titles as wide as the column. Prices and formats below them are not
        if len(column) < 2:
            continue
        steps = sorted((b.rect[1] - a.rect[1]) / max(1, a.rect[3] - a.rect[1]) for a, b in zip(column, column[1:], strict=False))
        size = sum((e.rect[2] - e.rect[0]) * (e.rect[3] - e.rect[1]) for e in column)
        if steps[len(steps) // 2] >= 1.3 and size > most:
            best, most = column, size
    return best


def results(elements: list[Element], kind: str = "", page: tuple[int, int, int, int] | None = None) -> list[Element]:
    """The things a page or list is about, without its menus and the browser around it, one entry each."""
    out: list[Element] = []
    if (timed := sum(bool(_LENGTH.search(e.name)) for e in elements)) and (kind in ("video", "song") or kind in ("one", "result") and timed > 2):
        elements = [e for e in elements if _LENGTH.search(e.name)]  # what can be played says how long it is
    if kind in ("mail", "email", "message"):  # a mail in a list says from whom, about what and when
        if dated := [e for e in elements if e.role == "item" and e.name.count(",") >= 2 and _WHEN.search(e.name)]:
            elements = dated
    elif page and kind in ("one", "result", "item", "option", "product", "article") and timed <= 2:
        found = [e for e in _column(elements, page) if not norm(e.name).startswith(("sponsored", "ad "))]
        if len(found) > 1:
            return found
    for e in elements:
        name = norm(e.name)
        if page and not _in_view(e, page) or name.startswith(("sponsored", "ad ")):
            continue
        if e.role not in ("link", "item") or (e.role == "link" and len(name.split()) < 3):
            continue
        # A video is a picture, a title and a channel: three links with almost the same words.
        if any(name in norm(o.name) or norm(o.name) in name for o in out[-3:]):
            continue
        out.append(e)
    return out


def on_screen(want: str, elements: list[Element], page=None) -> tuple[Element | None, float]:
    """The one thing on screen that most of these words are about, and how many of them it has. None if two fit equally well."""
    words = [w for w in norm(want).split() if w not in _GENERIC and w not in _SMALL]
    pool = [e for e in elements if e.role in ("link", "item", "button", "tab", "menuitem") and (not page or page[0] <= e.center[0] < page[2] and page[1] <= e.center[1] < page[3])]
    if len(words) < 2 or not pool:
        return None, 0.0
    pairs = [a + b for a, b in zip(words, words[1:], strict=False)]  # "chain smoker" is Chainsmokers

    def cover(e: Element) -> float:
        names = norm(e.name).split()
        hit = [any(fuzz.ratio(w, n) >= 80 for n in names) for w in words]
        for i, pair in enumerate(pairs):
            if any(fuzz.ratio(pair, n) >= 85 for n in names):
                hit[i] = hit[i + 1] = True
        return sum(hit) / len(words)
    scored = sorted(((cover(e), -len(e.name), e) for e in pool),
                    key=lambda x: x[:2], reverse=True)
    top = scored[0][0]
    same = [e for s, _, e in scored if s == top]
    timed = [e for e in same if _LENGTH.search(e.name)]  # the video itself, not its channel or its picture
    names = {norm(e.name) for e in timed or same}
    return ((timed or same)[0], top) if len(names) == 1 or timed else (None, top)


_SMALL = set("some best good me it is was be in at official video please open play watch click show screen here there which called".split()) - {"best"}


def best_video(want: str, elements: list[Element], page=None) -> tuple[Element | None, float]:
    """The video that is meant among search results, and how much of the wish its title covers. In doubt the first: the site ranked them."""
    words = [w for w in norm(want).split() if w not in _GENERIC and w not in ("some", "music", "official")] or norm(want).split()
    found = [e for e in results(elements, "video", page) if _LENGTH.search(e.name)]

    def cover(e: Element) -> float:
        name = norm(_LENGTH.sub("", e.name))
        return sum(fuzz.partial_ratio(w, name) >= 85 for w in words) / len(words)
    best = max(found, key=cover, default=None)
    return best, cover(best) if best else 0.0


_NTH = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
_WHERE = re.compile(r"\s+(?:that is |which is )?(?:on|in|at|to) (?:the )?(?:(top|upper|bottom|lower)[ -]?)?(left|right|middle|center|top|bottom)?(?:[ -]?(?:hand)?[ -]?(?:corner|side))?"
                    r"(?: of (?:the |my )?(?:screen|window|page))?$", re.I)


def where(target: str) -> tuple[str, tuple[float, float] | None]:
    """"cmd on the top left corner": the name, and where on the window, 0..1 each way."""
    m = _WHERE.search(target)
    if not m or not (m[1] or m[2]) or not target[:m.start()].strip():
        return target, None
    words = f"{m[1] or ''} {m[2] or ''}".lower()
    x = 0.0 if "left" in words else 1.0 if "right" in words else 0.5
    y = 0.0 if re.search("top|upper", words) else 1.0 if re.search("bottom|lower", words) else 0.5
    return target[:m.start()].strip(), (x, y)


def _nearest(side: tuple[float, float], some: list[Element], every: list[Element]) -> Element:
    left, top = min(e.rect[0] for e in every), min(e.rect[1] for e in every)
    right, bottom = max(e.rect[2] for e in every), max(e.rect[3] for e in every)
    x, y = left + side[0] * (right - left), top + side[1] * (bottom - top)
    return min(some, key=lambda e: (e.center[0] - x) ** 2 + (e.center[1] - y) ** 2)


def find(target: str, elements: list[Element], cutoff: float = 74, page: tuple[int, int, int, int] | None = None) -> Match:
    target, side = where(target)
    want = norm(target)
    nth = re.match(r"(first|second|third|fourth|fifth|last)\s+(.+)", want)
    if nth:
        want = nth[2]
    if nth and (of := re.fullmatch(r"(\w+) (?:from|of|by|about) (.+)", want)):  # "the first mail from build alert"
        words = [w for w in of[2].split() if w not in _GENERIC]
        among = [e for e in results([e for e in elements if e.role in CLICKABLE], of[1].rstrip("s"), page)
                 if all(any(fuzz.ratio(w, n) >= 80 for n in re.split(r"[ -]", norm(e.name))) for w in words)]
        index = _NTH[nth[1]]
        return Match(among[index], score=90) if words and index < len(among) else Match()
    kinds = None
    tail = want.rsplit(" ", 1)
    if tail[-1] in _KIND:
        kinds = _KIND[tail[-1]]
        want = tail[0] if len(tail) > 1 else want
    pool = [e for e in elements if e.role in CLICKABLE]
    if nth and want.rstrip("s") in ("result", "item", "option", "one", "video", "file", "song", "mail", "email", "message", "photo",
                                    "image", "product", "article"):
        scored = [(100.0, e) for e in results(pool, want.rstrip("s"), page)]
    elif nth and want.rstrip("s") == "link":
        scored = [(100.0, e) for e in pool if e.role == "link" and (not page or _in_view(e, page))]
    else:
        scored = []
        for e in pool:
            s = _score(want, e)
            if kinds:
                s += 4 if e.role in kinds else -4
            if s >= cutoff:
                scored.append((s, e))
    if not nth and all(w in _GENERIC for w in want.split()):
        scored = [(s, e) for s, e in scored if s >= 92]  # "the video" is no name: every video has it, and "Dislike this video" too
    if not scored:
        named = _by_words(want, pool) if cutoff < 90 else []
        if len(named) > 1 and not kinds:  # "the Dropbox mail" is in the list, and not the browser tab of that name
            named = [e for e in named if e.role != "tab"] or named
        if side and len(named) > 1:
            named = [_nearest(side, named, elements)]
        return Match(named[0], score=80) if len(named) == 1 else Match(None, named[:9], 80) if named else Match()
    if nth:
        index = _NTH[nth[1]]
        top = max(s for s, _ in scored)
        same = [e for s, e in scored if s > top - 8]
        return Match(same[index], score=top) if index < len(same) else Match()
    scored.sort(key=lambda p: -p[0])
    best, element = scored[0]
    rivals = [e for s, e in scored[1:] if best - s < 3]
    if rivals and side:
        return Match(_nearest(side, [element, *rivals], elements), score=best)
    if rivals:
        return Match(None, [element, *rivals][:9], best)
    return Match(element, score=best)
