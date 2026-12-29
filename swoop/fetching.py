"""Downloads a big file: goes on where it stopped, also after a restart, and checks what arrived."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from pathlib import Path

import httpx

TRIES, REST = 5, 2.0


def download(url: str, to: Path, sha256: str = "", progress: Callable[[int], None] = lambda size: None) -> None:
    """progress is told how many bytes are here. Raises OSError with the reason."""
    part = to.with_name(to.name + ".part")
    to.parent.mkdir(parents=True, exist_ok=True)
    tries = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        try:
            _more(url, part, have, progress)
            break
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 416:  # nothing is left to send
                break
            if e.response.status_code < 500 or tries >= TRIES:
                raise OSError(f"The download was refused ({e.response.status_code}).") from None
        except httpx.HTTPError as e:
            if tries >= TRIES:
                raise OSError(f"The download stopped ({type(e).__name__}).") from None
        # A line that drops now and then may still get there: only tries without any progress count.
        tries = 0 if part.exists() and part.stat().st_size > have else tries + 1
        time.sleep(REST)
    if sha256:
        with part.open("rb") as f:
            right = hashlib.file_digest(f, "sha256").hexdigest() == sha256
        if not right:
            part.unlink()
            raise OSError("The download arrived damaged.")
    part.replace(to)


def _more(url: str, part: Path, have: int, progress: Callable[[int], None]) -> None:
    headers = {"Range": f"bytes={have}-"} if have else {}
    with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=30) as r:
        r.raise_for_status()
        if r.status_code != 206:  # it starts from the beginning, whatever was asked
            have = 0
        with part.open("ab" if have else "wb") as out:
            for block in r.iter_bytes(1 << 20):
                out.write(block)
                have += len(block)
                progress(have)
