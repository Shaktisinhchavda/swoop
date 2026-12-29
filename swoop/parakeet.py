"""Recognisers that run on the processor through sherpa-onnx: NVIDIA's Parakeet, for English or 25 European languages, and Meta's
Omnilingual for all the others. Fetched once, checked, then offline."""

from __future__ import annotations

import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .config import HOME
from .fetching import download

RATE = 16000
_FROM = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"


@dataclass(frozen=True)
class Pack:
    name: str
    size: int
    sha256: str
    files: tuple[str, ...]  # encoder, decoder, joiner and tokens, and what else has to be there. Or the one model and its tokens


PACKS = {
    "parakeet": Pack("sherpa-onnx-nemo-parakeet-unified-en-0.6b-int8-non-streaming", 501_143_838,
                     "b27b56caa981ab573c6768ba1fb54a00775b34634ac69d8950059f0b3f790eeb",
                     ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt", "encoder.int8.weights")),
    "parakeet-v3": Pack("sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8", 488_140_948,
                        "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d",
                        ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")),
    "omnilingual": Pack("sherpa-onnx-omnilingual-asr-1600-languages-300M-ctc-v2-int8-2026-02-05", 292_313_120,
                        "951b32409aade32bd525310bb39e9666773ba3fc611a39e817f620936d76c631", ("model.int8.onnx", "tokens.txt")),
}


def folder(which: str = "parakeet") -> Path:
    return HOME / "models" / PACKS[which].name


def here(which: str = "parakeet") -> bool:
    return all((folder(which) / f).is_file() for f in PACKS[which].files)


def fetch(progress: Callable[[int], None] = lambda percent: None, url: str = "", sha256: str = "", which: str = "parakeet") -> None:
    """Download and unpack. The folder only appears once everything in it is complete and checked."""
    pack, at = PACKS[which], folder(which)
    archive = at.parent / f"{pack.name}.tar.bz2"
    download(url or f"{_FROM}{pack.name}.tar.bz2", archive, sha256 or pack.sha256, lambda size: progress(min(99, size * 100 // pack.size)))
    try:
        with tempfile.TemporaryDirectory(dir=at.parent, prefix="fetching-") as tmp:
            with tarfile.open(archive) as tar:
                tar.extractall(tmp, filter="data")
            if at.exists():  # an earlier copy with files missing
                shutil.rmtree(at)
            (Path(tmp) / pack.name).rename(at)
    finally:
        archive.unlink()


def pieces(audio: np.ndarray, longest: int = 30) -> list[np.ndarray]:
    """Cut long speech at its quietest moments: time and memory grow fast with length."""
    out = []
    while len(audio) > longest * RATE:
        start, step = (longest - 10) * RATE, RATE // 5
        window = audio[start:longest * RATE]
        loud = [float(np.square(window[i:i + step]).mean()) for i in range(0, len(window) - step + 1, step)]
        cut = start + int(np.argmin(loud)) * step + step // 2
        out.append(audio[:cut])
        audio = audio[cut:]
    return [*out, audio]


class Parakeet:
    def __init__(self, which: str = "parakeet", threads: int = min(6, os.cpu_count() or 6)) -> None:
        import sherpa_onnx

        files = [str(folder(which) / f) for f in PACKS[which].files[:4]]
        if len(files) == 2:
            self._model = sherpa_onnx.OfflineRecognizer.from_omnilingual_asr_ctc(model=files[0], tokens=files[1], num_threads=threads)
            return
        encoder, decoder, joiner, tokens = files
        self._model = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=encoder, decoder=decoder, joiner=joiner, tokens=tokens,
            num_threads=threads, model_type="nemo_transducer")

    def __call__(self, audio: np.ndarray) -> str:
        said = []
        for piece in pieces(audio):
            stream = self._model.create_stream()
            stream.accept_waveform(RATE, piece)
            self._model.decode_stream(stream)
            said.append(stream.result.text.strip())
        return " ".join(s for s in said if s)
