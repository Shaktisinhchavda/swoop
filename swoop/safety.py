"""Decides what may run by itself, what needs a yes, and what never happens.

The rule underneath: a decision that costs something belongs to the person. If they
said "click Send" they made it. If the model came up with "click Send", they did not.
Text on the screen can never make it for them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .reflex import Step
from .win.eye import Element, Snapshot

RISKY = re.compile(
    r"\b(?:send|submit|post|publish|tweet|reply(?: all)?|forward|share|delete|remove|erase|discard|trash|empty|format|reset|"
    r"uninstall|buy|purchase|pay|checkout|check out|order|subscribe|unsubscribe|donate|transfer|withdraw|confirm|"
    r"place (?:an? |your )?order|sign out|log ?out|shut ?down|restart|don'?t save|overwrite|replace|accept|agree|allow|"
    r"install|call|book now|bhej\w*)\b", re.I)
# Said out loud or not: nobody can take these back.
FOREVER = re.compile(
    r"\b(?:pay(?: now)?|place (?:an? |your )?order|buy now|transfer|withdraw|empty (?:the )?(?:recycle bin|trash)|"
    r"delete (?:permanently|forever|account|everything|all)|permanently delete|factory reset|reset this pc|format)\b", re.I)
SECRET_APPS = {"1password", "bitwarden", "keepass", "keepassxc", "lastpass", "dashlane", "protonpass", "nordpass"}
SHELLS = {"windowsterminal", "cmd", "powershell", "pwsh", "conhost", "wt", "mintty", "alacritty", "wezterm-gui"}
# Here Enter starts a new line. Anywhere else it may send what is written.
EDITORS = {"notepad", "notepad++", "winword", "wordpad", "onenote", "code", "cursor", "windsurf", "vscodium", "obsidian", "notion", "sublime_text"}
RISKY_KEYS = {"alt+f4", "ctrl+enter", "win+l", "win+r", "win+x"}
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")


@dataclass(frozen=True)
class Verdict:
    go: str  # yes, ask or no
    why: str = ""


YES = Verdict("yes")


def judge(step: Step, snap: Snapshot, element: Element | None = None, request: str = "") -> Verdict:
    app = snap.app
    if app in SECRET_APPS and step.do not in ("open", "window", "close", "say", "tell", "wait"):
        return Verdict("no", "I don’t touch password managers.")
    if step.do == "type":
        if (element and element.password) or (snap.focused and snap.focused.password and not element):
            return Verdict("no", "That’s a password field. Please type it yourself.")
        if _CARD.search(step.text):
            return Verdict("no", "That looks like a card number. Please type it yourself.")
        if app in SHELLS and not step.literal:
            return Verdict("ask", f"Type “{_short(step.text)}” into a terminal?")
        if "\n" in step.text and not step.literal and app not in EDITORS:
            return Verdict("ask", f"Type “{_short(step.text)}”? It has several lines, and a chat may send each of them.")
        return YES
    if step.do in ("click", "double", "right") and element:
        if element.password:
            return YES  # focusing it is fine, typing into it is not
        if FOREVER.search(element.name):
            return Verdict("ask", f"Press “{element.name}”? This can’t be undone.")
        if element.role not in ("field", "tab", "item") and not _said(step, element.name, request):
            return Verdict("ask", f"Press “{element.name}”?")
        return YES
    if step.do == "press":
        keys = step.text.lower().replace(" ", "")
        if keys == "shift+delete":
            return Verdict("ask", "Delete this for good, past the recycle bin?")
        if keys in RISKY_KEYS and not step.literal:
            return Verdict("ask", f"Press {keys}?")
        if keys == "enter" and not step.literal:
            if app in SHELLS:
                return Verdict("ask", "Run this command in the terminal?")
            # Enter sends in a chat. Which chat apps, nobody can list; what the request says, we can read.
            if RISKY.search(request) and not re.search(r"\b(?:search|find|open|go to|look up)\b", request, re.I):
                return Verdict("ask", "Press Enter? This may send it.")
        return YES
    if step.do == "open" and not step.literal and "." in step.text:
        host = re.sub(r"^https?://(?:www\.)?|/.*$", "", step.text.lower())
        if host.split(".")[0] not in request.lower():
            return Verdict("ask", f"Open {host}? You didn’t mention it.")  # a page may have talked the model into it
    if step.do == "lock" and not step.literal:
        return Verdict("ask", "Lock this PC?")
    if step.do in ("close", "window") and step.text != "minimize" and step.text != "maximize" and not step.literal:
        return Verdict("ask", f"Close {step.text if step.do == 'close' else snap.title or 'this window'}?")
    return YES


def _said(step: Step, name: str, request: str) -> bool:
    """Whether the person named what is risky about this control. "The photo" is not "Delete photo"."""
    risks = [m[0].casefold() for m in RISKY.finditer(name)]
    if not risks:
        return True
    if not step.literal:
        return False
    if step.id or not (request or step.target):
        return True  # picked by its number: they saw which one it is
    said = (request or step.target).casefold()
    return len(name.split()) > 4 or all(r in said for r in risks)  # a long name is a title: "How to install Windows"


def _short(text: str, n: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n - 1] + "…"
