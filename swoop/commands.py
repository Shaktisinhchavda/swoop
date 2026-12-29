"""Everything that has a direct way: volume, brightness, media, and the keyboard shortcuts of the app in front.

One table serves three readers: the grammar below, the model (which only has to say which
command was meant, not how it is done) and the "What can I say?" list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz

_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
                                    "seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def digits(text: str) -> str:
    """"thirty five percent" as "35 percent"."""
    out: list[str] = []
    for word in re.split(r"(\s+|-(?=[a-z]))", text):
        low = word.lower().strip(",.")
        if low in _ONES or low in _TENS:
            n = _ONES.get(low, _TENS.get(low, 0))
            if n < 10 and len(out) >= 2 and re.fullmatch(r"[2-9]0", out[-2]) and not out[-1].strip(" -"):
                out[-2:] = [str(int(out[-2]) + n)]
                continue
            out.append(str(n))
        elif low == "hundred":
            if len(out) >= 2 and out[-2] in ("1", "a"):
                out[-2:] = []
            out.append("100")
        else:
            out.append(word)
    return "".join(out)


_TIME = r"(?:\d{1,2}:\d{2}(?::\d{2})?|(?:\d+|an?|half an?)\s*(?:h(?:ou)?rs?|min(?:ute)?s?|sec(?:ond)?s?)(?:\s*(?:and\s*)?\d+\s*(?:min(?:ute)?s?|sec(?:ond)?s?))*)"


def seconds(text: str) -> int:
    """"1:30", "2 minutes 10 seconds", "half a minute"."""
    if m := re.fullmatch(r"\s*(?:(\d+):)?(\d{1,2}):(\d{2})\s*", text):
        return int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])
    total = 0.0
    for n, unit in re.findall(r"(\d+|half an?|an?)\s*(h|m|s)", text.lower()):
        total += (0.5 if n.startswith("half") else 1 if n.startswith("a") else int(n)) * {"h": 3600, "m": 60, "s": 1}[unit]
    return round(total)


@dataclass(frozen=True)
class Command:
    name: str
    about: str  # for the model and the list
    keys: str = ""  # a plain shortcut; empty: Windows or the player is told directly
    say: tuple[str, ...] = ()  # other ways to say it
    needs: str = ""  # a toggle that only closes: this has to be on screen, or it would open instead


DIRECT = [
    Command("volume set", "set the volume to a percentage"), Command("volume up", "louder"), Command("volume down", "quieter"),
    Command("mute", "turn the sound off"), Command("unmute", "turn the sound back on"),
    Command("brightness set", "set the screen brightness to a percentage"), Command("brightness up", "brighter screen"),
    Command("brightness down", "darker screen"),
    Command("play", "start or resume the video or music that is loaded"), Command("pause", "pause or stop the video or music"),
    Command("next", "skip to the next video or song"), Command("previous", "the video or song before"),
    Command("seek", "jump to a time in the video, such as 1:30"), Command("forward", "skip ahead some seconds"),
    Command("rewind", "go back some seconds"), Command("restart", "play the video from the beginning"),
    Command("skip ad", "skip the advert"), Command("speed", "play at a speed, 100 is normal"),
    Command("full screen", "make the video or window full screen"), Command("exit full screen", "leave full screen"),
]
_ANY = [
    Command("copy", "copy", "ctrl+c"), Command("paste", "paste", "ctrl+v"), Command("cut", "cut", "ctrl+x"), Command("undo", "undo", "ctrl+z"),
    Command("redo", "redo", "ctrl+y"), Command("select all", "select everything", "ctrl+a", ("select everything", "select all files", "select all text", "select all items")), Command("save", "save", "ctrl+s"),
    Command("show desktop", "show the desktop", "win+d", ("desktop", "go to desktop", "show me desktop", "minimize everything", "minimize all")),
    Command("take screenshot", "take a screenshot of a part of the screen", "win+shift+s", ("screenshot", "screen shot", "snip", "capture screen")),
    Command("file explorer", "open File Explorer", "win+e", ("open explorer", "open files", "my files")),
    Command("settings", "open Windows Settings", "win+i", ("open settings", "windows settings")),
    Command("notifications", "show notifications", "win+n", ("show notifications", "open notifications")),
    Command("quick settings", "wifi, bluetooth and sound at a glance", "win+a", ("open quick settings", "action center")),
    Command("clipboard history", "earlier copies", "win+v", ("open clipboard", "clipboard")),
    Command("emoji panel", "pick an emoji", "win+.", ("emoji", "emojis", "open emoji")),
    Command("task view", "all windows and desktops", "win+tab", ("show all windows", "all windows")),
    Command("switch window", "back to the window before", "alt+tab", ("previous window", "last window", "switch windows")),
    Command("snap left", "window to the left half", "win+left", ("move window left", "window left", "put window on left")),
    Command("snap right", "window to the right half", "win+right", ("move window right", "window right", "put window on right")),
    Command("new desktop", "a new virtual desktop", "ctrl+win+d", ("create desktop",)), Command("next desktop", "the virtual desktop to the right", "ctrl+win+right"),
    Command("previous desktop", "the virtual desktop to the left", "ctrl+win+left"), Command("task manager", "open Task Manager", "ctrl+shift+esc", ("open task manager",)),
    Command("start menu", "open Start", "win", ("open start", "open start menu")), Command("project screen", "second screen options", "win+p", ("second screen", "duplicate screen")),
]
_BROWSER = [
    Command("new tab", "open a new tab", "ctrl+t", ("open tab", "open new tab")), Command("close tab", "close this tab", "ctrl+w"),
    Command("reopen tab", "bring back the closed tab", "ctrl+shift+t", ("reopen closed tab", "restore tab", "open closed tab", "reopen last tab")),
    Command("next tab", "the tab to the right", "ctrl+tab", ("switch tab", "change tab", "other tab", "go to other tab", "switch to other tab", "switch to another tab")), Command("previous tab", "the tab to the left", "ctrl+shift+tab", ("last tab before",)),
    Command("go back", "the page before", "alt+left", ("back", "previous page", "page back", "go to previous page", "go back to previous page")), Command("go forward", "the page after", "alt+right", ("page forward",)),
    Command("refresh", "load the page again", "f5", ("reload", "refresh page", "reload page")), Command("find on page", "search inside this page", "ctrl+f", ("find in page", "search page")),
    Command("address bar", "go to the address bar", "ctrl+l", ("go to address bar", "url bar")),
    Command("downloads", "show the browser's downloads", "ctrl+j", ("show downloads", "browser downloads")), Command("history", "show the browser's history", "ctrl+h", ("show history", "browser history", "open history")),
    Command("bookmark page", "bookmark this page", "ctrl+d", ("bookmark", "save page", "add bookmark")),
    Command("private window", "a private window", "ctrl+shift+n", ("incognito", "incognito window", "open incognito", "new private window")),
    Command("new window", "a new browser window", "ctrl+n", ("open new window",)),
    Command("zoom in", "bigger", "ctrl+=", ("bigger text", "make text bigger")), Command("zoom out", "smaller", "ctrl+-", ("smaller text", "make text smaller")), Command("reset zoom", "normal size", "ctrl+0", ("normal zoom",)),
]
# {} is pressed inside the page, so never while a text field has the cursor.
_YOUTUBE = [
    Command("captions", "subtitles on or off", "{c}", ("subtitles", "turn on captions", "turn off captions", "turn on subtitles", "turn off subtitles", "show subtitles", "hide subtitles", "show captions", "closed captions")),
    Command("faster", "play faster", "{shift+.}", ("speed up", "play faster", "increase speed", "speed up video", "faster video")),
    Command("slower", "play slower", "{shift+,}", ("slow down", "play slower", "decrease speed", "slow down video", "slower video")),
    Command("theater mode", "wide player", "{t}", ("theatre mode", "cinema mode", "wide mode")), Command("mini player", "small player in the corner", "{i}", ("miniplayer", "small player")),
]
_CODE = [
    Command("command palette", "all commands", "ctrl+shift+p", ("open command palette",)), Command("terminal", "show or hide the terminal", "ctrl+`", ("open terminal", "show terminal", "toggle terminal")),
    Command("sidebar", "show or hide the sidebar", "ctrl+b", ("toggle sidebar", "hide sidebar", "show sidebar")), Command("go to file", "open a file by name", "ctrl+p", ("find file", "quick open", "open file")),
    Command("search project", "search in all files", "ctrl+shift+f", ("find in files", "search everywhere", "search in files")), Command("comment line", "comment or uncomment", "ctrl+/", ("comment", "uncomment", "comment this")),
    Command("format document", "tidy up the code", "shift+alt+f", ("format", "format code", "format file")), Command("run code", "run with the debugger", "f5", ("start debugging", "run file")),
    Command("problems", "show the problems", "ctrl+shift+m", ("open problems", "show problems", "problems window", "problems panel")),
    Command("close panel", "hide the panel with problems and terminal", "ctrl+j", tuple(f"{v} {n}{k}" for v in ("close", "hide") for n in ("problems", "terminal", "output", "panel", "bottom panel")
                                                                                 for k in ("", " window", " panel", " tab", " section")), r"^(?:problems|terminal|output|debug console)\b"),
    Command("source control", "git changes", "ctrl+shift+g", ("git", "open git")), Command("split editor", "two editors side by side", "ctrl+\\", ("split screen",)),
]
_EXPLORER = [
    Command("new folder", "make a folder", "ctrl+shift+n", ("create folder", "make folder", "make new folder", "create new folder")), Command("rename", "rename the selected file", "f2", ("rename file", "rename it")),
    Command("go up", "the folder above", "alt+up", ("parent folder", "folder up", "up one folder", "go up one folder", "go one folder up", "go up one level")), Command("properties", "details of the file", "alt+enter", ("file properties", "show properties")),
]
_TEXT = [
    Command("bold", "bold text", "ctrl+b", ("make bold", "bold text")), Command("italic", "italic text", "ctrl+i", ("make italic", "italics")), Command("underline", "underlined text", "ctrl+u"),
    Command("save as", "save under another name", "ctrl+shift+s"), Command("find", "find text", "ctrl+f", ("find text",)), Command("replace", "find and replace", "ctrl+h", ("find and replace",)),
    Command("print", "print", "ctrl+p"), Command("new document", "a new document", "ctrl+n", ("new file", "new note")),
    Command("delete word", "delete the last word", "ctrl+backspace", ("delete last word", "remove last word")),
]
_SPOTIFY = [
    Command("shuffle", "shuffle on or off", "ctrl+s", ("shuffle songs", "turn on shuffle", "turn off shuffle")), Command("repeat", "repeat on or off", "ctrl+r", ("loop", "repeat song", "loop song")),
    Command("search spotify", "go to the search box", "ctrl+k", ("spotify search",)),
]
BROWSERS = {"msedge", "chrome", "brave", "firefox", "opera", "vivaldi", "arc", "zen", "chromium"}


def on_youtube(app: str, title: str) -> bool:
    return app in BROWSERS and bool(re.search(r"(?:^|- )YouTube(?: Music)?(?: and \d+ more pages?)?(?: [-–—]|$)", title))


def shortcuts(app: str, title: str) -> list[Command]:
    """What the app in front understands, the most specific first."""
    near = (_YOUTUBE if on_youtube(app, title) else []) + (_BROWSER if app in BROWSERS else [])
    if app in ("code", "cursor", "windsurf", "vscodium"):
        near = [Command("close tab", "close this file", "ctrl+f4"), Command("next tab", "the next open file", "ctrl+pagedown", ("another tab", "open another tab", "other tab", "open other tab", "switch tab", "change tab")),
                Command("previous tab", "the open file before", "ctrl+pageup")] + _CODE + [c for c in _TEXT if c.name in ("find", "replace", "new document")] + [c for c in _BROWSER if c.name in ("reopen tab", "zoom in", "zoom out")]
    elif app == "explorer":
        near = _EXPLORER + [c for c in _BROWSER if c.name in ("new tab", "close tab", "go back", "go forward", "refresh")]
    elif app in ("notepad", "winword", "wordpad", "powerpnt", "excel", "onenote"):
        near = _TEXT + ([c for c in _BROWSER if c.name in ("zoom in", "zoom out")] if app == "notepad" else [])
        if app == "notepad":
            near += [Command("new tab", "a new tab", "ctrl+t"), Command("close tab", "close this tab", "ctrl+w")]
        if app in ("winword", "powerpnt", "excel"):
            near = [Command("save as", "save under another name", "f12") if c.name == "save as" else c for c in near]
    elif app == "spotify":
        near = _SPOTIFY
    return near + _ANY


_THING = r"(?:video|song|music|track|movie|film|playback|clip|audio|player|podcast|episode|show|reel|short|media)s?"
_THE = r"(?:the |this |that |my |current )?"
_VOL = r"(?:the |my |your )?(?:system |computer |laptop |pc |master )?(?:volume|sound|audio|vol)(?: level)?"
_BRIGHT = r"(?:the |my )?(?:screen |display )?brightness(?: level)?"


def _amount(rules: list[tuple[str, str]], word: str, text: str) -> tuple[str, int] | None:
    pattern_up, pattern_down = rules
    thing = _VOL if word == "volume" else _BRIGHT
    pct = r"(?: ?(?:%|percent|percentage))?"
    lead = r"(?:set |turn |put |make |change |bring |take |keep |lower |raise |reduce |increase |decrease |drop |get )?"
    if m := re.fullmatch(rf"{lead}(?:down |up )?{thing}(?: down| up)?(?: to| at| is)? ?(\d{{1,3}}){pct}", text):
        return f"{word} set", int(m[1])
    if m := re.fullmatch(rf"{lead}(?:down |up )?{thing}(?: down| up)?(?: to| at| on)? (?:the )?(full|max|maximum|half|minimum|min|lowest|highest|zero)", text):
        return f"{word} set", {"half": 50, "minimum": 5, "min": 5, "lowest": 5, "zero": 0}.get(m[1], 100)
    for way, words in (("up", pattern_up), ("down", pattern_down)):
        if m := re.fullmatch(rf"(?:{words[0]})(?: by (\d{{1,3}}){pct}| a (?:little bit|bit|little|lot)| some| more)?|{words[1]}", text):
            return f"{word} {way}", int(next((g for g in m.groups() if g), 0) or 0) or (25 if "lot" in text else 10)
    return None


_SPEED = re.compile(rf"(?:(?:play|set|make|put|change|turn|go) )?(?:(?:it|{_THE}{_THING}) )?(?:back )?(?:(?:the )?(?:playback )?speed )?(?:(?:at|to|on|in|back to|is) )?"
                    r"(\d(?:(?:\.| point )\d{1,2})?|normal|regular|default|full|double|half) ?(?:x|times)?(?: (?:the )?speed)?")


def understand(text: str) -> tuple[str, int] | None:
    """(command, amount) for a request about sound, brightness or what is playing."""
    text = digits(text.lower().strip(" .!?,'\""))
    text = re.sub(r"^you (?=\w)|\b(?:please|a second ago|right now|for me)\b", "", text)
    text = re.sub(r"\s+", " ", text.replace("fullscreen", "full screen")).strip(" ,")
    text = re.sub(r"\b(next|previous|last|this|that) 1$", r"\1 one", text)
    if found := _amount([(rf"(?:turn up|raise|increase|bring up|up) {_VOL}|(?:turn |bring )?{_VOL} up|turn it up", r"(?:make it )?louder|(?:it'?s |this is )?too quiet|more volume"),
                         (rf"(?:turn down|lower|reduce|decrease|bring down|drop|down) {_VOL}|(?:turn |bring )?{_VOL} down|turn it down",
                          r"(?:make it )?(?:quieter|softer)|(?:it'?s |this is )?too loud|less volume")], "volume", text):
        return found
    if m := re.fullmatch(r"turn it (?:up|down) to (\d{1,3})(?: ?%| percent)?", text):
        return "volume set", int(m[1])
    if found := _amount([(rf"(?:turn up|raise|increase|up) {_BRIGHT}|(?:turn )?{_BRIGHT} up", r"(?:make (?:it|the screen) )?brighter|(?:the screen is |it'?s )?too dark"),
                         (rf"(?:turn down|lower|reduce|decrease|down|dim) {_BRIGHT}|(?:turn )?{_BRIGHT} down", r"dim (?:the )?(?:screen|display)|(?:make (?:it|the screen) )?(?:darker|dimmer)|(?:the screen is |it'?s )?too bright")],
                        "brightness", text):
        return found
    if re.fullmatch(rf"(?:un ?mute|turn (?:the )?(?:sound|audio) (?:back )?on|turn on (?:the )?(?:sound|audio))(?: (?:it|{_THE}{_THING}|{_VOL}))?", text):
        return "unmute", 0
    if re.fullmatch(rf"(?:mute|silence|turn (?:the )?(?:sound|audio) off|turn off (?:the )?(?:sound|audio))(?: (?:it|{_THE}{_THING}|{_VOL}))?", text):
        return "mute", 0
    if (m := _SPEED.fullmatch(text)) and re.search(r"speed|\d ?x\b", text):
        rate = {"normal": 1, "regular": 1, "default": 1, "full": 1, "double": 2, "half": 0.5}.get(m[1]) or float(m[1].replace(" point ", "."))
        return "speed", max(25, min(200, round(rate * 4) * 25))
    # Time first: "skip to 1 minute" must not be "skip".
    go = rf"(?:skip|go|jump|seek|move|forward|fast forward|rewind|start|play|take|bring)(?: (?:it|{_THE}{_THING}))?"
    if m := re.fullmatch(rf"{go}(?: back| ahead| forward)? (?:to|from|at)(?: the)? ({_TIME})(?: mark)?", text):
        return "seek", seconds(m[1])
    if re.fullmatch(rf"{go}(?: back)? (?:to|from|at) (?:the )?(?:start|beginning)(?: of {_THE}{_THING})?|(?:restart|replay|start over|play again)(?: {_THE}{_THING})?|(?:play|start) (?:it|that|this|{_THE}{_THING}) (?:again|over)", text):
        return "restart", 0
    if m := re.fullmatch(rf"(?:rewind|(?:go|skip|jump|move|take (?:it|me)) back|back|backward)(?: {_THE}{_THING})?(?: by)?(?: ({_TIME}))?", text):
        if m[1] or not re.fullmatch(r"(?:go |move )?back", text):
            return "rewind", seconds(m[1]) if m[1] else 10
    if m := re.fullmatch(rf"(?:skip|go|jump|move|forward|fast forward)(?: {_THE}{_THING})?(?: ahead| forward)?(?: by)? ({_TIME})(?: ahead| forward)?|(?:fast )?forward(?: {_THE}{_THING})?|skip (?:ahead|forward)", text):
        return "forward", seconds(m[1]) if m[1] else 10
    if re.fullmatch(r"(?:skip|close|remove)(?: the| this)? (?:ads?|adverts?|advertisements?|commercials?)", text):
        return "skip ad", 0
    if re.fullmatch(rf"(?:skip|next|change)(?: (?:to )?(?:the )?(?:next|{_THE}{_THING}|(?:this|that|the|the next) one|this|it|one))?(?: {_THING})?|(?:play|go to|start|put on) (?:the )?next(?: (?:one|{_THING}))?|next {_THING}(?: please)?", text) and not re.fullmatch(r"change(?: (?:it|this|that|one))?", text):
        return "next", 0
    if re.fullmatch(rf"(?:play |go to |go back to )?(?:the )?(?:previous|last) (?:one|{_THING})", text):
        return "previous", 0
    if re.fullmatch(rf"pause(?: (?:it|this|that|{_THE}{_THING}))?|(?:stop|hold|halt|freeze|paws|pose|pass|parts?) (?:playing(?: {_THE}{_THING})?|{_THE}{_THING})", text):
        return "pause", 0
    if re.fullmatch(rf"(?:play|resume|unpause|un pause)|(?:play|start|resume|continue|unpause|un pause|begin|run|star)(?: playing)? {_THE}{_THING}(?: now)?|(?:resume|unpause|continue) (?:it|playing)|start playing", text):
        return "play", 0
    if re.fullmatch(r"(?:exit|leave|close|end|quit|stop|cancel|turn off|get out of|come out of|no|undo)(?: from)?(?: the)? (?:full|whole) screen(?: mode)?", text):
        return "exit full screen", 0
    if re.fullmatch(rf"(?:go |go to |go into |make (?:it|this|{_THE}{_THING}) |enter |turn on |put (?:it|this|{_THE}{_THING}) (?:in|on|into) |open (?:it |this )?(?:in )?|show (?:it |this )?(?:in )?)?(?:the )?full screen(?: mode)?(?: (?:it|this|on|{_THE}{_THING}))?", text):
        return "full screen", 0
    return None


_PLAY = re.compile(r"(?:play|watch|put on)(?: me)?(?: some)?(?: (?:the|a))?(?: (?:song|video|track)(?: called| named)?)? (.+?)( (?:on|in|from) (?:youtube|you tube))?", re.I)
ON_SCREEN = re.compile(r",?\s*(?:that(?:'s| is| you see)?|which is|you see)?\s*\b(?:on|from|in) (?:the|this|my) (?:screen|page)$|,?\s*\bright here$", re.I)
_POINTS = re.compile(r"(?:(?:the|this|that|a|an)\s+)?(?:first|second|third|fourth|fifth|last|other|next|previous|one|ones|it|this|that|them|something|anything|video|song|music|game|chess)\b"
                     r"|.*\b(?:on|in|from) (?:the )?(?:spotify|netflix|prime|vlc|hotstar|gaana|jio\w*|apple music|amazon\w*)\b", re.I)




def to_play(text: str, app: str, title: str) -> str | None:
    """What to look for and play on YouTube: "play roses by the chainsmokers"."""
    text = text.strip(" .!?,")
    # "Play American auth, play Best Day by American Authors": they started again, so the second one counts.
    if (again := re.fullmatch(r"(?:play|watch|put on) (.+?),? (?:play|watch|put on) (.+)", text, re.I)) and again[1].lower()[:4] in again[2].lower():
        text = "play " + again[2]
    text = ON_SCREEN.sub("", text)
    m = _PLAY.fullmatch(text)
    if not m or _POINTS.match(m[1]) or m[1].lower() in ("youtube", "you tube") or not (m[2] or on_youtube(app, title)):
        return None
    return m[1]


TABBED = {"explorer": "ctrl+w", "notepad": "ctrl+w", "windowsterminal": "ctrl+shift+w", "code": "ctrl+f4", "cursor": "ctrl+f4", "windsurf": "ctrl+f4", "vscodium": "ctrl+f4",
          **dict.fromkeys(BROWSERS, "ctrl+w")}  # where "close this" is one tab, and never everything
_TAB_KEYS = {**dict.fromkeys(BROWSERS, "ctrl+"), **dict.fromkeys(("code", "cursor", "windsurf", "vscodium"), "alt+")}
_FILL = re.compile(r"\b(?:the|this|that|a|an|my|please|now|for me|up here|of|in)\b")


def shortcut(text: str, app: str, title: str) -> Command | None:
    """The shortcut that is meant, if the words are clearly one."""
    def plain(t: str) -> str:
        t = re.sub(r"\b(close|shut) (?:down|off)\b", "close", t.lower())
        return " ".join(_FILL.sub(" ", re.sub(r"[^\w\s]", " ", t.lower())).split())
    said = plain(text)
    if not said:
        return None
    if key := _TAB_KEYS.get(app):
        nth = re.fullmatch(r"(?:(?:go|switch|move|change|jump) to |open |show )?(?:(first|second|third|fourth|fifth|sixth|seventh|eighth|last) tab|tab (?:number )?([1-8]))", digits(said))
        if nth:
            n = nth[2] or str(["last", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth"].index(nth[1]))
            return Command(f"tab {n}" if n != "0" else "last tab", "", key + (n if n != "0" else "0" if key == "alt+" else "9"))
    best, top = None, 0.0
    for c in shortcuts(app, title):
        for way in (c.name, *c.say):
            score = 100.0 if plain(way) == said else fuzz.ratio(plain(way), said) if len(said) > 7 else 0
            if score > top:
                best, top = c, score
    return best if top >= 91 else None


def table(app: str, title: str) -> dict[str, Command]:
    return {c.name: c for c in reversed(DIRECT + shortcuts(app, title))}


# The model is asked only about these: few, unlike each other, and harmless when guessed wrong.
_ELSE = re.compile(r"(?:open|launch|search|find|look up|google|type|write|dictate|send|email|message|reply|call|buy|order|book|add|create|delete|remove|"
                   r"click|press|select|choose|close|tell|ask|go to|switch to|play|scroll|sort|mark|share|like|subscribe|follow|put on (?!sub|cap)|download|install|sign|"
                   r"dislike|reject|accept|shut ?down|restart (?:the |my )?(?:pc|computer|laptop)|remind|set an?|git|how much)\b|.*\b(?:battery|(?:dark|light|airplane) mode|timer|alarm)\b"
                   r"|.*(?<!\ba )(?<!\bone )\b(?:first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)|wi-?fi|bluetooth|tab|window|mail|chat)\b(?!.*\b(?:seconds?|minutes?)\b)", re.I)


def guessable(request: str, app: str, title: str) -> dict[str, Command]:
    """What the model may take this request to mean. Empty: it is plainly about something else, so don't spend time asking."""
    if len(request.split()) > 10 or _ELSE.match(request.strip()):
        return {}
    return {c.name: c for c in [c for c in DIRECT if c.name != "speed"] + (_YOUTUBE if on_youtube(app, title) else _SPOTIFY[:2] if app == "spotify" else [])}


# -- what can be said, for people ------------------------------------------------

HELP = re.compile(r"(?:help(?: me)?|what can (?:i|you) (?:say|do|ask)(?: here)?|(?:show |list )?(?:me )?(?:the |all )?(?:shortcuts|commands)|how do i use (?:this|you))", re.I)
_SAY = {"volume set": "volume 30", "volume up": "louder", "volume down": "quieter", "brightness set": "brightness 70", "brightness up": "brighter", "brightness down": "darker",
        "next": "next video", "previous": "previous video", "seek": "skip to 1:30", "forward": "forward 30 seconds", "rewind": "back 10 seconds", "speed": "speed 1.5", "restart": "restart the video"}
_FIRST = ["pause", "play", "next", "seek", "forward", "rewind", "full screen", "captions", "volume set", "skip ad"]


def nice(keys: str) -> str:
    """"ctrl+shift+t" as people write it."""
    from .win.api import split_keys
    return "+".join({"win": "Win", "escape": "Esc"}.get(k, k.upper() if len(k) == 1 or re.fullmatch(r"f\d+", k) else k.capitalize()) for k in split_keys(keys.strip("{}")))


def offers(text: str, app: str, title: str) -> list[tuple[str, str, str]]:
    """(what to say, what it does, keys) for the app in front, the likeliest first."""
    near = shortcuts(app, title)
    own = [c for c in near if c not in _ANY]
    every = list({c.name: c for c in own + DIRECT + near}.values())
    if on_youtube(app, title) or app == "spotify":
        every.sort(key=lambda c: _FIRST.index(c.name) if c.name in _FIRST else 99)
    text = " ".join(text.lower().split())
    if text:
        def fit(c: Command) -> float:
            ways = [c.name, _SAY.get(c.name, c.name), *c.say]
            if any(w.startswith(text) for w in ways):
                return 100
            if any(any(part.startswith(text) for part in w.split()) for w in ways):
                return 95
            return max(fuzz.ratio(text, w) for w in ways) if len(text) > 3 else 0
        scored = [(fit(c), c) for c in every]
        every = [c for s, c in sorted(scored, key=lambda x: -x[0]) if s >= 70]
    return [(_SAY.get(c.name, c.name), c.about, nice(c.keys) if c.keys else "") for c in every]
