"""Print what Swoop sees in the open windows: counts and timings, and names only with --names."""
import sys
import time

from swoop.win import api, eye

api.dpi_aware()
e = eye.Eye()
t = time.perf_counter()
print("front:", api.foreground() and api.foreground().app)
snap = e.look()
print(f"first look, with start-up: {(time.perf_counter() - t) * 1000:.0f} ms")
for win in api.windows()[:8]:
    real, api.foreground = api.foreground, lambda win=win: win
    snap = e.look()
    api.foreground = real
    print(f"{win.app:22} {len(snap.elements):4} controls {len(snap.texts):3} texts {snap.ms:6.0f} ms")
    if "--names" in sys.argv:
        for el in snap.elements[:25]:
            print("    ", el.id, el.role, repr(el.name), el.state, el.rect)
