"""Which model for which PC, and what Swoop has found out about the ones it didn't know."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass

import httpx

from . import config
from .machine import Machine

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Brain:
    name: str
    label: str
    size: float  # GB to download
    vram: int  # MB on the graphics card for all of it, with room for the screen it reads
    about: str


# Best first. Each was run on Swoop's own tests before it came in here. The 8B is not above the 4B: it chose
# as many steps right (29 of 31), found as much by sight (11 of 11), and needs twice the memory and time.
BRAINS = (
    Brain("qwen3-vl:4b-instruct", "Qwen3-VL 4B", 3.3, 3900, "for cards with 4 GB or more"),
    Brain("qwen3-vl:2b-instruct", "Qwen3-VL 2B", 1.9, 2000, "for small cards, or none"),
    Brain("qwen3-vl:8b-instruct", "Qwen3-VL 8B", 6.2, 7600, "for cards with 8 GB or more"),
)
SMALLEST = min(BRAINS, key=lambda b: b.size)
KNOWN = {b.name: b for b in BRAINS}


def best(pc: Machine) -> Brain:
    return next((b for b in BRAINS if b.vram <= pc.vram), SMALLEST)


def pick(installed: list[str], wanted: str = "", pc: Machine | None = None) -> str:
    """The model to use: the one that was chosen, or else the best of the known ones that is here and fits."""
    if wanted:
        return wanted if wanted in installed or f"{wanted}:latest" not in installed else f"{wanted}:latest"
    if pc is None:
        from .machine import read
        pc = read()
    here = [b for b in BRAINS if b.name in installed]
    fits = next((b for b in here if b.vram <= pc.vram), None)
    return (fits or min(here, key=lambda b: b.size)).name if here else ""


# -- models Swoop doesn't know --------------------------------------------------


@dataclass
class Notes:
    """What a trial showed. The defaults are right for Qwen3-VL."""

    sees: bool = True
    boxes: str = "xy"  # how it writes a place: "xy" or "yx" in thousandths, "pixels", or "" when it can't point
    right: int = 0  # out of tries
    tries: int = 0
    step: float = 0.0  # seconds
    digest: str = ""

    @property
    def usable(self) -> bool:
        return self.tries == 0 or self.right * 2 > self.tries


def family(name: str) -> str:
    return re.sub(r"^.*/", "", name).split(":")[0].casefold()


def notes(name: str, digest: str = "") -> Notes | None:
    """None: never tried, or it is a newer download by the same name."""
    if name in KNOWN:
        return Notes()
    try:
        data = json.loads((config.HOME / "models.json").read_text("utf-8"))[name]
        found = Notes(**{k: v for k, v in data.items() if k in Notes.__dataclass_fields__})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return None if digest and found.digest != digest else found


def remember(name: str, found: Notes) -> None:
    path = config.HOME / "models.json"
    try:
        data = json.loads(path.read_text("utf-8"))
        data = data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        data = {}
    data[name] = asdict(found)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), "utf-8")
    tmp.replace(path)


@dataclass(frozen=True)
class Facts:
    """What Ollama says about a model that is here."""

    size: int = 0  # MB
    digest: str = ""
    abilities: tuple[str, ...] = ()

    @property
    def sees(self) -> bool:
        return "vision" in self.abilities


def facts(url: str, name: str) -> Facts:
    try:
        with httpx.Client(base_url=url, trust_env=False, timeout=5) as http:
            full = name if ":" in name.rsplit("/", 1)[-1] else name + ":latest"
            entry = next((m for m in http.get("/api/tags").json()["models"] if m["name"] in (name, full)), {})
            more = http.post("/api/show", json={"model": name}).json()
        return Facts(int(entry.get("size") or 0) >> 20, entry.get("digest") or "", tuple(more.get("capabilities") or ()))
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        log.info("no facts about %s: %s", name, e)
        return Facts()
