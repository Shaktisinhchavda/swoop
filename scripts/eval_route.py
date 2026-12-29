"""Is a request one of the direct commands? Only phrasings the grammar does not know reach the model: uv run python scripts/eval_route.py [model]"""
import sys
import time

from swoop import commands
from swoop.planner import Planner

YT = ("brave", "Roses - YouTube - Brave")
CASES = [("i cant hear a thing", "volume up"), ("that is way too noisy", "volume down"), ("bring the sound to about twenty", "volume set 20"), ("paws the video now yaar", "pause"),
         ("hold on a second with the music", "pause"), ("carry on with the video", "play"), ("i dont like this song", "next"), ("skip a head one minute", "forward 60"),
         ("take me to the two minute mark", "seek 120"), ("i missed that say it again go back a little", "rewind"), ("fill the whole screen with it", "full screen"),
         ("get me out of full screen", "exit full screen"), ("my eyes hurt its so bright", "brightness down"), ("shut up", "mute|pause|volume down"), ("put words under the video", "captions"),
         ("make it go faster", "faster"), ("volume ko thoda kam karo", "volume down"), ("video band karo", "pause"), ("start it from the top", "restart"),
         ("play something by arijit singh", ""), ("put on some jazz", ""), ("show me the comments", ""), ("subscribe to this channel", ""), ("like the video", ""),
         ("share this with rahul", ""), ("turn on bluetooth", ""), ("the second video", ""), ("sort by newest", ""), ("sign me out", ""), ("mark it as unread", ""),
         # Not looked at while the prompt was written:
         ("its too low i want it higher", "volume up"), ("skip this part jump forty seconds", "forward 40"), ("awaaz badhao", "volume up"), ("gaana chalu karo", "play"), ("agla gaana", "next"),
         ("what did he say", "rewind|"), ("can you hush", "mute|pause|volume down"), ("make the picture big", "full screen"), ("next one please yaar", "next"), ("dim it a bit", "brightness down"),
         ("who is singing this", ""), ("read the comments to me", ""), ("save it to watch later", ""), ("set an alarm for seven", ""), ("make a playlist", ""), ("follow the artist", "")]
p = Planner(sys.argv[1] if len(sys.argv) > 1 else "qwen3-vl:4b-instruct", "http://127.0.0.1:11434", 4096, "15m")
good, times = 0, []
for said, want in CASES:
    direct = commands.understand(said) or ((c := commands.shortcut(said, *YT)) and (c.name, 0))
    t = time.perf_counter()
    table = {} if direct else commands.guessable(said, *YT)
    hit = direct or (table and p.route(said, {n: c.about for n, c in table.items()}, f"{YT[1]} (brave)")) or None
    if table:
        times.append(time.perf_counter() - t)
    got = f"{hit[0]} {hit[1]}" if hit else ""
    ok = any(got.startswith(w) if w else not got for w in want.split("|"))
    good += ok
    if not ok:
        print(f"MISS {said!r}: wanted {want or 'something else'!r}, got {got or 'something else'!r}")
print(f"{good}/{len(CASES)}, first {times[0]:.2f} s, median {sorted(times)[len(times) // 2]:.2f} s")
