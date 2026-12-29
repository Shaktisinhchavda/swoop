"""Finds and opens apps, folders, settings pages and sites by the name people use."""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from rapidfuzz import fuzz, process
from rapidfuzz.distance import JaroWinkler

from . import api

ALIASES = {
    "chrome": "google chrome", "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
    "word": "word", "explorer": "file explorer", "files": "file explorer", "calc": "calculator",
    "edge": "microsoft edge", "teams": "microsoft teams", "terminal": "terminal", "cmd": "command prompt",
}
SITES = {
    "youtube": "https://www.youtube.com", "gmail": "https://mail.google.com", "mail": "https://mail.google.com",
    "email": "https://mail.google.com", "inbox": "https://mail.google.com", "calendar": "https://calendar.google.com", "google": "https://www.google.com",
    "github": "https://github.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "whatsapp web": "https://web.whatsapp.com", "twitter": "https://x.com", "x": "https://x.com",
    "reddit": "https://www.reddit.com", "linkedin": "https://www.linkedin.com", "netflix": "https://www.netflix.com",
    "instagram": "https://www.instagram.com", "amazon": "https://www.amazon.com", "maps": "https://maps.google.com",
    "google maps": "https://maps.google.com", "google docs": "https://docs.google.com", "google drive": "https://drive.google.com",
    "google calendar": "https://calendar.google.com", "google sheets": "https://sheets.google.com", "google slides": "https://slides.google.com",
    "google meet": "https://meet.google.com", "google translate": "https://translate.google.com", "google photos": "https://photos.google.com",
    "google news": "https://news.google.com", "google keep": "https://keep.google.com",
    "wikipedia": "https://www.wikipedia.org", "hugging face": "https://huggingface.co", "stack overflow": "https://stackoverflow.com",
}
SETTINGS = {
    "settings": "", "bluetooth": "bluetooth", "wifi": "network-wifi", "wi-fi": "network-wifi", "display": "display",
    "sound": "sound", "battery": "batterysaver", "notifications": "notifications", "storage": "storagesense",
    "windows update": "windowsupdate", "updates": "windowsupdate", "night light": "nightlight", "mouse": "mousetouchpad",
    "wallpaper": "personalization-background", "background": "personalization-background", "colors": "colors",
    "dark mode": "colors", "startup apps": "startupapps", "installed apps": "appsfeatures", "default apps": "defaultapps",
    "privacy": "privacy", "date and time": "dateandtime", "language": "regionlanguage", "vpn": "network-vpn",
}
FOLDERS = {
    "downloads": "shell:Downloads", "documents": "shell:Personal", "desktop": "shell:Desktop",
    "pictures": "shell:My Pictures", "videos": "shell:My Video", "music folder": "shell:My Music",
    "recycle bin": "shell:RecycleBinFolder", "this pc": "shell:MyComputerFolder", "home folder": "shell:Profile",
}
_DOMAIN = re.compile(r"^(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?$", re.I)
# "notepad.exe" and "notes.txt" look like domains. They are not.
_FILE = re.compile(r"\.(?:exe|txt|pdf|docx?|xlsx?|pptx?|png|jpe?g|zip|py|js|html?|csv|md|json|mp[34])$", re.I)


_IN_BROWSER = re.compile(r"(.+?) (?:in|on|and|with|using) (?:the )?(brave|edge|microsoft edge|chrome|google chrome|firefox|opera|vivaldi)(?: browser)?$")


def _browser(name: str) -> str | None:
    """The program behind a browser's name, from where Windows keeps it."""
    import winreg

    exe = {"edge": "msedge", "microsoft edge": "msedge", "google chrome": "chrome"}.get(name, name) + ".exe"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}").strip('"')
            if os.path.exists(path):
                return path
        except OSError:
            continue
    return None


class Apps:
    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.index: dict[str, str] = {}
        try:
            self.index = json.loads(cache.read_text("utf-8"))
        except (OSError, ValueError):
            pass
        # New installs show up on the next start without anyone waiting for it.
        self._scan = threading.Thread(target=self.refresh, daemon=True, name="apps")
        self._scan.start()

    def refresh(self) -> None:
        script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                                 capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW).stdout
            found = {a["Name"].casefold(): a["AppID"] for a in json.loads(out.decode("utf-8"))}
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            return
        if found:
            self.index = found
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            self.cache.write_text(json.dumps(found, ensure_ascii=False), "utf-8")

    def ready(self, timeout: float = 15) -> bool:
        if not self.index:
            self._scan.join(timeout)
        return bool(self.index)

    # -- lookup ----------------------------------------------------------------

    def find(self, name: str) -> tuple[str, str, str] | None:
        """(kind, label, target) for a spoken name, or None."""
        name = re.sub(r"^(?:the|my|a)\s+|\s+(?:app|application|program|website|site|folder|window)$", "",
                      name.casefold().strip(" .!?\"'")).strip()
        if not name:
            return None
        if (m := _IN_BROWSER.match(name)) and (exe := _browser(m[2])):  # "YouTube in Brave", also when "in" was heard as "and"
            site = m[1].strip()
            url = SITES.get(site) or (site if "://" in site else "https://" + site if _DOMAIN.match(site) else "")
            if url:
                return "browser", f"{site} in {m[2]}", f"{exe}|{url}"
        if _DOMAIN.match(name) and not _FILE.search(name):
            return "site", name, name if "://" in name else "https://" + name
        page = re.sub(r"\s+settings?$", "", name)
        if name in SETTINGS or (page != name and page in SETTINGS):
            return "settings", name, "ms-settings:" + SETTINGS.get(name, SETTINGS.get(page, ""))
        if name in FOLDERS:
            return "folder", name, FOLDERS[name]
        self.ready()
        wanted = ALIASES.get(name, name)
        if wanted in self.index:
            return "app", wanted, self.index[wanted]
        if name in SITES:
            return "site", name, SITES[name]
        # "photoshop" for "Adobe Photoshop 2026", but never "word" for "WordPad".
        whole = [n for n in self.index if re.search(rf"\b{re.escape(wanted)}\b", n) and "uninstall" not in n]
        if whole:
            best = min(whole, key=len)
            return "app", best, self.index[best]
        if len(wanted) >= 4:  # what speech recognition does to names
            hit = process.extractOne(wanted, list(self.index), scorer=fuzz.ratio, score_cutoff=82)
            if hit:
                return "app", hit[0], self.index[hit[0]]
            # "Brau" is Brave: names are heard right at the start and wrong at the end.
            near = sorted(((JaroWinkler.normalized_similarity(wanted, n), n) for n in [*self.index, *SITES] if " " not in n), reverse=True)[:2]
            if " " not in wanted and near and near[0][0] >= 0.84 and (len(near) < 2 or near[0][0] - near[1][0] > 0.03):
                n = near[0][1]
                return ("app", n, self.index[n]) if n in self.index else ("site", n, SITES[n])
        return None

    @staticmethod
    def running(label: str) -> api.Window | None:
        label = label.casefold()
        short = label.replace(" ", "")
        for win in api.windows():
            tail = re.split(r"\s[-–—|]\s", win.title)[-1].casefold()
            if label == tail or short == win.app or label == win.title.casefold():
                return win
        return None

    def open(self, name: str, new: bool = False) -> str:
        """Open it, or bring it to the front if it is open already. Returns its label."""
        found = self.find(name)
        if not found:
            raise LookupError(f"I couldn’t find “{name}” on this PC.")
        kind, label, target = found
        if kind == "app" and not new:
            win = self.running(label)
            if win and api.activate(win.hwnd):
                return label
        front = api.foreground()
        before, title = (front.hwnd, front.title) if front else (0, "")
        if kind == "browser":
            exe, _, url = target.partition("|")
            subprocess.Popen([exe, url])
        else:
            os.startfile(f"shell:AppsFolder\\{target}" if kind == "app" else target)
        if not self._settle(before, title, label if kind == "app" else "", 10.0 if kind == "app" else 5.0) and kind == "app":
            raise TimeoutError(f"{label.capitalize()} is still starting. Say “keep going” when it’s there.")
        return label

    def _settle(self, before: int, title: str, label: str, timeout: float) -> bool:
        """Wait for something new in front. Some apps open behind; bring those forward."""
        end = time.monotonic() + timeout
        nudge = time.monotonic() + 2.5
        while time.monotonic() < end:
            time.sleep(0.05)
            now = api.foreground()
            # A site opens as a tab: the same window with another title.
            if now and now.pid != os.getpid() and now.title and (now.hwnd != before or (not label and now.title != title)):
                return True
            if label and time.monotonic() > nudge:
                win = self.running(label)
                if win:
                    return api.activate(win.hwnd)
        return False
