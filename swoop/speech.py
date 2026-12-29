"""Which speech recogniser for which PC and language, and getting it."""

from __future__ import annotations

import os
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import config, parakeet
from .fetching import download
from .machine import Machine

EUROPE = frozenset("en es fr de bg hr cs da nl et fi el hu it lv lt mt pl pt ro sk sl sv ru uk".split())
ALL = None  # every one on the list below


@dataclass(frozen=True)
class Ear:
    name: str
    label: str
    size: int  # MB to download
    ram: int  # MB the PC should have
    languages: frozenset[str] | None
    about: str
    repo: str = ""  # Whisper: where it is, which version, and what the big file must be
    commit: str = ""
    sha256: str = ""
    files: tuple[str, ...] = ("config.json", "tokenizer.json", "vocabulary.txt")

    def knows(self, language: str) -> bool:
        """An empty language means: find out yourself."""
        return self.languages is ALL or language in self.languages


_EN = frozenset(["en"])
# Measured on real recordings, December 2026: here Omnilingual was as good as Whisper Turbo or far better, and seven times as fast.
# In Tamil, Urdu, Chinese, Japanese and Turkish it was not.
_OMNI = frozenset("hi bn gu mr te kn ml pa ne ar".split())
EARS = (
    Ear("parakeet", "Parakeet", 478, 7000, _EN, "English, the most accurate"),
    Ear("parakeet-v3", "Parakeet v3", 466, 7000, EUROPE, "25 European languages"),
    Ear("omnilingual", "Omnilingual", 279, 3000, ALL, "for Indian languages and Arabic, quick"),
    Ear("turbo", "Whisper Turbo", 1550, 12000, ALL, "every language, slower",
        "dropbox-dash/faster-whisper-large-v3-turbo", "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf",
        "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da",
        ("config.json", "tokenizer.json", "vocabulary.json", "preprocessor_config.json")),
    Ear("base.en", "Whisper Base", 141, 0, _EN, "English, the lightest",
        "Systran/faster-whisper-base.en", "3d3d5dee26484f91867d81cb899cfcf72b96be6c",
        "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"),
    Ear("small", "Whisper Small", 464, 3000, ALL, "every language, less accurate",
        "Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120",
        "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
    Ear("base", "Whisper Base, all languages", 141, 0, ALL, "the lightest, only good for European ones",
        "Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
        "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
)
KNOWN = {e.name: e for e in EARS}
KNOWN["large-v3-turbo"] = KNOWN["turbo"]

LANGUAGES = {
    "en": "English", "hi": "Hindi", "ar": "Arabic", "bn": "Bengali", "bg": "Bulgarian", "zh": "Chinese", "hr": "Croatian", "cs": "Czech",
    "da": "Danish", "nl": "Dutch", "et": "Estonian", "fi": "Finnish", "fr": "French", "de": "German", "el": "Greek", "gu": "Gujarati",
    "he": "Hebrew", "hu": "Hungarian", "id": "Indonesian", "it": "Italian", "ja": "Japanese", "kn": "Kannada", "ko": "Korean",
    "lv": "Latvian", "lt": "Lithuanian", "ml": "Malayalam", "mt": "Maltese", "mr": "Marathi", "ne": "Nepali", "no": "Norwegian",
    "fa": "Persian", "pl": "Polish", "pt": "Portuguese", "pa": "Punjabi", "ro": "Romanian", "ru": "Russian", "sk": "Slovak",
    "sl": "Slovenian", "es": "Spanish", "sw": "Swahili", "sv": "Swedish", "ta": "Tamil", "te": "Telugu", "th": "Thai", "tr": "Turkish",
    "uk": "Ukrainian", "ur": "Urdu", "vi": "Vietnamese",
}


# Where the scripts of India begin in Unicode. Each has the same letter at the same place.
_INDIC = {"hi": 0x900, "mr": 0x900, "ne": 0x900, "bn": 0x980, "pa": 0xA00, "gu": 0xA80, "ta": 0xB80, "te": 0xC00, "kn": 0xC80, "ml": 0xD00}


def in_script(text: str, language: str) -> str:
    """Omnilingual can't be told the language, and may write a few Gujarati words in Hindi's letters. Put them into the right ones."""
    if not (to := _INDIC.get(language)):
        return text
    out = []
    for c in text:
        at = ord(c)
        if 0x900 <= at < 0xD80 and at not in (0x964, 0x965):  # the full stops are shared
            same = chr(to + at % 0x80)
            c = same if unicodedata.category(same) != "Cn" else c  # Tamil has fewer letters
        out.append(c)
    return "".join(out)


def best(pc: Machine, language: str = "en") -> Ear:
    if language in _OMNI:
        return KNOWN["omnilingual"]
    return next(e for e in EARS if e.knows(language) and e.ram <= pc.ram and e.name != "omnilingual")


def pick(wanted: str = "", language: str = "en", pc: Machine | None = None) -> str:
    """The one that was chosen, unless it doesn't know the language. A Whisper that isn't on the list is taken as it is."""
    if wanted and (wanted not in KNOWN or KNOWN[wanted].knows(language)):
        if wanted in KNOWN or language == "en" or not wanted.endswith(".en"):
            return KNOWN[wanted].name if wanted in KNOWN else wanted
    if pc is None:
        from .machine import read
        pc = read()
    return best(pc, language).name


def folder(name: str) -> Path:
    return config.HOME / "models" / f"whisper-{name}"


def _shared() -> Path:
    home = Path(os.environ.get("HF_HOME") or Path.home() / ".cache/huggingface")
    return Path(os.environ.get("HF_HUB_CACHE") or home / "hub")


def where(name: str) -> str | None:
    """The folder of a recogniser that is on this PC, all of it."""
    if name in parakeet.PACKS:
        return str(parakeet.folder(name)) if parakeet.here(name) else None
    if ear := KNOWN.get(name):
        # An earlier Swoop, or another program, may have fetched it into Hugging Face's own folder.
        others = _shared().glob(f"models--*--{ear.repo.split('/')[1]}/snapshots/*")
        return next((str(at) for at in (folder(ear.name), *others) if all((at / f).is_file() for f in ("model.bin", *ear.files))), None)
    from faster_whisper.utils import download_model

    try:
        path = download_model(name, local_files_only=True)
        return path if (Path(path) / "model.bin").exists() else None
    except Exception:
        return None


def fetch(name: str, progress: Callable[[int], None] = lambda percent: None) -> None:
    """Download it. Raises OSError with the reason."""
    if name in parakeet.PACKS:
        parakeet.fetch(progress, which=name)
    elif ear := KNOWN.get(name):
        at = f"https://huggingface.co/{ear.repo}/resolve/{ear.commit}/"
        for f in ear.files:
            download(at + f, folder(ear.name) / f)
        # The big one comes last: only with it the folder counts as complete.
        download(at + "model.bin", folder(ear.name) / "model.bin", ear.sha256,
                 lambda size: progress(min(99, size * 100 // (ear.size << 20))))
    else:
        from faster_whisper.utils import download_model

        try:
            download_model(name)
        except Exception as e:
            raise OSError(f"“{name}” can’t be fetched ({type(e).__name__}).") from None
