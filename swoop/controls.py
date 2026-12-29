"""Carries out the direct commands, and looks whether they worked."""

from __future__ import annotations

import re
import time

from .commands import BROWSERS, on_youtube
from .win import api, media
from .win.eye import Element, Snapshot


def clock(seconds: float) -> str:
    s = max(0, round(seconds))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


class Controls:
    def __init__(self, eye, hands, sound=media, player=media.Player) -> None:
        self.eye, self.hands, self.sound, self.player = eye, hands, sound, player

    def do(self, name: str, n: int) -> str:
        """Do it and say what is true now. LookupError if it can't be done."""
        kind = name.split()[0]
        if kind in ("volume", "mute", "unmute"):
            return self._volume(name, n)
        if kind == "brightness":
            now = self.sound.brightness(to=n) if name == "brightness set" else self.sound.brightness(by=n if name.endswith("up") else -n)
            if now is None:
                raise LookupError("This screen doesn’t let me change its brightness.")
            return f"Brightness {now}%."
        if name in ("full screen", "exit full screen"):
            return self._full(name == "full screen")
        if name == "speed":
            front = api.foreground()
            if not front or not on_youtube(front.app, front.title):
                raise LookupError("I can only change the speed on YouTube.")
            # There is no key for "1.5", only for a step slower or faster. So all the way down first, and up from there.
            self.page_key("shift+,")
            for keys in ["shift+,"] * 7 + ["shift+."] * (n // 25 - 1):
                time.sleep(0.03)
                self.hands.press(keys)
            return f"Speed {n / 100:g}×."
        if name == "skip ad":
            button = self._button(r"skip(?: ads?)?$")
            if not button:
                raise LookupError("I don’t see an ad that can be skipped.")
            self._push(button)
            return "Skipped the ad."
        return self._media(name, n)

    def _volume(self, name: str, n: int) -> str:
        if name in ("mute", "unmute"):
            self.sound.mute(name == "mute")
            return "Sound off." if name == "mute" else f"Sound on, volume {self.sound.volume()}%."
        before = self.sound.volume()
        now = self.sound.volume(n if name == "volume set" else before + (n if name.endswith("up") else -n))
        if now == before:
            return f"The volume is already {now}%."
        return f"Volume {'up' if now > before else 'down'} from {before}% to {now}%."  # "down to 30" may well be louder

    # -- media -------------------------------------------------------------------

    def _media(self, name: str, n: int) -> str:
        front = api.foreground()
        app, title = (front.app, front.title) if front else ("", "")
        player = self.player(app, playing=name != "play", title=title)
        now = player.now()
        if name == "play" and now and not player.owns(now.app) and (on_youtube(app, title) or app == "spotify"):
            now = None  # a video in some other window is not the one they are looking at
        if name in ("play", "pause"):
            want = name == "play"
            if now and now.playing == want:
                return "It’s already playing." if want else "It’s already paused."
            if now and player.tell(name) and player.become(want):
                return f"Playing “{now.title}”." if want and now.title else "Playing." if want else "Paused."
            if button := self._button(rf"{name}(?: \(k\))?$"):
                self._push(button)
                return "Playing." if want else "Paused."
            raise LookupError("There is nothing here to play." if want else "Nothing is playing.")
        if name in ("next", "previous"):
            return self._skip(player, now, name, app, title)
        if not now or not now.can_seek:
            raise LookupError("I can’t jump around in this one." if now else "Nothing is playing.")
        goal = lambda now: max(0.0, {"seek": n, "restart": 0, "forward": now.at + n, "rewind": now.at - n}[name])  # noqa: E731
        to = goal(now)
        if 1 < now.length <= to:
            # Often that is an advert before the real thing.
            short = now.length
            if button := self._button(r"skip(?: ads?)?$"):
                self._push(button)
                end = time.monotonic() + 3
                while time.monotonic() < end and (not now or now.length == short):
                    time.sleep(0.1)
                    now = player.now()
                to = goal(now) if now else to
            if not now or now.length <= to:
                raise LookupError(f"This one is only {clock(short)} long. If it is an ad, wait for it or say “skip the ad”.")
        if not player.tell("seek", to):
            raise LookupError("The player didn’t let me jump.")
        if name == "restart" and not now.playing:
            player.tell("play")
        return f"At {clock(to)}."

    def _skip(self, player, now, name: str, app: str, title: str) -> str:
        before = now.title if now else ""
        if now and (now.can_next if name == "next" else now.can_previous):
            player.tell(name)
        else:
            if not on_youtube(app, title):  # it plays in a window behind this one
                win = next((w for w in api.windows() if on_youtube(w.app, w.title) and (not now or self.player(w.app, title=w.title).owns(now.app))), None)
                if not win or not self.hands.activate(win.hwnd):
                    raise LookupError(f"There is no {name} one here.")
            if button := self._button(rf"{name}(?: video| track| song)?(?: \(shift ?\+ ?[np]\))?$"):
                self._push(button)
            else:
                self.page_key("shift+n" if name == "next" else "shift+p")
        end = time.monotonic() + 4
        while time.monotonic() < end:
            time.sleep(0.1)
            new = player.now()
            if new and new.title and new.title != before:
                return f"Now “{new.title}”."
        raise LookupError(f"I pressed {name}, but the same one is still on.")

    def plays(self, name: str, longest: float = 5.0) -> bool:
        """Whether the front window now plays what was just clicked. Starts it if it only loaded."""
        start, pressed = time.monotonic(), False
        while (since := time.monotonic() - start) < longest:
            front = api.foreground()
            if not front or not on_youtube(front.app, front.title):
                return False
            player = self.player(front.app, playing=False, title=front.title)  # the one in front, not music from elsewhere
            now = player.now()
            if now and not player.owns(now.app):
                now = None
            title = re.sub(r"^\(\d+\) ", "", re.split(r" - YouTube\b", front.title)[0]).casefold()
            wanted = name.casefold()
            # The page says what it is. The YouTube app is always titled "YouTube": there the player says it, once the advert is over.
            there = len(title) > 3 and (title in wanted or wanted in title) or title == "youtube" and (since > 2 or now and now.title.casefold()[:40] in wanted)
            if there:
                if now and now.playing:
                    return True
                # A browser may hold a video back until a real key is pressed. Once, and only while it stands still.
                if not pressed and since > 1.8 and self._button(r"play(?: \(k\))?$"):
                    pressed = True
                    self.page_key("k")
            time.sleep(0.15)
        return False

    def really_plays(self) -> bool:
        """The word of Windows on the player in front, against a button that only says so. Starts it if it is paused."""
        front = api.foreground()
        if not front or front.app not in BROWSERS | {"spotify"}:
            return True
        player = self.player(front.app, playing=False, title=front.title)
        now = player.now()
        if not now or not player.owns(now.app):
            return True  # this player tells Windows nothing, so there is nothing to hold against it
        return now.playing or bool(player.tell("play") and player.become(True))

    def to_comments(self, stop=lambda: None) -> bool:
        """YouTube loads the comments only once the page is scrolled down to them."""
        for _ in range(8):
            if self.scroll_spot("comments"):
                return True
            stop()
            page = self.eye.look().page or api.foreground().rect
            self.hands.scroll(-5, (page[0] + page[2]) // 2, (page[1] + page[3]) // 2)
            time.sleep(0.35)
        return bool(self.scroll_spot("comments"))

    def scroll_spot(self, what: str) -> tuple[int, int] | None:
        """Where to turn the wheel for "scroll the comments": over a part of the page that is about them."""
        word = what.rstrip("s")
        hits = [e for e in self.eye.look().elements if word in e.name.casefold() or word == "comment" and re.match(r"(?:reply|show more replies)", e.name, re.I)]
        page = self.eye.look().page
        hits = [e for e in hits if not page or page[0] <= e.center[0] < page[2] and page[1] <= e.center[1] < page[3]]
        # A label or a field inside it is a better place than the button that opens it.
        hits.sort(key=lambda e: (e.role == "button" and "shortcut" in e.name, -e.center[1]))
        return hits[0].center if hits else None

    # -- the window ----------------------------------------------------------------

    def _full(self, want: bool) -> str:
        win = api.foreground()
        if not win:
            raise LookupError("No window is in front.")
        if api.is_full(win.hwnd) == want:
            return "It’s already full screen." if want else "It isn’t full screen."
        video = on_youtube(win.app, win.title)
        if button := self._button(r"(?:enter )?full ?screen(?: \(f\))?$" if want else r"exit full ?screen(?: \(f\))?$"):
            self._push(button)
        elif video and want:
            self.page_key("f")
        elif win.app in BROWSERS:
            self.hands.press("f11" if want else "escape")
        elif want:
            self.hands.show(win.hwnd, "maximize")
            return "Made it as large as it goes."
        else:
            self.hands.press("escape")
        if self._becomes(win.hwnd, want):
            return "Full screen." if want else "Back to normal size."
        self.hands.press("f11")  # the browser itself was full screen, or the page refused
        if self._becomes(win.hwnd, want):
            return "Full screen." if want else "Back to normal size."
        raise LookupError("The window didn’t change size.")

    @staticmethod
    def _becomes(hwnd: int, want: bool) -> bool:
        end = time.monotonic() + 1.3
        while time.monotonic() < end:
            if api.is_full(hwnd) == want:
                return True
            time.sleep(0.05)
        return False

    # -- helpers -------------------------------------------------------------------

    def _button(self, pattern: str) -> Element | None:
        snap: Snapshot = self.eye.look()
        return next((e for e in snap.elements if e.role in ("button", "link") and re.match(pattern, e.name, re.I)), None)

    def _push(self, button: Element) -> None:
        if not self.eye.invoke(button):
            self.hands.click(*button.center)

    def page_key(self, keys: str) -> None:
        """A single letter, for the page. In a text field it would only be typed."""
        if not self.eye.focus_page():
            raise LookupError("I couldn’t reach the page to press that.")
        self.hands.press(keys)
