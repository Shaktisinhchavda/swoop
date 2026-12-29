"""Ears and mouth, both on this PC: speech recognition on the processor, Windows' own voices.

The graphics card stays free for the model. Which recogniser does the listening is in speech.py.
"""

from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from typing import Callable

import numpy as np
from rapidfuzz import fuzz, process

from . import parakeet, speech, win  # noqa: F401 - decides how COM starts, before comtypes does

log = logging.getLogger(__name__)
RATE = 16000
# What Whisper says when it hears nothing.
_GHOSTS = re.compile(r"^(?:altyazı m\.?k|ご視聴ありがとうございました|thank(?:s| you)(?: (?:so much|for watching))?|you|bye|okay|\.+|\[.*\]|\(.*\))?[.!]?$", re.I)


# Names that come out as sounds. Written down because a wrong web address is worse than a wrong word.
_MISHEARD = [
    (re.compile(r"\bopen(?=g[ei]t+h)", re.I), "open "),
    (re.compile(r"\bg[ei]t+[ -]?h(?:u|au)b\b", re.I), "GitHub"),
    (re.compile(r"\bsp[ao]t[aio]f(?:y|i|ie|ee)\b", re.I), "Spotify"),
    (re.compile(r"\b(?:loafy|low?[- ]?f(?:ee|i|y))(?=[ -](?:beats?|music|hip|songs?|study|girl|radio|mix|playlist)\b)", re.I), "lofi"),
]
# "Write" sounds like "right". What follows tells them apart.
_RIGHT = re.compile(r"^(?:right|rite|wright)\s+(?!(?:click|double|arrow|now|side|here|there|hand|away|after|before|one|up|button|corner|then|so|on|the|is|at|to|mouse)\b)(?=\w)", re.I)
_ADDRESS = re.compile(r"\b([a-z]{5,})(?=\.(?:com|org)\b)", re.I)


def tidy(text: str) -> str:
    """Put right the names a recogniser spells by ear, above all in web addresses."""
    from .win.apps import SITES

    text = re.sub(r"(?:^|(?<=[\s,.]))(?:u+h+|u+m+|uhm|erm|h?mm+)\b[,.]?\s*", "", text, flags=re.I)  # thinking aloud
    text = re.sub(r"^[\s'\"“”‘’,.;:-]+(?=\w)", "", text).strip()
    text = _RIGHT.sub("Write ", text)
    for pattern, right in _MISHEARD:
        text = pattern.sub(right, text)

    def address(m: re.Match) -> str:
        near = process.extractOne(m[1].lower(), [s for s in SITES if " " not in s and len(s) > 4], scorer=fuzz.ratio, score_cutoff=80)
        return near[0] if near and near[0] != m[1].lower() else m[1]
    return _ADDRESS.sub(address, text)


class Take:
    """One recording. The next one may start while this one is still being closed or understood."""

    LONGEST = 180  # seconds. Nobody talks that long to it; a key that got stuck does

    def __init__(self) -> None:
        self.stream = None
        self.chunks: list[np.ndarray] = []
        self.size, self.told = 0, False
        self.live = threading.Event()

    def audio(self) -> np.ndarray:
        return np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.float32)


class Ears:
    def __init__(self, model: str = "", language: str = "en", mic: str = "") -> None:
        """No model named: the best one for this PC and this language."""
        self.name, self.language, self.mic = speech.pick(model, language), language, mic
        self._model = None
        self.fetching: int | None = None  # percent, while the model is on its way
        self.trouble = ""  # why it could not be fetched
        self._loading = threading.Lock()
        self._take: Take | None = None  # what is being recorded now
        self._opening, self._counting = threading.Lock(), threading.Lock()
        self._running = 0  # streams that are not closed yet
        self._decode = threading.Lock()
        self.level = 0.0

    def ready(self) -> None:
        """Load the sound library and wake the microphone's driver once, so that the first press is as quick as the others."""
        import sounddevice as sd

        try:
            sd.InputStream(RATE, channels=1, dtype="float32", device=self._device()).close()
        except Exception as e:
            log.warning("microphone: %s", e)

    def load(self):
        with self._loading:
            if self._model is None:
                self._model = self._make(self.name)
                self.transcribe(np.zeros(RATE, np.float32))  # the first run is slow
        return self._model

    def missing(self) -> bool:
        return self._model is None and speech.where(self.name) is None

    def change(self, model: str, language: str) -> None:
        """Use another recogniser, fetching it if need be. The one there was goes on listening until then."""
        name = speech.pick(model, language)
        try:
            with self._loading:
                if name != self.name or self._model is None:
                    new = self._make(name)
                    with self._decode:
                        self._model, self.name, self.language = new, name, language
                    self.transcribe(np.zeros(RATE, np.float32))
                self.language, self.trouble = language, ""
        except Exception as e:
            self.trouble = str(e) if type(e) is OSError else "It could not be loaded."
            raise
        finally:
            self.fetching = None

    def _make(self, name: str):
        if speech.where(name) is None:
            self.fetching = 0
            try:
                speech.fetch(name, lambda percent: setattr(self, "fetching", percent))
            finally:
                self.fetching = None
        if name in parakeet.PACKS:
            return parakeet.Parakeet(name)
        from faster_whisper import WhisperModel

        return WhisperModel(speech.where(name) or name, "cpu", compute_type="int8", cpu_threads=min(6, os.cpu_count() or 6))

    @staticmethod
    def microphones() -> list[tuple[int, str]]:
        import sounddevice as sd

        host = sd.query_hostapis(sd.default.hostapi)["name"] if sd.default.hostapi is not None else None
        return [(i, d["name"]) for i, d in enumerate(sd.query_devices())
                if d["max_input_channels"] and (host is None or sd.query_hostapis(d["hostapi"])["name"] == host)]

    def _device(self) -> int | None:
        if not self.mic:
            return None
        return next((i for i, name in self.microphones() if self.mic.casefold() in name.casefold()), None)

    def start(self, on_partial: Callable[[str], None] | None = None, hints: str = "") -> None:
        """Listen. Called again while it listens, it only adds who wants to hear about it."""
        with self._opening:
            if not self._take:
                self._take = self._open()
            take = self._take
        if on_partial and not take.told:
            take.told = True
            threading.Thread(target=self._partials, args=(take, on_partial, hints), daemon=True, name="partials").start()

    def detach(self) -> Take | None:
        """Hand over what is being recorded. From now on a new recording can begin, whatever still happens to this one."""
        with self._opening:
            take, self._take, self.level = self._take, None, 0.0
        if take:
            take.live.clear()
        return take

    def drop(self) -> None:
        """It was no speech after all."""
        if take := self.detach():
            self._shut(take, stop=False)

    def _shut(self, take: Take, stop: bool) -> None:
        try:
            if take.stream:
                take.stream.stop() if stop else take.stream.abort()
                take.stream.close()
        except Exception as e:  # unplugged meanwhile. What was heard until then still counts
            log.warning("microphone: %s", e)
        finally:
            take.stream = None
            with self._counting:
                self._running -= 1

    def _open(self) -> Take:
        import sounddevice as sd

        def attempt() -> Take:
            take = Take()

            def heard(data, frames, when, status):
                if take.size > RATE * Take.LONGEST:
                    return
                block = data[:, 0].copy()
                take.chunks.append(block)
                take.size += len(block)
                self.level = float(np.sqrt(np.mean(block ** 2)))
            stream = sd.InputStream(RATE, channels=1, dtype="float32", blocksize=480, device=self._device(), callback=heard)
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            take.stream = stream
            take.live.set()
            return take
        try:
            take = attempt()
        except Exception:
            with self._counting:
                if self._running:
                    raise
            # The list of devices is made once. Something was plugged in or out since.
            sd._terminate()
            sd._initialize()
            take = attempt()
        with self._counting:
            self._running += 1
        return take

    def _partials(self, take: Take, on_partial, hints: str) -> None:
        seen = 0
        while take.live.is_set():
            time.sleep(0.15)
            audio = take.audio()
            if self._model is None or len(audio) < RATE * 0.5 or len(audio) - seen < RATE * 0.35:
                continue
            seen = len(audio)
            text = self.transcribe(audio, hints)
            if text and take.live.is_set():
                on_partial(text)

    def finish(self, hints: str = "", take: Take | None = None) -> str:
        """Stop listening and return what was said. Raises LookupError for a silent microphone."""
        take = take or self.detach()
        if not take:
            return ""
        time.sleep(0.12)  # the last syllable is still in the buffer
        self._shut(take, stop=True)
        audio = take.audio()
        if len(audio) < RATE * 0.25:
            return ""
        if float(np.abs(audio).max()) < 0.002:
            raise LookupError("The microphone is silent. Pick another one in Settings.")
        if self._model is None and self.fetching is None and self.missing():
            raise LookupError("Speech recognition isn’t on this PC yet. Choose one in the settings. You can type meanwhile.")
        if self._model is None and self.fetching is not None:
            raise LookupError(f"Still downloading speech recognition: {self.fetching}%. You can type meanwhile.")
        self.load()
        return self.transcribe(audio, hints)

    def transcribe(self, audio: np.ndarray, hints: str = "") -> str:
        with self._decode:
            if isinstance(self._model, parakeet.Parakeet):
                return tidy(speech.in_script(self._model(audio), self.language))
            segments, _ = self._model.transcribe(
                audio, language=self.language or None, beam_size=1, best_of=1, temperature=0, without_timestamps=True,
                condition_on_previous_text=False, hotwords=hints or None, vad_filter=False)
            text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.8).strip()
        return "" if _GHOSTS.match(text) else tidy(text)


def hints(names: list[str]) -> str:
    """The unusual words among the controls on screen: common ones need no help."""
    words = []
    for name in names:
        if 2 < len(name) < 32 and name not in words and not re.search(r"\d{4}|https?:|[\\/|]", name):
            words.append(name)
    return ", ".join(words)[:300]


class Mouth(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True, name="mouth")
        self._queue: queue.Queue[str] = queue.Queue()
        self.ready = threading.Event()
        self.start()

    def say(self, text: str) -> None:
        self._queue.put(re.sub(r"https?://\S+", "a link", text)[:400])

    def hush(self) -> None:
        self._queue.put("")

    def run(self) -> None:
        voice = None
        try:
            voice = self._voice()
            self.ready.set()
        except Exception:
            log.warning("no Windows voice", exc_info=True)
        while True:
            text = self._queue.get()
            try:
                voice = voice or self._voice()
                voice.Speak(text, 1 | 2 | 16)  # in the background, drop what is being said, plain text
            except Exception as e:  # no loudspeaker just now. There may be one the next time
                log.warning("speaking: %s", e)
                voice = None

    @staticmethod
    def _voice():
        import comtypes
        import comtypes.client

        comtypes.CoInitializeEx(0)
        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        voice.Rate = 2
        return voice
