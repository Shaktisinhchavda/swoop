"""Reads the window in front through UI Automation.

The whole tree comes back in one cached cross-process call, so a normal window takes
tens of milliseconds and no pixels. COM objects never leave the one thread that owns
them: a hung app can stall that thread, never the rest of Swoop.
"""

from __future__ import annotations

import concurrent.futures as cf
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from . import api

log = logging.getLogger(__name__)

ROLES = {
    50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "field", 50005: "link", 50007: "item",
    50011: "menuitem", 50013: "radio", 50015: "slider", 50016: "spinner", 50019: "tab", 50020: "text",
    50024: "item", 50029: "item", 50030: "document", 50031: "button", 50035: "header",
}
CLICKABLE = {"button", "checkbox", "combobox", "field", "link", "item", "menuitem", "radio", "slider", "spinner",
             "tab", "header"}
_NAME, _TYPE, _RECT, _ENABLED, _OFFSCREEN, _PASSWORD, _AID, _FOCUS = (
    30005, 30003, 30001, 30010, 30022, 30019, 30011, 30008)
_VALUE, _TOGGLE, _SELECTED, _INVOKABLE, _READONLY = 30045, 30086, 30079, 30031, 30046


@dataclass
class Element:
    id: int
    role: str
    name: str
    rect: tuple[int, int, int, int]
    aid: str = ""
    value: str = ""
    state: str = ""  # on, off, selected or nothing
    focused: bool = False
    password: bool = False
    invokable: bool = False
    com: Any = field(default=None, repr=False, compare=False)

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2

    @property
    def key(self) -> tuple:
        return self.role, self.name, self.value, self.state


@dataclass
class Snapshot:
    window: api.Window | None
    elements: list[Element] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    ms: float = 0.0
    others: list[api.Window] = field(default_factory=list)  # the other open windows, see Eye.around
    page: tuple[int, int, int, int] | None = None  # where the web page is, without the browser around it

    @property
    def app(self) -> str:
        return self.window.app if self.window else ""

    @property
    def title(self) -> str:
        return self.window.title if self.window else ""

    def signature(self) -> int:
        """Changes when anything a person would notice changes."""
        hwnd = self.window.hwnd if self.window else 0
        return hash((hwnd, self.title, tuple(e.key for e in self.elements), tuple(self.texts)))

    def place(self) -> int:
        """Which screen this is, whatever is typed or ticked on it."""
        return hash((self.window.hwnd if self.window else 0, frozenset(e.name for e in self.elements)))

    def like(self, other: Snapshot) -> float:
        """How much two looks have in common, 0 to 1. A clock or a video's time does not count."""
        if (self.window and self.window.hwnd) != (other.window and other.window.hwnd):
            return 0.0
        a, b = ({e.name for e in s.elements} for s in (self, other))
        return len(a & b) / len(a | b) if a or b else 1.0

    def get(self, id: int) -> Element | None:
        return next((e for e in self.elements if e.id == id), None)

    @property
    def focused(self) -> Element | None:
        return next((e for e in self.elements if e.focused), None)


def tidy(name: str, limit: int = 80) -> str:
    # Private-use characters are icon-font glyphs: noise to a language model.
    name = "".join(" " if c.isspace() else c for c in name or "" if c.isprintable() or c.isspace())
    name = " ".join("".join(c for c in name if not 0xE000 <= ord(c) <= 0xF8FF).split())
    return name if len(name) <= limit else name[:limit - 1] + "…"


def arrange(raw: list[Element], limit: int = 120) -> list[Element]:
    """Drop the noise, put what is left in reading order and number it."""
    kept: list[Element] = []
    seen: set[tuple] = set()
    for e in raw:
        left, top, right, bottom = e.rect
        if right - left < 4 or bottom - top < 4:
            continue
        if not e.name:
            if e.role not in ("field", "combobox"):
                continue
            e.name = "text field" if e.role == "field" else "drop-down"
        spot = (e.name.casefold(), left // 6, top // 6)
        if spot in seen:  # a list item and the button inside it, the same thing twice
            continue
        seen.add(spot)
        kept.append(e)
    # In a mail list the row and the box that ticks it have the same long name. To open is one thing, to tick another.
    rows = [e for e in kept if e.role == "item"]
    for box in kept:
        if box.role == "checkbox" and box.name.count(",") >= 2:
            x, y = box.center
            row = next((e for e in rows if e.rect[0] <= x < e.rect[2] and e.rect[1] <= y < e.rect[3] and e.rect[2] - e.rect[0] > 200), None)
            if row and row.name.count(",") < 2:
                row.name = box.name
            box.name = tidy("Tick: " + box.name)
    kept.sort(key=lambda e: (e.rect[1] // 24, e.rect[0]))
    if len(kept) > limit:  # rows of a long list go before controls
        room = limit - sum(e.role != "item" for e in kept)
        trimmed = []
        for e in kept:
            if e.role == "item":
                room -= 1
                if room < 0:
                    continue
            trimmed.append(e)
        kept = trimmed[:limit]
    for i, e in enumerate(kept, 1):
        e.id = i
    return kept


class Eye:
    def __init__(self) -> None:
        self._start()
        self._lock = threading.Lock()
        self._deaf: dict[int, float] = {}  # windows that did not answer, and until when not to ask again

    def _start(self) -> None:
        self._pool = cf.ThreadPoolExecutor(1, thread_name_prefix="eye", initializer=self._init)

    def _init(self) -> None:
        import comtypes
        import comtypes.client

        comtypes.CoInitializeEx(0)
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U

        self.U = U
        self.uia = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation2)
        self.uia.ConnectionTimeout = 1500
        self.uia.TransactionTimeout = 2500
        cache = self.uia.CreateCacheRequest()
        for prop in (_NAME, _TYPE, _RECT, _ENABLED, _OFFSCREEN, _PASSWORD, _AID, _FOCUS, _VALUE, _TOGGLE, _SELECTED,
                     _INVOKABLE):
            cache.AddProperty(prop)
        self.cache = cache
        wanted = [self.uia.CreatePropertyCondition(_TYPE, t) for t in ROLES]
        types = self.uia.CreateOrConditionFromArray(wanted)
        self.want = self.uia.CreateAndConditionFromArray(
            [types, self.uia.CreatePropertyCondition(_OFFSCREEN, False)])

    def _run(self, fn, *args, timeout: float = 4.0):
        def afresh(pool) -> None:
            with self._lock:
                if self._pool is pool:
                    self._start()
            pool.shutdown(wait=False)

        for _ in range(3):
            began = threading.Event()

            def job(began=began):
                began.set()
                return fn(*args)
            with self._lock:
                pool = self._pool
                job_ = pool.submit(job)
            if not began.wait(timeout) and job_.cancel():
                afresh(pool)  # it waited behind another window that hangs, which says nothing about this one
                continue
            try:
                return job_.result(timeout)
            except cf.TimeoutError:
                # That thread belongs to the app that hangs now. Leave it and start afresh.
                log.warning("a window did not answer in %.1f s", timeout)
                afresh(pool)
                break
        raise TimeoutError("That app isn’t answering.")

    # -- reading ---------------------------------------------------------------

    def look(self, limit: int = 120, window: api.Window | None = None) -> Snapshot:
        t = time.perf_counter()
        win = window or api.foreground()
        if not win:
            return Snapshot(None)
        bubble = None
        if not win.title and not window:
            # A tip or a bubble without a name took the focus. What the person means is the window it belongs to.
            main = next((w for w in api.windows() if w.pid == win.pid), None)
            if main:
                win, bubble = main, win.hwnd
        if self._deaf.get(win.hwnd, 0) > time.monotonic():
            return Snapshot(win)
        page = None
        try:
            raw, texts, page = self._run(self._read, win, bubble, timeout=2.5)
        except TimeoutError:
            self._deaf[win.hwnd] = time.monotonic() + 45  # looking at the picture still works
            raw, texts = [], []
        except Exception:  # a window that closes while it is read
            log.debug("could not read %r", win.title, exc_info=True)
            raw, texts = [], []
        return Snapshot(win, arrange(raw, limit), texts, (time.perf_counter() - t) * 1000, page=page)

    @staticmethod
    def around(snap: Snapshot, limit: int = 8) -> Snapshot:
        """Add which other windows are open."""
        here = snap.window.hwnd if snap.window else 0
        snap.others = [w for w in api.windows() if w.hwnd != here][:limit]
        return snap

    def _read(self, win: api.Window, bubble: int | None = None) -> tuple[list[Element], list[str], tuple | None]:
        self._page = self._document = None
        raw: list[Element] = []
        texts: list[str] = []
        # An open menu covers the window, so what is under it does not count.
        menus = api.popups(win.pid)
        for hwnd in menus or [h for h in (bubble, win.hwnd) if h]:
            root = self.uia.ElementFromHandle(hwnd)
            found = root.FindAllBuildCache(4, self.want, self.cache)  # descendants
            for i in range(min(found.Length, 1500)):
                try:
                    self._take(found.GetElement(i), win, raw, texts)
                except Exception:  # gone by now
                    continue
        return raw, texts[:40], self._page

    def _take(self, el, win: api.Window, raw: list[Element], texts: list[str]) -> None:
        get = el.GetCachedPropertyValue
        role = ROLES.get(el.CachedControlType)
        r = el.CachedBoundingRectangle
        if not role or r.right <= r.left or r.bottom <= r.top:
            return
        name = tidy(el.CachedName)
        if role == "text":
            if name and name not in texts[-3:]:
                texts.append(name)
            return
        password = bool(el.CachedIsPassword)
        if role == "document":
            # Editors (Notepad, Word) are documents. A web page is one too, but read-only.
            size = (r.right - r.left) * (r.bottom - r.top)
            if not self._page or size > (self._page[2] - self._page[0]) * (self._page[3] - self._page[1]):
                self._page, self._document = (r.left, r.top, r.right, r.bottom), el
            if (r.right - r.left) < 40 or not el.CachedHasKeyboardFocus:
                return
            role, name = "field", name or "text editor"
        if not el.CachedIsEnabled:
            return
        value = "" if password else get(_VALUE)
        toggle, selected = get(_TOGGLE), get(_SELECTED)
        state = ""
        if role in ("checkbox", "button") and toggle in (0, 1):
            state = "on" if toggle == 1 else "off"
        elif selected is True and role in ("tab", "radio", "item"):
            state = "selected"
        raw.append(Element(0, role, name, (r.left, r.top, r.right, r.bottom), el.CachedAutomationId or "",
                           tidy(value if isinstance(value, str) else "", 60), state,
                           bool(el.CachedHasKeyboardFocus), password, bool(get(_INVOKABLE)), el))

    @staticmethod
    def front() -> int:
        return api.user32.GetForegroundWindow() or 0

    # -- acting ----------------------------------------------------------------

    def invoke(self, element: Element) -> bool:
        """Press a control without touching the mouse. False means: use the mouse."""
        if element.com is None or not element.invokable or element.role not in ("button", "link", "menuitem"):
            return False
        try:
            return self._run(self._invoke, element, timeout=1.2)
        except TimeoutError:
            return True  # the press opened a dialog that keeps the app busy
        except Exception:
            return False

    def _invoke(self, element: Element) -> bool:
        el = element.com
        if tidy(el.CurrentName) != element.name or not el.CurrentIsEnabled:
            return False  # the app reused this control for something else
        pattern = el.GetCurrentPattern(10000)
        if not pattern:
            return False
        pattern.QueryInterface(self.U.IUIAutomationInvokePattern).Invoke()
        return True

    def still_there(self, element: Element) -> tuple[int, int] | None:
        """Where the control is right now, or None if it has gone."""
        def check():
            r = element.com.CurrentBoundingRectangle
            if tidy(element.com.CurrentName) not in (element.name, "") or r.right <= r.left:
                return None
            return (r.left + r.right) // 2, (r.top + r.bottom) // 2
        if element.com is None:
            return element.center
        try:
            return self._run(check, timeout=1.0)
        except Exception:
            return None

    def focus_page(self) -> bool:
        """Put the keyboard on the page itself and out of any text field."""
        def work():
            if not self._document:
                return False
            self._document.SetFocus()
            return True
        self.look()
        try:
            if not self._run(work, timeout=1.0):
                return False
            time.sleep(0.05)
            return not self._run(lambda: self.uia.GetFocusedElement().CurrentControlType == 50004, timeout=1.0)
        except Exception:
            return False

    def password_focused(self) -> bool:
        def check():
            return bool(self.uia.GetFocusedElement().CurrentIsPassword)
        try:
            return self._run(check, timeout=1.0)
        except Exception:
            return False
