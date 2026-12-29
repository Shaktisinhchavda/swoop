"""Ollama from the outside: is it there, start it, and fetch a model with it."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

import httpx

PAGE = "https://ollama.com/download"
_CLOUD = re.compile(r"[:-]cloud$", re.I)


def installed(url: str) -> list[str] | None:
    """The models Ollama has on this PC, or None if it isn't running.

    It also lists models of its cloud service. Those would send the screen away, so for Swoop they don't exist."""
    try:
        reply = httpx.get(url + "/api/tags", timeout=3, trust_env=False)
        return [m["name"] for m in reply.json()["models"] if not m.get("remote_host") and not _CLOUD.search(m["name"])]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return None


def name(typed: str) -> str:
    """What a person typed or pasted, as Ollama writes it: "ollama run gemma4" is gemma4:latest."""
    said = re.sub(r"^(?:ollama\s+(?:run|pull)\s+|(?:https?://)?(?:www\.)?ollama\.com/(?:library/)?)", "", typed.strip(), flags=re.I).strip("/ ")
    said = re.sub(r"^(?:https?://)?huggingface\.co/", "hf.co/", said)
    if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*(?::[\w.-]+)?", said):
        return ""
    return said if ":" in said else said + ":latest"


def program() -> Path | None:
    """Its tray app, which also runs the server. Otherwise the command line one."""
    home = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama"
    for path in (home / "ollama app.exe", home / "ollama.exe"):
        if path.exists():
            return path
    found = shutil.which("ollama")
    return Path(found) if found else None


def start(url: str, wait: float = 20) -> bool:
    """Start it if it is installed. True once it answers."""
    path = program()
    if not path:
        return False
    try:
        subprocess.Popen([str(path)] + ([] if "app" in path.name else ["serve"]), creationflags=subprocess.CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if installed(url) is not None:
            return True
        time.sleep(0.5)
    return False


def pull(url: str, model: str, progress: Callable[[int], None], stop: Callable[[], bool] = lambda: False) -> None:
    """Fetch a model. What is there already stays, also after a stop. Raises OSError with the reason."""
    if _CLOUD.search(model):
        raise OSError("That model runs on Ollama’s servers, not on this PC. Swoop doesn’t send your screen anywhere.")
    sizes: dict[str, tuple[int, int]] = {}
    try:
        with httpx.stream("POST", url + "/api/pull", json={"model": model}, trust_env=False, timeout=httpx.Timeout(None, connect=5)) as reply:
            done = False
            for line in reply.iter_lines():
                if stop():
                    return
                part = json.loads(line) if line.strip() else {}
                if part.get("error"):
                    raise OSError(f"There is no model called {model}. Check the name on ollama.com." if "manifest" in part["error"] and "not exist" in part["error"]
                                  else part["error"])
                if part.get("total"):
                    sizes[part.get("digest", "")] = part.get("completed", 0), part["total"]
                    have, all_ = (sum(x) for x in zip(*sizes.values(), strict=True))
                    progress(min(99, have * 100 // all_))
                done = done or part.get("status") == "success"
    except (httpx.HTTPError, ValueError) as e:
        raise OSError(f"The download stopped ({type(e).__name__}).") from None
    if not done:
        raise OSError("The download stopped before it was complete.")
    progress(100)
