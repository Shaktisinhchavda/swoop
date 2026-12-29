"""Settings, in one small JSON file under %LOCALAPPDATA%\\Swoop."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

HOME = Path(os.environ.get("SWOOP_HOME") or Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Swoop")


@dataclass
class Config:
    model: str = ""  # any model in Ollama. Empty: the best known one that is installed and fits this PC
    ollama: str = "http://127.0.0.1:11434"
    context: int = 4096
    keep_loaded: str = "15m"
    talk_key: str = "right ctrl"
    mic: str = ""  # part of a microphone's name; empty: the Windows default
    voice_model: str = ""  # one of speech.EARS, or any Whisper size. Empty: the best for this PC and language
    language: str = "en"  # empty: find out while listening
    speak: bool = True  # answer out loud when asked out loud
    quiet_hands: bool = True  # press buttons without moving the mouse where the app allows it
    confirm_sight: bool = True  # ask before clicking something found only by looking
    learn: bool = True
    journal: bool = True  # keep a log of what was asked and done, on this PC only
    max_steps: int = 14
    dry_run: bool = False

    @classmethod
    def load(cls) -> Config:
        try:
            data = json.loads((HOME / "config.json").read_text("utf-8-sig"))  # Notepad may put a mark in front
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        known = {f.name: type(f.default) for f in fields(cls)}
        good = {k: v for k, v in data.items() if k in known and type(v) is known[k]}
        cfg = cls(**good)
        host = cfg.ollama.split("//")[-1].split("/")[0].rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost", "[::1]"):
            # The promise is that the screen never leaves this PC. A typo must not break it.
            raise SystemExit(f"Swoop only talks to a model on this PC, and config.json points to {host}.")
        return cfg

    def save(self) -> None:
        HOME.mkdir(parents=True, exist_ok=True)
        tmp = HOME / "config.json.tmp"
        tmp.write_text(json.dumps(asdict(self), indent=2), "utf-8")
        tmp.replace(HOME / "config.json")

