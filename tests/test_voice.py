"""What was heard, before it becomes a command. No model and no microphone needed."""

import hashlib
import http.server
import io
import tarfile
import threading

import numpy as np
import pytest

from swoop import parakeet, reflex
from swoop.voice import Ears, Take, tidy


@pytest.mark.parametrize("heard, meant", [
    ("Open gethub.com", "Open GitHub.com"), ("Opengethub.com", "Open GitHub.com"), ("Open gethaub.com", "Open GitHub.com"),
    ("Open redit.com", "Open reddit.com"), ("Open linkdin.com", "Open linkedin.com"),
    ("Open Spatifi and play some daft punk.", "Open Spotify and play some daft punk."),
    ("Play loafy beats on YouTube", "Play lofi beats on YouTube"), ("Play low-fee beats on YouTube.", "Play lofi beats on YouTube."),
])
def test_names_heard_wrong_are_put_right(heard, meant):
    assert tidy(heard).lower() == meant.lower()


@pytest.mark.parametrize("text", [
    "open github.com", "open example.com", "type we charge a low fee for this", "the fees are low", "go to amazon.com", "open notepad and type hello",
    "click get help", "open the hub"])
def test_other_words_are_left_alone(text):
    assert tidy(text).lower() == text


def test_a_misheard_address_never_opens_a_lookalike():
    assert "github.com" in reflex.compile(tidy("Opengethub.com")).steps[0].text.lower()


def test_other_languages_go_to_whisper():
    assert Ears("parakeet", "hi").name == "omnilingual" and Ears("parakeet").name == "parakeet" and Ears("base.en").name == "base.en"


def test_long_speech_is_cut_in_the_pauses_and_nothing_is_lost():
    audio = np.random.default_rng(0).normal(0, 0.1, 70 * parakeet.RATE).astype(np.float32)
    pause = slice(int(25 * parakeet.RATE), int(25.6 * parakeet.RATE))
    audio[pause] = 0
    parts = parakeet.pieces(audio)
    assert np.array_equal(np.concatenate(parts), audio) and max(map(len, parts)) <= 30 * parakeet.RATE
    assert pause.start <= len(parts[0]) <= pause.stop
    assert len(parakeet.pieces(audio[:16000])) == 1


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(parakeet, "HOME", tmp_path)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tar:
        for name in parakeet.PACKS["parakeet"].files:
            info = tarfile.TarInfo(f"{parakeet.PACKS['parakeet'].name}/{name}")
            info.size = 4
            tar.addfile(info, io.BytesIO(b"data"))
    body = buf.getvalue()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}/m", hashlib.sha256(body).hexdigest()
    s.shutdown()


def test_the_model_is_fetched_once_and_checked(server):
    url, right = server
    with pytest.raises(OSError):
        parakeet.fetch(url=url, sha256="0" * 64)
    assert not parakeet.here() and not list(parakeet.folder().parent.iterdir())  # nothing half-done stays
    parakeet.fetch(url=url, sha256=right)
    assert parakeet.here() and len(list(parakeet.folder().parent.iterdir())) == 1


def test_talking_during_the_download_says_so():
    ears = Ears()
    ears.fetching, take = 40, Take()
    take.chunks = [np.full(16000, 0.1, np.float32)]
    with pytest.raises(LookupError, match="40%"):
        ears.finish("", take)
