"""The pill, the microphone and the keys, without a screen, a microphone or a keyboard."""
import json
import os
import threading
import time

import numpy as np
import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from swoop import config, journal, skills, voice
from swoop.ui import bar as bars
from swoop.win import api
from swoop.win.eye import Eye
from swoop.win.watch import Keys


class Stream:
    broken, made = False, 0

    def __init__(self, *a, callback=None, **k):
        Stream.made += 1
        self.n, self.heard, self.on = Stream.made, callback, True

    def start(self):
        if Stream.broken:
            raise RuntimeError("no such device")
        threading.Thread(target=self._feed, daemon=True).start()

    def _feed(self):
        while self.on:
            self.heard(np.full((480, 1), self.n / 10, np.float32), 480, None, None)
            time.sleep(0.03)

    def stop(self):
        time.sleep(0.08)
        self.on = False

    abort = stop

    def close(self):
        self.on = False


@pytest.fixture
def ears(monkeypatch):
    import sounddevice as sd
    monkeypatch.setattr(sd, "InputStream", Stream)
    monkeypatch.setattr(sd, "_terminate", lambda: None)
    monkeypatch.setattr(sd, "_initialize", lambda: None)
    Stream.broken, Stream.made = False, 0
    e = voice.Ears()
    e._model, e.load = object(), lambda: None
    e.transcribe = lambda audio, hints="": f"{len(audio) / 16000:.1f} s of {sorted({round(float(x) * 10) for x in audio})}"
    yield e
    e.drop()


@pytest.mark.parametrize("gap", [0.0, 0.05, 0.14, 0.17, 0.3])
def test_pressing_again_loses_nothing(ears, gap):
    ears.start()
    time.sleep(0.5)
    take, said = ears.detach(), []
    t = threading.Thread(target=lambda: said.append(ears.finish("", take)))
    t.start()
    time.sleep(gap)
    ears.start()
    time.sleep(0.5)
    t.join()
    assert said[0].endswith("of [1]") and not said[0].startswith("0.0")
    assert ears.finish().endswith("of [2]") and not ears._running


def test_a_broken_microphone_says_so_each_time(ears):
    Stream.broken = True
    for _ in range(3):
        with pytest.raises(RuntimeError):
            ears.start()
    assert ears.detach() is None and ears.finish() == ""
    Stream.broken = False
    ears.start()
    assert ears._take


def keys(log):
    return Keys("right ctrl", lambda on: log.append(("talk", on)), lambda: log.append("tap"), lambda: None, lambda down: log.append(("touch", down)))


def test_a_key_that_is_let_go_unseen(monkeypatch):
    log, held = [], [True]
    k = keys(log)
    monkeypatch.setattr(k, "_is_down", lambda: held[0])
    k.handle(0xA3, True, time.monotonic())
    time.sleep(0.9)
    assert log == [("touch", True), ("talk", True)]  # it is held, however long
    held[0] = False
    time.sleep(0.9)
    assert log[-1] == ("talk", False) and not k.talking


def test_a_window_that_hangs_says_nothing_about_the_next():
    eye = Eye.__new__(Eye)
    eye._init = lambda: None
    eye._lock, eye._deaf = threading.Lock(), {}
    eye._start()
    out = {}

    def ask(name, fn):
        try:
            out[name] = eye._run(fn, timeout=0.5)
        except TimeoutError:
            out[name] = "hangs"
    let_go = threading.Event()
    a = threading.Thread(target=ask, args=("bad", lambda: let_go.wait(5)))
    b = threading.Thread(target=ask, args=("good", lambda: "read"))
    a.start()
    time.sleep(0.05)
    b.start()
    a.join()
    b.join()
    let_go.set()
    assert out == {"bad": "hangs", "good": "read"}


# -- the pill ------------------------------------------------------------------

@pytest.fixture
def bar(monkeypatch):
    app = QApplication.instance() or QApplication(["swoop", "-platform", "offscreen"])  # not through the environment: the desktop tests would inherit it
    front = [api.Window(1111, "A page", "brave", 42, "Chrome", (0, 0, 800, 600))]
    monkeypatch.setattr(api, "foreground", lambda: front[0])
    monkeypatch.setattr(api, "is_full", lambda hwnd: False)
    monkeypatch.setattr(api, "hide_from_capture", lambda hwnd: True)
    given = []
    monkeypatch.setattr(api, "activate", lambda hwnd, timeout=1.0: given.append(hwnd) or True)
    b = bars.Bar()
    b.show()
    b.now = front
    b.given = given

    def run(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.004)
    b.run = run
    run(0.1)
    yield b
    b.clock.stop()
    b.hide()
    b.deleteLater()


def key(b, k, text="", repeat=False):
    b.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier, text, repeat))


def test_a_click_on_the_line_means_the_window_before(bar):
    bar.now[0] = api.Window(int(bar.winId()), "Swoop", "pythonw", os.getpid(), "Qt", (0, 0, 9, 9))
    bar.type()
    assert bar.previous == 1111
    bar.now[0] = api.Window(5, "", "explorer", 43, "Shell_TrayWnd", (0, 0, 9, 9))  # the tray
    bar.rest()
    bar.type()
    assert bar.previous == 1111


def test_no_letter_is_lost_while_it_opens(bar):
    bar.type()
    for c in "hel":
        key(bar, Qt.Key.Key_A, c)
    bar.run(0.7)
    assert bar.input.isVisible() and bar.input.text() == "hel"


def test_a_stray_y_is_no_yes(bar):
    said = []
    bar.answered.connect(said.append)
    bar.ask("Delete the file?")
    key(bar, Qt.Key.Key_Y, "y")
    assert not said
    bar.asked_at -= 1
    key(bar, Qt.Key.Key_Y, "y", repeat=True)
    assert not said
    key(bar, Qt.Key.Key_Y, "y")
    assert said == [True]


def test_alt_f4_does_not_lose_it(bar):
    bar.close()
    assert bar.isVisible()
    bar.hide()
    bar.say("Hello", True)
    assert bar.isVisible()


def test_focus_goes_back(bar, monkeypatch):
    monkeypatch.setattr(bar, "isActiveWindow", lambda: True)
    bar.type()
    bar.given.clear()
    bar._send()  # Enter with nothing written
    assert bar.mode == "idle" and bar.given == [1111]
    bar.tap()
    bar.tap()
    assert bar.mode == "idle"


def test_it_closes_when_they_go_on_elsewhere(bar, monkeypatch):
    monkeypatch.setattr(bar, "isActiveWindow", lambda: False)
    bar.type()
    bar.changed -= 1
    bar.changeEvent(QEvent(QEvent.Type.ActivationChange))
    assert bar.mode == "idle"
    bar.type()
    bar.changed -= 1
    bar.input.setText("half a sen")
    bar.changeEvent(QEvent(QEvent.Type.ActivationChange))
    assert bar.mode == "typing"


def test_few_frames_when_nothing_moves(bar):
    bar.type()
    bar.blink_at = time.monotonic() + 60
    bar.run(1.6)
    assert bar.clock.interval() > 16


def test_back_on_the_screen(bar):
    home = bar.anchor.toPoint()
    bar.anchor.setX(99999)
    bar.moved = True
    bar.settle()
    assert bar.anchor.toPoint() == home


# -- files ---------------------------------------------------------------------

def test_a_broken_title_does_not_stop_a_run(tmp_path):
    j = journal.Journal(tmp_path / "j.jsonl")
    j.write("asked", window="Party \ud83c")
    j.write("ended", ok=True)
    assert [r["what"] for r in j.read()] == ["asked", "ended"]


def test_the_log_shows_whole_requests(tmp_path):
    j = journal.Journal(tmp_path / "j.jsonl")
    for i in range(5):
        j.write("asked", text=str(i))
        j.write("did", text="x")
    assert [r["text"] for r in j.requests(2)] == ["3", "x", "4", "x"]


def test_files_somebody_edited(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path)
    (tmp_path / "config.json").write_text("[]", "utf-8")
    assert config.Config.load() == config.Config()
    (tmp_path / "config.json").write_text(json.dumps({"talk_key": "f9"}), "utf-8-sig")
    assert config.Config.load().talk_key == "f9"
    (tmp_path / "skills.json").write_text("[]", "utf-8")
    assert skills.Skills(tmp_path / "skills.json").items == []


@pytest.mark.parametrize("question, said, answered", [("Press “Send”?", "Yes.", True), ("Press “Send”?", "Yes, please.", True), ("Press “Send”?", "No.", False),
                                                      ("Press “Send”?", "Hmm.", None), ("Delete it? This can’t be undone.", "Yes.", None),
                                                      ("Delete it? This can’t be undone.", "No.", False)])
def test_the_question_hears_the_answer(question, said, answered):
    """The recogniser writes "Yes." with its full stop, and that used to be thrown away as filler."""
    from types import SimpleNamespace

    from swoop.ui.app import App

    got = []
    fake = SimpleNamespace(bridge=SimpleNamespace(waiting=True), bar=SimpleNamespace(caption=question), _answer=got.append)
    App._said(fake, said)
    assert got == ([] if answered is None else [answered])
