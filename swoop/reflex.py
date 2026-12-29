"""Reflexes: requests that need no model at all.

A request is split into clauses and each clause is matched against a small grammar.
What matches runs in milliseconds. The first clause that does not, and everything
after it, goes to the planner, which then starts from a screen that is already right.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Step:
    """One thing to do. `target` names a control in words, `id` one on the current screen."""

    do: str
    text: str = ""
    target: str = ""
    id: int = 0
    n: int = 1
    literal: bool = False  # the person said exactly this, so it is their decision


@dataclass
class Plan:
    steps: list[Step] = field(default_factory=list)
    rest: str = ""  # what is left for the planner

    @property
    def complete(self) -> bool:
        return bool(self.steps) and not self.rest


_WAKE = re.compile(r"^(?:hey|ok|okay|yo)?[\s,]*(?:swoop|swoope?|soup)\b[\s,.:!]*", re.I)
_POLITE = re.compile(
    r"^(?:please|just|now|then|and|so|um+|uh+|okay|ok|"
    r"(?:can|could|would|will) you(?: please)?|i(?:'d| would) like (?:you )?to|i want (?:you )?to|i need (?:you )?to|"
    r"go ahead and|let'?s(?: go(?! (?:to|home|back|up|down|forward|full)\b))?(?: and)?|help me(?: to)?|"
    r"yeah|yep|yes|yup|alright|all right|right,|listen|look,|actually|bro|bhai|yaar|dude|hey|no(?=[\s,]+(?:no\b|bro\b|open|close|play|write|type|click|go|scroll|search|show|stop|press|start|put|turn|set)))(?:\b|(?<=,))[\s,.]+", re.I)
_CHAT = re.compile(r"[\s,]+(?:bro|bhai|yaar|dude|buddy)\b(?=[\s,.!?]|$)", re.I)  # said to a friend, not part of the command
_END = re.compile(r"(?:[\s,]+(?:please|for me|right now|now))+(?=[\s.!?]*$)", re.I)
_ASIDE = re.compile(r"(?:[\s,]+(?:bro|bhai|yaar|dude|buddy|please|for me))+(?=[\s.!?]*$)", re.I)
_CONTENT = re.compile(r"^(?:type|write|dictate|say|tell|message|send|reply|email|search|google|play|when i say)\b", re.I)
YES_NO = re.compile(r"(?:(?:yeah|yes|yep|yup|ya|no|nope|nah|ok|okay|alright|please|thanks|thank you|bro|hmm)[\s,.!]*)+$", re.I)
_YES = r"yes|yeah|yep|yup|ya|do it|go ahead|sure(?: thing)?|send it|confirm(?:ed)?|of course"
_NO = re.compile(r"(?:no|nope|nah|stop|cancel|don'?t|do not|wait|never ?mind)\b", re.I)
TAIL = re.compile(r"[\s,]*(?:please|for me|thanks|thank you|real quick|right now|from here|now)?[\s.!?]*$", re.I)
_NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split())} | {"once": 1, "twice": 2, "a": 1, "couple": 2, "few": 3,
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100}


def clean(text: str) -> str:
    text = text.strip().replace("’", "'").replace("“", '"').replace("”", '"')
    text = _WAKE.sub("", text, count=1)
    while (cut := _POLITE.sub("", text, count=1)) != text:
        text = cut
    if (after := re.sub(r"^(?:no[\s,.]+)+", "", text, flags=re.I)) != text:
        from .commands import understand

        text = after if understand(after) or one(after) else text  # "no no, reduce the volume". "No, the other one" needs its "no"
    if not _CONTENT.match(text):
        text = _END.sub("", _CHAT.sub("", text))
    elif re.match(r"(?:play|search|google)\b", text, re.I):
        from .commands import understand

        text = _ASIDE.sub("", text)
        text = short if understand(short := _END.sub("", text)) else text  # "play the next video now", but "play apocalypse now"
    return text.strip()


def answer(text: str) -> bool | None:
    """Yes, no, or neither. Not through clean(), which drops a "Yes." as the start of something longer.
    Only a clear yes counts: nothing may be in it but a yes and good manners."""
    text = text.replace("’", "'").strip()
    text = _WAKE.sub("", text) or text
    if re.search(rf"\b(?:{_YES})\b", text, re.I) and re.fullmatch(rf"(?:(?:{_YES}|ok|okay|alright|please|thanks|thank you|bro|um+|uh+)\b[\s,.!]*)+", text, re.I):
        return True
    bare = re.sub(r"^(?:(?:um+|uh+|oh|ok|okay|please|bro)\b[\s,.!]*)+", "", text, flags=re.I)
    # A short "no" is often heard as "now". Taking it for one is the safe side.
    return False if _NO.match(bare) or re.fullmatch(r"(?:now|know)[\s.!]*", bare, re.I) else None


def number(word: str | None, default: int = 1) -> int:
    if not word:
        return default
    word = word.strip().lower()
    return int(word) if word.isdigit() else _NUMBERS.get(word, default)


# -- the grammar ---------------------------------------------------------------

_RULES: list[tuple[re.Pattern, object]] = []


def rule(pattern: str):
    def add(fn):
        _RULES.append((re.compile(rf"^(?:{pattern})$", re.I | re.S), fn))
        return fn
    return add


_N = r"(\d+|" + "|".join(_NUMBERS) + r")"
_KEYWORD = {"control": "ctrl", "escape": "escape", "return": "enter", "page down": "pagedown", "page up": "pageup",
            "windows": "win", "back space": "backspace", "space bar": "space", "spacebar": "space", "arrow": ""}
_KEY_NAME = (r"(?:ctrl|control|shift|alt|win|windows|enter|return|tab|space ?bar|space|back ?space|delete|del|escape|esc|"
             r"home|end|page ?up|page ?down|insert|(?:up|down|left|right)(?: arrow)?|f\d{1,2}|[a-z0-9]|[-=,./;`\[\]\\+])")


def chord(text: str) -> str:
    """'control shift t' -> 'ctrl+shift+t'"""
    text = text.lower()
    for a, b in _KEYWORD.items():
        text = re.sub(rf"\b{a}\b", b, text)
    return "+".join(p for p in re.split(r"\s*\+\s*|\s+(?:and\s+)?", text.strip()) if p)


@rule(rf"(?:press|hit)(?: the)? ({_KEY_NAME}(?:(?:\s*\+\s*|\s+(?:and )?){_KEY_NAME})*)(?: keys?)?(?: {_N}(?: times)?)?")
def _press(m):
    return Step("press", chord(m[1]), n=min(number(m[2]), 50), literal=True)


@rule(rf"((?:ctrl|control|alt|shift|windows|win)(?:(?:\s*\+\s*|\s+(?:and )?){_KEY_NAME})+)")
def _chord(m):
    return Step("press", chord(m[1]), literal=True)


_SHORT = {
    "copy": "ctrl+c", "copy that": "ctrl+c", "copy this": "ctrl+c", "copy it": "ctrl+c", "paste": "ctrl+v",
    "paste it": "ctrl+v", "paste that": "ctrl+v", "cut": "ctrl+x", "undo": "ctrl+z", "undo that": "ctrl+z",
    "redo": "ctrl+y", "select all": "ctrl+a", "select everything": "ctrl+a", "save": "ctrl+s", "save it": "ctrl+s",
    "save this": "ctrl+s", "save the file": "ctrl+s", "new tab": "ctrl+t", "open a new tab": "ctrl+t",
    "open new tab": "ctrl+t", "close tab": "ctrl+w", "close this tab": "ctrl+w", "close the tab": "ctrl+w",
    "reopen tab": "ctrl+shift+t", "reopen the last tab": "ctrl+shift+t", "next tab": "ctrl+tab",
    "previous tab": "ctrl+shift+tab", "refresh": "f5", "reload": "f5", "refresh the page": "f5", "reload the page": "f5",
    "go back": "alt+left", "back": "alt+left", "go forward": "alt+right", "zoom in": "ctrl+=", "zoom out": "ctrl+-",
    "reset zoom": "ctrl+0", "full screen": "f11", "fullscreen": "f11", "find": "ctrl+f", "print": "ctrl+p",
    "new line": "enter", "enter": "enter", "escape": "escape", "tab": "tab", "backspace": "backspace",
    "switch window": "alt+tab", "switch windows": "alt+tab", "show desktop": "win+d", "show the desktop": "win+d",
    "task view": "win+tab", "take a screenshot": "win+shift+s", "screenshot": "win+shift+s",
    "open start": "win", "start menu": "win", "emoji": "win+.", "clipboard history": "win+v",
    "snap left": "win+left", "snap right": "win+right", "play": "playpause", "pause": "playpause",
    "play music": "playpause", "pause the music": "playpause", "pause music": "playpause", "resume": "playpause",
    "stop the music": "playpause", "next song": "nexttrack", "next track": "nexttrack", "skip": "nexttrack",
    "skip this song": "nexttrack", "previous song": "prevtrack", "previous track": "prevtrack",
    "mute": "volumemute", "unmute": "volumemute",
}


@rule("|".join(re.escape(k) for k in sorted(_SHORT, key=len, reverse=True)))
def _short(m):
    return Step("press", _SHORT[m[0].lower()], literal=True)


@rule(rf"(?:turn (?:the )?)?(?:volume|sound) (up|down)(?: (?:by )?{_N})?|turn (?:it|the (?:volume|sound)) (up|down)(?: a bit)?|"
      r"(louder|quieter)")
def _volume(m):
    up = (m[1] or m[3] or "").lower() == "up" or (m[4] or "").lower() == "louder"
    return Step("press", "volumeup" if up else "volumedown", n=min(number(m[2], 5), 50))


@rule(rf"(?:set |turn )?(?:the )?volume (?:to |at )?{_N}(?: ?%| percent)?")
def _volume_to(m):
    return Step("volume", n=min(number(m[1]), 100))


@rule(r"scroll(?: (up|down))?(?: (?:some )?more| further| again)?(?: (?:a |one )?(?:little )?(bit|little|lot|page))?(?: more| further)?(?: to the (top|bottom))?|scroll all the way (up|down)|"
      r"(?:go|scroll) to the (top|bottom)(?: of (?:the|this) page)?|page (up|down)|keep scrolling|"
      r"scroll(?: (?:up|down))?(?: (?:all the way|right|straight))?(?: to)?(?: (?:the|a|l|very|absolute|page))*(?: (?:down|up))? (top|bottom|end)(?: of .{2,30})?")
def _scroll(m):
    end = m[3] or m[5] or (m[7] or "").replace("end", "bottom") or {"up": "top", "down": "bottom"}.get((m[4] or "").lower())
    if end:
        return Step("press", "ctrl+home" if end.lower() == "top" else "ctrl+end", literal=True)
    up = (m[1] or m[6] or "").lower() == "up"
    size = {"bit": 3, "little": 3, "lot": 20, "page": 9}.get((m[2] or "").lower(), 7)
    return Step("scroll", n=-size if up else size)


@rule(r"(?:minimi[sz]e|hide)(?: (?:this|the|it|current|window|that))*")
def _minimize(m):
    return Step("window", "minimize")


@rule(r"(?:maximi[sz]e|make (?:it|this) bigger)(?: (?:this|the|it|current|window|that))*")
def _maximize(m):
    return Step("window", "maximize")


@rule(r"(?:(?:go|come|get|take me|bring me)(?: back)?(?: to)?|open|show(?: me)?)? ?(?:the )?(?:main|home|start|first) ?(?:screen|page)(?: (?:of|in|on|for) (?:the |my )?(.+))?|go home")
def _home(m):
    return Step("home", (m[1] or "").strip(" ."), literal=True)


@rule(r"exit|leave|get out(?: of (?:here|this|it))?|exit (?:this|it)")
def _leave(m):
    return Step("leave", literal=True)  # one level out, never the whole window


@rule(r"(?:close|quit|exit)(?: down| out)?(?: (?:this|the|it|current|window|that|app|folder|file|page|document|note))*")
def _close(m):
    # "Close this" is the smallest thing that can be meant. Whether that is a tab, the agent sees.
    whole = re.search(r"\b(?:window|app)\b|^quit", m[0], re.I)
    return Step("window", "close" if whole else "close this", literal=True)


@rule(r"(?:close|quit|exit)(?: down| out)? (?:the |my )?([\w][\w .+-]{1,40})")
def _close_app(m):
    # "close the dialog" and "close the tab on the left" are about something on screen.
    if re.search(r"\b(?:tab|tabs|dialog|popup|pop-up|menu|panel|sidebar|banner|ad|file|section|problems?|terminal|output|all|everything|on|other|without)\b", m[1], re.I):
        return None
    return Step("close", m[1].strip(), literal=True)


@rule(r"(?:open|play|watch|click|tap|select|choose|show(?: me)?|start)(?: on)? (?:the )?(first|1st|second|2nd|third|3rd|fourth|4th|fifth|5th|last|latest|newest|top|top ?most)"
      r" (one|video|song|result|link|item|e?mail|message|file|photo|image|product|option|article)s?(?: (?:of|from|by|about|named|called) (?:the |my )?([\w][\w .@&'-]{1,50}))?")
def _nth(m):
    said = m[1].lower()
    nth = {"1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth", "5th": "fifth"}.get(said, "first" if said[:3] in ("lat", "new", "top") else said)
    return Step("click", target=f"{nth} {m[2].lower()}" + (f" from {m[3].strip(' .')}" if m[3] else ""), literal=True)


@rule(r"scroll(?: (up|down))?(?: more| further)?(?: (?:a |one )?(?:little )?(?:bit|little|lot|page))?(?: (?:in|on|through|inside))? (?:the |this |these )?"
      r"(comments?|replies|chat|sidebar|playlist|description|results|list|menu|side ?panel)(?: section| list| panel)?(?: (up|down))?(?: some)?(?: more| further| again)?(?: a (?:bit|little|lot)(?: more)?)?")
def _scroll_in(m):
    up = "up" in (m[1] or m[3] or "").lower()
    return Step("scroll", target=m[2].lower().replace("replies", "comment"), n=-5 if up else 5)


@rule(r"(?:(?:switch|go|change|jump|come|get) )?(?:back )?(?:in)?to (?:the |my )?([\w][\w .+-]{0,40}?)(?: window| app)?|"
      r"(?:open|launch|start|run|bring up|pull up|show me|visit|go to|navigate to|load)(?: up)? (?:the |my )?"
      r"((?:https?://)?[\w][^\s,]*(?: [\w.+&-]+){0,4})")
def _open(m):
    if m[1] and re.match(r"(?:middle|end|start|beginning|left|right|top|bottom|side|next|previous|last|first|second|third|other|another|line \d+|tab \d+|page \d+|sleep)\b", m[1], re.I):
        return None  # a place, not a window
    # "Switch to" means a window that is there already, if there is one.
    return Step("switch" if m[1] and "." not in m[1] else "open", (m[1] or m[2]).strip(" ."), literal=True)


@rule(r"(?:type|write|enter|dictate|input)(?: in| out)?:? (.+)")
def _type(m):
    text = m[1].strip()
    quoted = re.fullmatch(r'"(.*)"|\'(.*)\'', text, re.S)
    if quoted:
        return Step("type", quoted[1] or quoted[2] or "", literal=True)
    # "write a poem about rain" wants words that nobody has said yet.
    if re.match(r"(?:me |us )?(?:(?:a|an|the|some|my|\d+|two|three|four|five)\s+)?(?:[\w-]+\s+){0,2}?(?:poems?|haikus?|story|stories|"
                r"letter|e-?mails?|mails?|application|apology|resignation|invitation|complaint|essay|summary|paragraphs?|sentences?|words|lines?|list|message|note|joke|reply|response|caption|"
                r"tweet|post|review|speech|description|introduction|bio|recipe|script|function|program|code)\b"
                r"(?=\s+(?:about|on|for|to|of|that|which|saying|in|with|from)\b|$)|about\b", text, re.I):
        return None
    into = re.fullmatch(r"(.+?) (?:in|into|in to) (?:the |my )?(.+?)(?: (?:box|field|bar|input))?", text, re.S)
    if into and re.search(r"(?:box|field|bar|input)$", text, re.I):
        return Step("type", into[1].strip("\"'"), target=into[2], literal=True)
    return Step("type", text, literal=True)


def _query(text: str) -> str:
    from urllib.parse import quote_plus

    return quote_plus(text.strip(" .?!\"'"))


@rule(r"(?:play|watch|find|search(?: for)?|look up) (.+?) on (?:youtube|you tube)|(?:search )?youtube(?: search)? (?:for )?(.+)")
def _youtube(m):
    return Step("open", "https://www.youtube.com/results?search_query=" + _query(m[1] or m[2]), literal=True)


# A site's own search. "Go to Wikipedia and search for black holes" is not a search on Google.
SEARCHES = {
    "wikipedia": "https://en.wikipedia.org/w/index.php?search=", "amazon": "https://www.amazon.com/s?k=", "github": "https://github.com/search?q=",
    "reddit": "https://www.reddit.com/search/?q=", "twitter": "https://x.com/search?q=", "stack overflow": "https://stackoverflow.com/search?q=",
    "hugging face": "https://huggingface.co/models?search=", "google maps": "https://www.google.com/maps/search/?api=1&query=",
    "youtube": "https://www.youtube.com/results?search_query=", "google": "https://www.google.com/search?q=",
}
_SITE = "|".join(SEARCHES)
_GO_THERE = re.compile(rf"(?:go to|open(?: up)?|visit|launch|switch to) (?:the )?({_SITE})(?:\.com|\.org)?(?: website| site| page)?[\s,.]*", re.I)
_LOOK_THERE = re.compile(r"(?:search(?: up)?(?: for)?|look (?:up|for)|find) (?:the )?(?!(?:bar|box|field)\b)(.+)", re.I)


@rule(rf"(?:search(?: for)?|look (?:up|for)|find) (.+?) (?:on|in) ({_SITE})(?:\.com|\.org)?|search (?:on |in )?({_SITE})(?:\.com|\.org)? for (.+)")
def _search_there(m):
    return Step("open", SEARCHES[(m[2] or m[3]).lower()] + _query(m[1] or m[4]), literal=True)


def _joined(out: list[str]) -> list[str]:
    """"Open Amazon" and then "search for a lamp" is one thing: a search there."""
    done: list[str] = []
    for clause in out:
        there = _GO_THERE.fullmatch(done[-1]) if done else None
        what = _LOOK_THERE.fullmatch(clause) if there else None
        if what and not re.search(rf" (?:on|in) (?:{_SITE}|the web|the internet)[\s.!?]*$", clause, re.I):
            done[-1] = f"search {there[1]} for {what[1]}"
        else:
            done.append(clause)
    return done


@rule(r"(google|search (?:the web|google|online|the internet) for|search for|look up|web search(?: for)?|search) (.+?)"
      r"(?: (?:on|in|with) (?:google|the web|the internet))?")
def _search(m):
    if m[1].lower() == "google" and re.fullmatch(r"maps|drive|docs|sheets|slides|calendar|meet|translate|photos|chrome|keep|news", m[2], re.I):
        return Step("open", f"google {m[2].lower()}", literal=True)
    vague = m[1].lower() in ("search for", "look up", "search")
    if m[1].lower() == "search" and re.search(r"\bfor\b|^(?:in|on|this|here|my|the)\b", m[2], re.I):
        return None  # where to search was said as well
    if vague and re.search(r"\b(?:in|on|inside|within) (?:the |this |my )?\S+(?: \S+)?$", m[2], re.I):
        return None  # "search for report in Outlook" is that app's own search
    if vague:
        return Step("search", m[2].strip(" .?!\"'"), literal=True)  # here if there is a search box, otherwise on Google
    return Step("open", "https://www.google.com/search?q=" + _query(m[2]), literal=True)


@rule(r"(double[- ]?click|right[- ]?click|click|tap|select|choose|check|uncheck|tick|toggle|focus|press|hit|push)"
      r"(?: (?:on|the|at))*(?: (?:number|item|#))? ?(\d{1,3})")
def _click_number(m):
    how = {"d": "double", "r": "right"}.get(m[1][0].lower(), "click")
    return Step(how, id=int(m[2]), literal=True)


@rule(r"(double[- ]?click|right[- ]?click|click|tap|select|choose|check|uncheck|tick|toggle|focus|press|hit|push)"
      r"(?: (?:on|the|at))* (.{1,80}?)")
def _click(m):
    how = {"d": "double", "r": "right"}.get(m[1][0].lower(), "click")
    if re.fullmatch(r"(?:it|that|this|there|here|them|one|again)", m[2], re.I):
        return None
    if key := re.fullmatch(r"(?:the )?(enter|escape|backspace|space ?bar|page ?up|page ?down)(?: (?:key|button))?", m[2], re.I):
        return Step("press", {"spacebar": "space"}.get(key[1].lower().replace(" ", ""), key[1].lower().replace(" ", "")), literal=True)
    return Step(how, target=m[2].strip("\"'"), literal=True)


@rule(r"(?:show|give me|label)(?: me)?(?: the| all)?(?: the)? ?(?:numbers|labels|hints)|numbers")
def _numbers(m):
    return Step("numbers")


@rule(r"(?:hide|clear|remove)(?: the)? (?:numbers|labels|hints|marks)")
def _clear(m):
    return Step("clear")


@rule(r"(?:where(?:'s| is| are| do i find)|point (?:to|at|out)|highlight|show me where)(?: the| my)? (.{2,60}?)(?: is| are)?"
      r"(?: button| icon)?")
def _where(m):
    return Step("point", target=m[1])


@rule(r"wait (?:for )?(?:(\d+|" + "|".join(_NUMBERS) + r") )?(?:seconds?|secs?|moment|bit)")
def _wait(m):
    return Step("wait", n=min(number(m[1], 1), 300))


@rule(r"lock(?: (?:the|my|this))?(?: (?:pc|computer|screen|laptop))")
def _lock(m):
    return Step("lock", literal=True)


@rule(r"what(?:'s| is) the time(?: now)?|what time is it(?: now)?|time")
def _time(m):
    return Step("tell", "time")


@rule(r"what(?:'s| is) (?:the date|today's date)(?: today)?|what day is it(?: today)?")
def _date(m):
    return Step("tell", "date")


@rule(r"(?:what(?:'s| is) (?:my|the) battery(?: (?:level|percentage))?|how much battery.*|battery)")
def _battery(m):
    return Step("tell", "battery")


_WORDS = [(r"\bplus\b", "+"), (r"\bminus\b", "-"), (r"\b(?:times|multiplied by|x)\b", "*"), (r"\bdivided by\b|÷", "/"),
          (r"×", "*"), (r"\bto the power of\b", "**"), (r"(\d+(?:\.\d+)?) ?(?:percent|%) of\b", r"\1/100*")]


def sums(text: str) -> float | None:
    """Arithmetic, worked out by walking the syntax tree. Never eval."""
    import ast
    import operator as op

    for a, b in _WORDS:
        text = re.sub(a, b, text, flags=re.I)
    if not re.fullmatch(r"[\d\s.+*/()-]{3,60}", text) or not re.search(r"\d\s*[-+*/]", text):
        return None
    ops = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv}

    def value(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -value(node.operand)
        if isinstance(node, ast.BinOp):
            a, b = value(node.left), value(node.right)
            if isinstance(node.op, ast.Pow):
                if abs(a) > 1000 or not 0 <= b <= 20:
                    raise ValueError
                return a ** b
            return ops[type(node.op)](a, b)
        raise ValueError

    try:
        return value(ast.parse(text.strip(), mode="eval").body)
    except (ValueError, SyntaxError, KeyError, ZeroDivisionError, OverflowError):
        return None


@rule(r"(?:what(?:'s| is)|calculate|compute|how much is) (.+)")
def _math(m):
    answer = sums(m[1])
    return Step("say", f"{answer:,.10g}") if answer is not None else None


@rule(r"(?:work out|calculate|compute|add up|do|what(?:'s| is)|type) (.+?) (?:in|on|with|using) (?:the |my )?calculator")
def _calculator(m):
    text = m[1]
    for a, b in _WORDS:
        text = re.sub(a, b, text, flags=re.I)
    if sums(m[1]) is None:
        return None
    return Step("calculator", re.sub(r"\s", "", text) + "=", literal=True)


# -- putting a request together ------------------------------------------------

_SPLIT = re.compile(r"\s*(?:,\s*(?:and\s+)?then\s+|\s+and\s+then\s+|\s+then\s+|;\s*|,\s*and\s+|,\s+|\s+and\s+|\.\s+)", re.I)
VERB = re.compile(
    r"(?:open|launch|start|run|close|quit|switch|go|type|write|enter|press|hit|click|tap|double|right[- ]?click|select|choose|"
    r"scroll|search|look (?:up|for)|google|play|pause|save|copy|paste|undo|mute|wait|maximi[sz]e|minimi[sz]e|set|turn|add|find|"
    r"create|make|send|show|tell|calculate|delete|move|rename|download|take|put|watch|reply|forward|email|sort|archive|refresh|reload|skip|zoom|"
    r"stop|resume|rewind|exit|unmute|subscribe|like (?:the|this|it)|full ?screen|come back|get)\b", re.I)


def one(clause: str) -> Step | None:
    clause = clean(clause)
    if re.match(r"(?:type|write|dictate)\b", clause, re.I):  # what they dictate keeps its ending: "thank you", "are you coming?"
        clause = re.sub(r"(?:,?\s+(?:please|for me))+[\s.!?]*$", "", clause)
        clause = re.sub(r"[\s.]+$", "", clause) if len(clause.split()) < 7 else clause
    else:
        clause = TAIL.sub("", clause)
    if not clause:
        return None
    for pattern, build in _RULES:
        m = pattern.match(clause)
        if m and (step := build(m)):
            return step
    return None


def clauses(text: str) -> list[tuple[str, int]]:
    """Split where a new instruction starts, never inside quotes or "salt and pepper"."""
    quoted = [(m.start(), m.end()) for m in re.finditer(r'"[^"]*"', text)]
    out, start = [], 0
    for m in _SPLIT.finditer(text):
        if any(a < m.start() < b for a, b in quoted):
            continue
        after = text[m.end():]
        if m.start() > start and VERB.match(_POLITE.sub("", after)):
            out.append((text[start:m.start()], start))
            start = m.end()
    out.append((text[start:], start))
    return out


# What follows is a message, and a message may say "and open the door".
_MESSAGE = re.compile(r"\b(?:saying|says|telling|asking)\b|\btell \w+ ", re.I)


def parts(text: str) -> list[str]:
    """A chain of commands as single commands, in order."""
    text = clean(text)
    if one(text) is None or not re.match(r"(?:type|write|dictate)\b", text, re.I):
        # "Go back to the mail, not WhatsApp": the last part says what not to do.
        text = re.sub(r"(?<=\w)\s*,\s*(?:and )?not (?:to |the |on |in )*[\w ]{2,30}[.!]?$", "", text) if not re.match(r"(?:no|not)\b", text, re.I) and not _CONTENT.match(text) else text
        # Without the comma it may be a name ("To be or not to be"), so only if what is left is a command.
        from .commands import understand

        cut = re.sub(r"\s+(?:and )?not (?:the |on |in |to )*[\w]{3,20}(?: \w{2,15})?[\s.!?]*$", "", text)
        if cut != text and not _CONTENT.match(text) and (one(cut) or understand(cut)):
            text = cut
    whole = one(text)
    if whole and whole.do in ("say", "tell"):
        return [text]
    out: list[str] = []
    asks = re.match(r"(?:what|why|how|when|where|who|which|is|are|does|can i|should i|explain|(?:google|search(?: for)?|look up|find out) (?:how|what|why|when|where|who))\b", text, re.I)
    looks = re.match(r"(?:google|search|look up)\b", text, re.I)
    for clause, start in clauses(text):
        # "How do I save and quit" is one question, "google how to copy and paste" one search.
        if out and (asks or looks) and not re.search(r"\bthen\s*$", text[:start], re.I) and not re.match(
                r"(?:open|play|watch|click(?: on)?|select|choose) (?:the )?(?:first|second|third|last|top|one|it|any|best)\b" if asks else r"(?:open|play|watch|click|select|choose|go|scroll|press|show)\b", clause, re.I):
            out[-1] = text[text.index(out[-1]):start + len(clause)]
        elif out and _MESSAGE.search(out[-1]) and not re.search(r"\bthen\s*$", text[:start], re.I):
            out[-1] = text[text.index(out[-1]):start + len(clause)]
        else:
            out.append(clause)
    out = _joined(out)
    # "Yeah yeah, play that": the first part asks for nothing.
    return ([c for c in out if not YES_NO.fullmatch(c.strip())] if len(out) > 1 else out) or [text]


def compile(text: str) -> Plan:  # noqa: A001 - it is what this does
    text = clean(text)
    whole = one(text)
    parts = clauses(text)
    # Dictation keeps its commas: "type hello, and open your heart" is one thing to type
    # only when it is quoted. Unquoted, an instruction after "and" is an instruction.
    if whole and (len(parts) == 1 or whole.do in ("say", "tell")):
        return Plan([whole])
    plan = Plan()
    for clause, start in parts:
        step = one(clause)
        if step is None:
            plan.rest = text[start:].strip()
            break
        plan.steps.append(step)
        # A site or app that was opened may need more than a name to finish the job.
    return plan
