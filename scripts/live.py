"""The whole agent, model included, on the real Calculator. Waits until nobody is using the PC."""
import logging
import sys
import time

sys.path.insert(0, "tests")
sys.stdout.reconfigure(encoding="utf-8")
from test_desktop import _idle

from swoop.__main__ import _agent
from swoop.agent import Events
from swoop.config import Config
from swoop.win import api

logging.basicConfig(level=logging.INFO, format="      %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
api.dpi_aware()
end = time.time() + 240
while _idle() < 6 and time.time() < end:
    time.sleep(0.3)
if _idle() < 6:
    sys.exit("skipped: someone is using this PC")


class Show(Events):
    def step(self, text, how): print(f"    {time.perf_counter() - t0:5.2f} s  {how:7} {text}", flush=True)
    def ask(self, q): print("    asks:", q, "-> no"); return False


import tempfile
from pathlib import Path

from swoop.skills import Skills

agent = _agent(Config(), Show())
agent.skills = Skills(Path(tempfile.mkdtemp()) / "skills.json")  # practice must not end up in the real memory
was_open = agent.apps.running("calculator")
agent.planner.warm(agent.eye.look())
for request in ("open calculator", "work out 12 times 30 in the calculator", "what number does the calculator show",
                "what colour is the equals button", "switch the calculator to scientific mode", "switch the calculator to standard mode",
                "switch the calculator to scientific mode"):
    t0 = time.perf_counter()
    print(f"\n> {request}", flush=True)
    said = agent.run(request)
    print(f"  = {said}  ({time.perf_counter() - t0:.2f} s)  screen: {agent.eye.look().texts[:4]}", flush=True)
    if said == "Stopped.":
        break
win = agent.apps.running("calculator")
if win and not was_open:
    api.close(win.hwnd)
