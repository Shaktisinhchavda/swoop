"""What Swoop heard, understood and did, one JSON object per line. It stays on this PC.

Without it nobody can tell why a request went wrong: `swoop log` prints it.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path


class Journal:
    LIMIT = 1_000_000  # then the oldest half goes

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._lock = threading.Lock()

    def write(self, what: str, **more) -> None:
        if not self.path:
            return
        line = json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "what": what, **more}, ensure_ascii=False, default=str)
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > self.LIMIT:
                    self.path.replace(self.path.with_suffix(".old.jsonl"))
                with self.path.open("a", encoding="utf-8", errors="replace") as f:
                    f.write(line + "\n")
        except (OSError, ValueError):
            pass  # a full disk or a broken title must not stop a run

    def read(self, last: int = 60) -> list[dict]:
        try:
            lines = self.path.read_text("utf-8", errors="replace").splitlines()[-last:] if self.path else []
        except OSError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
        return out


    def requests(self, last: int = 40) -> list[dict]:
        """The last requests with all that belongs to them, never half of one."""
        rows = [r for r in self.read(6000) if isinstance(r, dict)]
        starts = [i for i, r in enumerate(rows) if r.get("what") == "asked"][-last:]
        return rows[starts[0]:] if starts else rows


class Handler(logging.Handler):
    """Warnings and errors go to the same place: the app has no console to print them on."""

    def __init__(self, journal: Journal) -> None:
        super().__init__(logging.WARNING)
        self.journal = journal

    def emit(self, record: logging.LogRecord) -> None:
        more = {"trace": logging.Formatter().formatException(record.exc_info)[-1500:]} if record.exc_info else {}
        self.journal.write("trouble", where=record.name, text=record.getMessage(), **more)


def readable(rows: list[dict]) -> str:
    out = []
    for r in rows:
        clock, what = r.pop("at", "")[11:], r.pop("what", "")
        if what == "asked":
            out.append("")
        out.append(f"{clock}  {what:<10} " + "  ".join(f"{v}" if k == "text" else f"{k}={v}" for k, v in r.items() if v not in ("", [], None)))
    return "\n".join(out).strip()
