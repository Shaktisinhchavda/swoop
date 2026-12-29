"""swoop            start the app
swoop do "..."   run one request from the terminal
swoop doctor     check what is there and what is missing
swoop log        what it heard, understood and did lately
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from importlib.metadata import version


def main() -> int:
    ap = argparse.ArgumentParser(prog="swoop", description="A local voice and screen agent for Windows.")
    ap.add_argument("command", nargs="?", choices=["app", "do", "doctor", "log", "selfcheck"], default="app")
    ap.add_argument("request", nargs="*")
    ap.add_argument("--dry-run", action="store_true", help="show the steps and touch nothing")
    ap.add_argument("--model", help="an Ollama model to use for this run")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--version", action="version", version=f"swoop {version('swoop')}")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):  # a Windows console in cp1252 can't print a curly quote
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    from .config import Config
    from .win import api

    api.dpi_aware()
    if args.command == "selfcheck":
        from .selfcheck import run

        return run(" ".join(args.request))
    try:
        cfg = Config.load()
    except SystemExit as e:
        if args.command == "app":
            api.box(str(e))
        raise
    if args.model:
        cfg.model = args.model
    if args.dry_run:
        cfg.dry_run = True
    if args.command == "doctor":
        return doctor(cfg)
    if args.command == "log":
        from .config import HOME
        from .journal import Journal, readable

        print(readable(Journal(HOME / "journal.jsonl").requests(int(next(iter(args.request), 0)) if "".join(args.request).isdigit() else 40)) or "Nothing yet.")
        return 0
    if args.command == "do":
        return do(cfg, " ".join(args.request))
    try:
        from .ui.app import main as start

        return start(cfg)
    except Exception:
        # Started from its shortcut there is no console, and a crash would look like nothing at all.
        import traceback

        from .config import HOME

        HOME.mkdir(parents=True, exist_ok=True)
        (HOME / "crash.txt").write_text(traceback.format_exc(), "utf-8", errors="replace")
        api.box(f"Swoop could not start.\n\n{traceback.format_exc(limit=0).strip()[-300:]}\n\nDetails: {HOME / 'crash.txt'}")
        if getattr(sys, "frozen", False):
            return 1  # said once is enough
        raise


def _agent(cfg, events):
    from .agent import Agent
    from . import models, trial
    from .config import HOME
    from .ollama import installed
    from .skills import Skills
    from .win.apps import Apps
    from .win.eye import Eye

    here = installed(cfg.ollama) or []
    model = models.pick(here, cfg.model)
    planner = trial.planner(cfg, model, lambda text: print(f"  {text}", flush=True)) if model in here else None
    from .journal import Journal

    return Agent(cfg, Eye(), Apps(HOME / "apps.json"), planner, Skills(HOME / "skills.json"), events,
                 journal=Journal(HOME / "journal.jsonl" if cfg.journal else None))


def do(cfg, request: str) -> int:
    from .agent import Events
    from .win.watch import Keys

    if not request:
        print('Say what to do: swoop do "open notepad"')
        return 2

    class Terminal(Events):
        ok = False
        start = time.monotonic()

        def step(self, text, how):
            print(f"  {time.monotonic() - self.start:5.2f} s  {how:7} {text}", flush=True)

        def ask(self, question):
            try:
                return input(f"  {question} [y/N] ").strip().lower() in ("y", "yes")
            except EOFError:
                return False

        def marks(self, elements):
            for e in elements[:40]:
                print(f"    {e.id:3} {e.role} {e.name}")

        def finish(self, ok, text):
            self.ok = ok
            print(f"  {time.monotonic() - self.start:5.2f} s  {text}")
    events = Terminal()
    agent = _agent(cfg, events)
    Keys("", lambda on: None, lambda: None, agent.stop).start()  # Esc twice works here too
    events.start = time.monotonic()
    agent.run(request)
    return 0 if events.ok else 1


def doctor(cfg) -> int:
    from . import machine, models, speech
    from .config import HOME
    from .ollama import installed
    from .win.eye import Eye

    bad = 0

    def line(ok: bool, what: str, fix: str = "") -> None:
        nonlocal bad
        bad += not ok
        print(("ok    " if ok else "fix   ") + what + (f"\n      {fix}" if not ok and fix else ""))
    pc = machine.read()
    print(f"      This PC: {pc}, {pc.cores} threads")
    here = installed(cfg.ollama)
    line(here is not None, "Ollama is running", "Start Ollama, or get it from https://ollama.com/download")
    model, best = models.pick(here or [], cfg.model), models.best(pc)
    line(model in (here or []), f"Model: {model or 'none'}", f"ollama pull {best.name}")
    if model != best.name:
        print(f"      The best one for this PC is {best.name}")
    snap = Eye().look()
    line(snap.window is not None, f"Reading the screen: {len(snap.elements)} controls in {snap.ms:.0f} ms")
    try:
        from .voice import Ears

        mics = Ears.microphones()
        line(bool(mics), f"Microphones: {len(mics)}", "Plug one in, or allow it in Windows' privacy settings")
    except Exception as e:
        line(False, "Microphone", str(e))
    name = speech.pick(cfg.voice_model, cfg.language)
    line(speech.where(name) is not None, f"Speech recognition: {name}", "Start Swoop: its first window gets it")
    print(f"\nSettings and learned skills: {HOME}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
