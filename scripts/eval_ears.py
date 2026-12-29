"""Speech recognition on this PC: Windows' own voice says each line, Swoop writes it down. No microphone, no sound."""
import sys
import tempfile
import time
import wave
from pathlib import Path

import comtypes.client
import numpy as np

from swoop import reflex
from swoop.voice import Ears

LINES = ["open notepad and type hello world", "scroll down", "set the volume to forty percent", "play lofi beats on youtube",
         "click the save button", "what is on my screen", "close this window", "search for running shoes", "take a screenshot"]
ears = Ears(sys.argv[1] if len(sys.argv) > 1 else "parakeet")
t = time.perf_counter()
ears.load()
print(f"loaded in {time.perf_counter() - t:.1f} s")
voice = comtypes.client.CreateObject("SAPI.SpVoice")
same, times = 0, []
with tempfile.TemporaryDirectory() as tmp:
    for i, line in enumerate(LINES):
        path = str(Path(tmp) / f"{i}.wav")
        stream = comtypes.client.CreateObject("SAPI.SpFileStream")
        stream.Format.Type = 18  # 16 kHz, 16 bit, mono
        stream.Open(path, 3)
        voice.AudioOutputStream = stream
        voice.Speak(line)
        stream.Close()
        with wave.open(path) as w:
            audio = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        t = time.perf_counter()
        heard = ears.transcribe(audio)
        times.append(time.perf_counter() - t)
        ok = reflex.compile(heard) == reflex.compile(line) or heard.lower().strip(" .?!") == line
        same += ok
        print(f"  {'ok  ' if ok else 'miss'} {times[-1]:.2f} s for {len(audio) / 16000:.1f} s of speech: {heard!r}")
times.sort()
print(f"{same}/{len(LINES)} understood, median {times[len(times) // 2]:.2f} s")
