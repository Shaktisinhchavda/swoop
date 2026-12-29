"""The voice and the eye start at the same moment, and both need COM."""
import subprocess
import sys

import pytest

CODE = """
import threading
from swoop.voice import Mouth
from swoop.win.eye import Eye
first, second = (Mouth, Eye) if {n} % 2 else (Eye, Mouth)
made = [first(), second()]
mouth = next(m for m in made if isinstance(m, Mouth))
eye = next(m for m in made if isinstance(m, Eye))
eye._run(lambda: eye.uia.GetRootElement(), timeout=20)
assert mouth.ready.wait(20), "no voice"
"""


@pytest.mark.parametrize("n", range(4))
def test_both_start(n):
    done = subprocess.run([sys.executable, "-c", CODE.format(n=n)], capture_output=True, text=True, timeout=50)
    assert done.returncode == 0, done.stderr[-800:]
