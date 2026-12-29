"""The first start: finding Ollama, getting a model, the window that does it, and starting with Windows."""
import http.server
import json
import os
import threading
import time
import winreg

import pytest
from PySide6.QtWidgets import QApplication

from swoop import machine, ollama, speech
from swoop.config import Config
from swoop.ui import pick, welcome
from swoop.win import startup


class Fake(http.server.BaseHTTPRequestHandler):
    models, lines, gate = [], [], None

    def _send(self, body: bytes):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(json.dumps({"models": [{"name": n} for n in Fake.models]}).encode())

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["model"]
        self._send(b"")
        for line in Fake.lines:
            self.wfile.write((json.dumps(line) + "\n").encode())
            self.wfile.flush()
            if Fake.gate and "total" in line:
                Fake.gate.wait(5)
        if Fake.lines and Fake.lines[-1].get("status") == "success":
            Fake.models = [asked]

    def log_message(self, *a):
        pass


@pytest.fixture
def url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Fake.models, Fake.gate = [], None
    Fake.lines = [{"status": "pulling manifest"}, {"digest": "a", "total": 100}, {"digest": "a", "total": 100, "completed": 50},
                  {"digest": "b", "total": 100, "completed": 50}, {"digest": "a", "total": 100, "completed": 100}, {"status": "success"}]
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def qt():
    return QApplication.instance() or QApplication(["swoop", "-platform", "offscreen"])


def until(qt, what, limit=8):
    end = time.monotonic() + limit
    while not what() and time.monotonic() < end:
        qt.processEvents()
        time.sleep(0.01)
    return what()


def test_models(url):
    assert ollama.installed(url) == []
    Fake.models = ["a:4b"]
    assert ollama.installed(url) == ["a:4b"]
    assert ollama.installed("http://127.0.0.1:9") is None


def test_pull_counts_all_parts(url):
    seen = []
    ollama.pull(url, "small", seen.append)
    assert seen == [0, 50, 50, 75, 100] and Fake.models == ["small"]


def test_pull_says_what_went_wrong(url):
    Fake.lines = [{"error": "no space left on device"}]
    with pytest.raises(OSError, match="no space"):
        ollama.pull(url, "x", lambda n: None)
    Fake.lines = [{"error": "pull model manifest: file does not exist"}]
    with pytest.raises(OSError, match="no model called x"):
        ollama.pull(url, "x", lambda n: None)
    Fake.lines = [{"digest": "a", "total": 100, "completed": 50}]  # the server went away
    with pytest.raises(OSError, match="before it was complete"):
        ollama.pull(url, "x", lambda n: None)
    with pytest.raises(OSError, match="stopped"):
        ollama.pull("http://127.0.0.1:9", "x", lambda n: None)


class FakeEars:
    """Speech recognition that is here."""

    def __init__(self):
        self.name, self.language, self.fetching, self.trouble, self.gone = "parakeet", "en", None, "", False

    def missing(self):
        return self.gone


@pytest.fixture
def window(qt, url, monkeypatch):
    monkeypatch.setattr(ollama, "program", lambda: None)
    monkeypatch.setattr(machine, "read", lambda: machine.Machine("A card", 4000, 16000, 8))
    monkeypatch.setattr(speech, "where", lambda name: "here" if name == "parakeet" else None)
    w = welcome.Welcome(Config(ollama=url), FakeEars())
    w.clock.setInterval(50)
    w.told_, w.asked_ = [], []
    w.model.connect(w.told_.append)
    w.speech.connect(lambda *a: w.asked_.append(a))
    yield w
    w.hide()
    until(qt, lambda: not w.asking)


def downloads(qt, window):
    window.show()
    return until(qt, lambda: window.brain.button.isVisible() and window.brain.button.text() == "Download")


def test_window_gets_the_model(qt, window):
    Fake.gate = threading.Event()
    assert downloads(qt, window)
    assert "3.3 GB" in window.brain.about.text() and "best for this PC" in window.brains.box.currentText()
    assert window.engine.mark.text() == "✓" and not window.engine.button.isVisible()
    window.brain.button.click()
    assert until(qt, lambda: window.brain.bar.isVisible()) and not window.brain.button.isVisible()
    assert not window.brains.isEnabled()  # no second one meanwhile
    Fake.gate.set()
    assert until(qt, lambda: window.told_)
    assert Fake.models == ["qwen3-vl:4b-instruct"] and window.brain.mark.text() == "✓" and window.close_.text() == "Start"
    until(qt, lambda: False, 0.3)
    assert window.told_ == [""]  # once, and as the best one


def test_another_model_from_the_list(qt, window):
    downloads(qt, window)
    window.brains.box.setCurrentIndex(window.brains.box.findData("qwen3-vl:2b-instruct"))
    assert "1.9 GB" in window.brain.about.text()
    window.brain.button.click()
    assert until(qt, lambda: window.told_ == ["qwen3-vl:2b-instruct"]) and Fake.models == ["qwen3-vl:2b-instruct"]


def test_any_model_by_its_name(qt, window):
    downloads(qt, window)
    window.brains.box.setCurrentIndex(window.brains.box.findData(pick.OTHER))
    assert window.brains.other.isVisible() and not window.brain.button.isVisible()
    window.brains.other.setText("ollama run gemma4:e4b")
    assert "gemma4:e4b" in window.brain.about.text()
    window.brain.button.click()
    assert until(qt, lambda: window.told_ == ["gemma4:e4b"])
    assert window.brains.value() == "gemma4:e4b" and window.brain.mark.text() == "✓" and not window.brains.other.isVisible()


def test_a_model_that_is_here_already(qt, window):
    Fake.models, Fake.lines = ["mine:7b"], [{"error": "this must not be fetched"}]
    downloads(qt, window)
    assert not window.told_  # Swoop doesn't take one it doesn't know by itself
    window.brains.box.setCurrentIndex(window.brains.box.findData("mine:7b"))
    assert window.brain.button.text() == "Use it"
    window.brain.button.click()
    assert window.told_ == ["mine:7b"] and window.brain.mark.text() == "✓"


def test_closing_it_does_not_lose_the_download(qt, window):
    Fake.gate = threading.Event()
    downloads(qt, window)
    window.brain.button.click()
    window.close()
    Fake.gate.set()
    assert until(qt, lambda: window.told_) and not window.isVisible()


def test_a_failed_download_can_be_tried_again(qt, window):
    good, Fake.lines = Fake.lines, [{"error": "no space left on device"}]
    downloads(qt, window)
    window.brain.button.click()
    assert until(qt, lambda: "no space" in window.brain.about.text())
    Fake.lines = good
    window.brain.button.click()
    assert until(qt, lambda: window.told_)


def test_without_ollama_it_sends_you_to_its_page(qt, window, monkeypatch):
    opened = []
    monkeypatch.setattr(welcome.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))
    window.cfg.ollama = "http://127.0.0.1:9"
    window.show()
    until(qt, lambda: not window.asking)
    assert window.engine.button.text() == "Get Ollama" and not window.brain.button.isVisible()
    window.engine.button.click()
    assert opened == [ollama.PAGE]


def test_the_language_decides_what_listens(qt, window):
    window.show()
    assert window.ear.mark.text() == "✓"
    window.hearing.language.setCurrentIndex(window.hearing.language.findData("hi"))
    offered = [window.hearing.box.itemData(i) for i in range(window.hearing.box.count())]
    assert "parakeet" not in offered and "turbo" in offered and "Omnilingual" in window.hearing.box.currentText()
    assert window.ear.button.text() == "Download" and "279 MB" in window.ear.about.text()
    window.ear.button.click()
    assert window.asked_ == [("", "hi")]
    window.ears.fetching = 40
    window._show_ear()
    assert "40%" in window.ear.about.text() and not window.hearing.isEnabled()
    window.ears.fetching, window.ears.trouble = None, "The download stopped."
    window._show_ear()
    assert "stopped" in window.ear.about.text() and window.ear.button.text() == "Try again"


def test_start_with_windows(monkeypatch):
    name = f"Swoop test {os.getpid()}"
    try:
        assert not startup.on(name)
        startup.put(True, name)
        assert startup.on(name)
        startup.put(False, name)
        assert not startup.on(name)
    finally:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, name)
            except FileNotFoundError:
                pass


def test_the_packed_app_starts_itself(monkeypatch):
    monkeypatch.setattr(startup.sys, "frozen", True, raising=False)
    monkeypatch.setattr(startup.sys, "executable", r"C:\Apps\Swoop\Swoop.exe")
    assert startup.command() == r'"C:\Apps\Swoop\Swoop.exe"'


def test_an_open_list_is_left_alone(qt, window):
    downloads(qt, window)
    window.brains.offer(["a:1b"], "gone:7b")
    filled = []
    window.brains.box.model().rowsInserted.connect(lambda *a: filled.append(1))
    window.brains.offer(["a:1b"])
    assert not filled and window.brains.value() == "gone:7b" and "not on this PC" in window.brains.box.currentText()
    window.brains.offer(["a:1b", "b:1b"])
    assert filled and window.brains.value() == "gone:7b"
