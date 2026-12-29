"""Muscle memory: a request that worked once runs again without the model.

After a successful run the steps are kept with the names of the controls they used, not
their positions. Words of the request that were typed become blanks, so "play daft punk
on spotify" also teaches "play miles davis on spotify". Every step is looked up on the
live screen again and passes the same safety check. If one doesn't fit, the model takes over.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .reflex import Step, clauses

_LEARNABLE = {"open", "click", "double", "right", "type", "press", "scroll", "window"}
_BLANK = re.compile(r"\{(\d)\}")


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s@.+#'/-]", " ", text.casefold()).split()).strip(" .")


@dataclass
class Skill:
    request: str  # with {0}, {1} for the blanks
    app: str  # the app in front when it started; empty if it opens its own
    steps: list[dict] = field(default_factory=list)
    used: int = 0
    failed: int = 0


class Skills:
    VERSION = 2

    def __init__(self, path: Path) -> None:
        self.path = path
        self.items: list[Skill] = []
        self.routines: dict[str, str] = {}
        self._lock = threading.Lock()
        try:
            data = json.loads(path.read_text("utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("not a list of skills")
            self.routines = dict(data.get("routines", {}))
            if data.get("version", 1) < self.VERSION:
                # Learned before anything checked that the job was really finished. Kept, but not used.
                path.with_suffix(".old.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
                self.save()
            else:
                self.items = [Skill(**s) for s in data.get("skills", [])]
        except (OSError, ValueError, TypeError):
            pass

    def save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": self.VERSION, "skills": [asdict(s) for s in self.items[-300:]],
                                       "routines": self.routines},
                                      indent=1, ensure_ascii=False), "utf-8")
            tmp.replace(self.path)

    # -- learning --------------------------------------------------------------

    def learn(self, request: str, app: str, steps: list[Step]) -> Skill | None:
        if not steps or len(steps) > 12 or any(s.do not in _LEARNABLE for s in steps):
            return None
        template, kept, blanks = _norm(request), [], 0
        for s in steps:
            row = {"do": s.do, "text": s.text, "target": s.target, "n": s.n}
            spoken = _norm(s.text)
            if s.do == "type":
                if len(spoken) >= 2 and re.search(rf"(?<!\w){re.escape(spoken)}(?!\w)", template) and blanks < 5:
                    template = re.sub(rf"(?<!\w){re.escape(spoken)}(?!\w)", f"{{{blanks}}}", template, count=1)
                    row["text"], blanks = f"{{{blanks}}}", blanks + 1
                else:
                    used = [r["text"] for r in kept if _BLANK.fullmatch(r["text"])]
                    if not used or spoken not in _norm(request):
                        return None  # the model made these words up for one occasion
            kept.append(row)
        if not re.match(r"[a-z]{2}", template):
            return None  # a request starts with what to do; a blank there would match anything
        skill = Skill(template, "" if steps[0].do == "open" else app, kept)
        self.items = [s for s in self.items if (s.request, s.app) != (skill.request, skill.app)] + [skill]
        self.save()
        return skill

    # -- remembering -----------------------------------------------------------

    def recall(self, request: str, app: str) -> tuple[Skill, list[Step]] | None:
        said = _norm(request)
        best = None
        for skill in reversed(self.items):
            if skill.app and skill.app != app:
                continue
            pattern = _BLANK.sub("(.+)", re.escape(skill.request).replace(r"\{", "{").replace(r"\}", "}"))
            m = re.fullmatch(pattern, said)
            if not m or any(len(clauses(g)) > 1 for g in m.groups()):  # a blank holds a thing, not one more command
                continue
            # The one with the fewest blanks knows the most about this request.
            if best is None or len(m.groups()) < len(best[1]):
                best = skill, [self._as_said(g, request) for g in m.groups()]
        if not best:
            return None
        skill, words = best
        order = [int(n) for n in _BLANK.findall(skill.request)]
        fill = dict(zip(order, words, strict=True))
        steps = [Step(r["do"], _BLANK.sub(lambda m: fill.get(int(m[1]), ""), r["text"]), r["target"], n=r["n"])
                 for r in skill.steps]
        return skill, steps

    @staticmethod
    def _as_said(words: str, request: str) -> str:
        """Give the typed words their capitals back."""
        m = re.search(re.escape(words), request, re.I)
        return m[0] if m else words

    def unlearn(self, skill: Skill | None) -> None:
        if skill in self.items:
            self.items.remove(skill)
            self.save()

    def report(self, skill: Skill, worked: bool) -> None:
        skill.used += 1
        skill.failed = 0 if worked else skill.failed + 1
        if skill.failed >= 2 and skill in self.items:
            self.items.remove(skill)  # the app has changed
        self.save()

    # -- routines --------------------------------------------------------------

    _TEACH = re.compile(r"(?:when|whenever|if) i say[,:]? [\"']?(.+?)[\"']?,? (?:then |please |you should )?((?:open|set|close|play|pause|"
                        r"turn|go|search|type|press|launch|start|mute|lock|scroll|show|minimi[sz]e|maximi[sz]e)\b.+)", re.I)

    def teach(self, text: str) -> str | None:
        m = self._TEACH.fullmatch(text.strip(" ."))
        if not m:
            return None
        phrase = _norm(m[1])
        self.routines[phrase] = m[2]
        self.save()
        return phrase

    def routine(self, text: str) -> str | None:
        return self.routines.get(_norm(text))
