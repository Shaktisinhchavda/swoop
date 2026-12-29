"""Other PCs, other models, other languages: what is recommended, what is refused, and how a new model is tried out."""
import hashlib
import http.server
import json
import threading

import pytest
from conftest import el, snap

from swoop import config, fetching, machine, models, ollama, speech, trial
from swoop.config import Config
from swoop.machine import Machine
from swoop.models import Facts, Notes
from swoop.planner import ModelError, Planner, place, schema
from swoop.voice import Ears
from swoop.win.capture import Shot

NONE, SMALL, FOUR, EIGHT, BIG = (Machine("", 0, 8000, 4), Machine("a", 2000, 8000, 4), Machine("a", 3962, 15600, 16), Machine("a", 7900, 16000, 8),
                                 Machine("a", 24000, 64000, 16))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "HOME", tmp_path)
    return tmp_path


def test_this_pc_can_be_read():
    pc = machine.read()
    assert pc.ram > 1000 and pc.cores >= 1 and "GB of memory" in str(pc)
    assert all(name and size >= 0 for name, size in machine.cards())


def test_a_card_without_its_own_memory_does_not_count(monkeypatch):
    monkeypatch.setattr(machine, "cards", lambda: [("Built in", 485)])
    machine.read.cache_clear()
    try:
        assert machine.read().vram == 0 and "no graphics card" in str(machine.read())
        monkeypatch.setattr(machine, "cards", lambda: [("Built in", 485), ("Real", 7900)])
        machine.read.cache_clear()
        assert machine.read().card == "Real"
    finally:
        machine.read.cache_clear()


@pytest.mark.parametrize("pc, size", [(NONE, "2b"), (SMALL, "2b"), (FOUR, "4b"), (EIGHT, "4b"), (BIG, "4b")])
def test_the_model_fits_the_pc(pc, size):
    assert models.best(pc).name == f"qwen3-vl:{size}-instruct"


def test_which_installed_model_is_used():
    all_ = [b.name for b in models.BRAINS]
    assert models.pick(all_, "", FOUR) == "qwen3-vl:4b-instruct" and models.pick(all_, "", NONE) == "qwen3-vl:2b-instruct"
    assert models.pick(["qwen3-vl:8b-instruct"], "", FOUR) == "qwen3-vl:8b-instruct"  # too big, but there is nothing else
    assert models.pick(["other:1b"], "", FOUR) == ""  # never one it doesn't know, unasked
    assert models.pick(["other:1b"], "other:1b", FOUR) == "other:1b"
    assert models.pick(["other:latest"], "other", FOUR) == "other:latest"


@pytest.mark.parametrize("pc, language, name", [(FOUR, "en", "parakeet"), (FOUR, "de", "parakeet-v3"), (FOUR, "hi", "omnilingual"), (NONE, "ja", "small"), (FOUR, "ja", "turbo"),
                                                (FOUR, "", "turbo"), (Machine(ram=4000), "en", "base.en"), (Machine(ram=4000), "ta", "small"), (Machine(ram=4000), "de", "small")])
def test_the_recogniser_fits_the_pc_and_the_language(pc, language, name):
    assert speech.best(pc, language).name == name


def test_a_recogniser_that_does_not_know_the_language_is_not_used():
    assert speech.pick("parakeet", "hi", FOUR) == "omnilingual" and speech.pick("base.en", "fr", FOUR) == "parakeet-v3"
    assert speech.pick("small", "hi", FOUR) == "small" and speech.pick("medium", "hi", FOUR) == "medium"  # one from Whisper that isn't listed
    assert speech.pick("medium.en", "ur", FOUR) == "turbo" and speech.pick("large-v3-turbo", "en", FOUR) == "turbo"


def test_every_language_has_a_recogniser():
    for pc in (NONE, FOUR, Machine(ram=3500)):
        assert all(speech.best(pc, language).knows(language) for language in [*speech.LANGUAGES, ""])


@pytest.mark.parametrize("heard, language, text", [("कम करो।", "gu", "કમ કરો।"), ("ખोलો", "hi", "खोलो"), ("YouTube खोलो", "bn", "YouTube খোলো"),
                                                   ("कम करो", "fr", "कम करो"), ("volume down", "hi", "volume down")])
def test_indian_scripts_are_put_right(heard, language, text):
    assert speech.in_script(heard, language) == text


@pytest.mark.parametrize("typed, name", [("gemma4", "gemma4:latest"), (" gemma4:e4b ", "gemma4:e4b"), ("ollama run gemma4:e4b", "gemma4:e4b"),
                                         ("https://ollama.com/library/gemma4:e4b", "gemma4:e4b"), ("https://ollama.com/someone/theirs", "someone/theirs:latest"),
                                         ("https://huggingface.co/a/b-GGUF:Q4_K_M", "hf.co/a/b-GGUF:Q4_K_M"), ("", ""), ("two words", ""), ("a;b", "")])
def test_a_name_may_be_typed_in_many_ways(typed, name):
    assert ollama.name(typed) == name


class Api(http.server.BaseHTTPRequestHandler):
    tags, show, body, sent, cut = [], {}, b"", [], 0

    def do_GET(self):
        if self.path == "/api/tags":
            return self._send(json.dumps({"models": Api.tags}).encode())
        start = int(self.headers["Range"][6:-1]) if self.headers["Range"] else 0
        Api.sent.append(start)
        rest = Api.body[start:]
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(rest)))
        self.end_headers()
        if Api.cut:  # the line drops
            rest, Api.cut = rest[:Api.cut], 0
        self.wfile.write(rest)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self._send(json.dumps(Api.show).encode())

    def _send(self, body):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Api.sent, Api.cut = [], 0
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_models_in_the_cloud_do_not_exist(url):
    Api.tags = [{"name": "good:4b"}, {"name": "big:480b-cloud"}, {"name": "glm:cloud"}, {"name": "alias:latest", "remote_host": "https://ollama.com"}]
    assert ollama.installed(url) == ["good:4b"]
    with pytest.raises(OSError, match="not on this PC"):
        ollama.pull(url, "big:480b-cloud", lambda n: None)


def test_what_ollama_says_about_a_model(url):
    Api.tags, Api.show = [{"name": "a:latest", "size": 3 << 30, "digest": "d1"}], {"capabilities": ["completion", "vision"]}
    assert models.facts(url, "a") == Facts(3072, "d1", ("completion", "vision")) and models.facts(url, "a").sees
    assert models.facts("http://127.0.0.1:9", "a") == Facts()


def test_a_download_goes_on_where_the_line_dropped(url, tmp_path, monkeypatch):
    monkeypatch.setattr(fetching, "REST", 0.01)
    Api.body, Api.cut = bytes(range(256)) * 9000, 1_500_000
    seen = []
    fetching.download(url + "/x", tmp_path / "x", hashlib.sha256(Api.body).hexdigest(), seen.append)
    assert (tmp_path / "x").read_bytes() == Api.body and len(Api.sent) == 2 and Api.sent[1] > 0
    assert seen[-1] == len(Api.body) and [f.name for f in tmp_path.iterdir()] == ["x"]


def test_a_damaged_download_is_thrown_away(url, tmp_path):
    Api.body = b"wrong"
    with pytest.raises(OSError, match="damaged"):
        fetching.download(url + "/x", tmp_path / "x", "0" * 64)
    assert not list(tmp_path.iterdir())


def test_whisper_counts_only_when_all_of_it_is_here(home, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(home / "hub"))
    at = speech.folder("small")
    at.mkdir(parents=True)
    for f in speech.KNOWN["small"].files:
        (at / f).write_text("x")
    assert speech.where("small") is None
    (at / "model.bin").write_text("x")
    assert speech.where("small") == str(at)
    other = home / "hub/models--someone--faster-whisper-base/snapshots/1"
    other.mkdir(parents=True)
    for f in ("model.bin", *speech.KNOWN["base"].files):
        assert speech.where("base") is None
        (other / f).write_text("x")
    assert speech.where("base") == str(other)  # fetched by an earlier Swoop


def test_another_recogniser_takes_over_only_when_it_is_ready(monkeypatch):
    ears = Ears("parakeet")
    ears._model = old = object()
    monkeypatch.setattr(ears, "transcribe", lambda *a: "")

    def broken(name):
        assert ears._model is old  # it goes on listening meanwhile
        raise OSError("The download stopped.")
    monkeypatch.setattr(ears, "_make", broken)
    with pytest.raises(OSError):
        ears.change("small", "hi")
    assert ears._model is old and (ears.name, ears.language, ears.trouble, ears.fetching) == ("parakeet", "en", "The download stopped.", None)
    monkeypatch.setattr(ears, "_make", lambda name: name)
    ears.change("small", "hi")
    assert (ears._model, ears.name, ears.language, ears.trouble) == ("small", "small", "hi", "")


SHOT, SPOTS = trial.picture()


def written(spot, how):
    """The box as a model of that kind would write it."""
    l, t, r, b = spot
    if how == "pixels":
        return [l, t, r, b]
    l, r, t, b = l * 1000 // 1024, r * 1000 // 1024, t * 1000 // 576, b * 1000 // 576
    return [l, t, r, b] if how == "xy" else [t, l, b, r]


class Pretend(Planner):
    def __init__(self, how="xy", right=True, name="new:4b"):
        super().__init__(name)
        self.how, self.right, self.asked = how, right, 0

    def chat(self, messages, limit, fmt=None, stop=lambda: False, on_text=None, temperature=0):
        if limit == 1:
            return ""
        self.asked += 1
        if messages[-1].get("images"):
            what = next(w for w in SPOTS if w in messages[-1]["content"])
            return json.dumps({"bbox_2d": written(SPOTS[what], self.how)}) if self.how else "no"
        if self.right is None:
            raise ModelError("it broke")
        request = messages[-1]["content"].split("Request: ")[1].split("\n")[0]
        screen, _, name = next(s for s in trial.STEPS if s[1] == request)
        target = next(e.name for e in screen.elements if e.name.startswith(name) == self.right and e.role != "field")
        return json.dumps({"do": "click", "target": target})


@pytest.mark.parametrize("how", ["xy", "yx", "pixels", ""])
def test_the_trial_finds_out_how_a_model_writes_places(how):
    p = Pretend(how)
    found = trial.run(p, Facts(3000, "d", ("completion", "vision")))
    assert (found.right, found.tries, found.boxes, found.sees, found.digest) == (8, 8, how, True, "d") and p.notes is found
    if how:
        x, y = p.point("the blue triangle", SHOT)
        assert 560 <= x <= 700 and 320 <= y <= 440
    else:
        with pytest.raises(ModelError, match="by sight"):
            p.point("the blue triangle", SHOT)


def test_the_trial_of_a_model_without_eyes():
    p = Pretend()
    found = trial.run(p, Facts(3000, "d", ("completion",)))
    assert found.right == 8 and not found.sees and p.asked == 8  # it is shown no picture
    assert '"look"' not in json.dumps(schema({"OK": el("button", "OK")}, can_look=False)) and '"look"' in json.dumps(schema({"OK": el("button", "OK")}))
    sent = []
    p.chat = lambda messages, *a, **k: sent.extend(messages) or ""
    p.answer("what is this", snap("a", "A"), SHOT)
    assert not any("images" in m for m in sent)


def test_a_model_that_can_not_do_it():
    found = trial.run(Pretend(right=False), Facts(1, "d", ("completion",)))
    assert found.right == 0 and not found.usable and "Qwen3-VL 4B" in trial.verdict("new:4b", found, "Qwen3-VL 4B")
    broken = trial.run(Pretend(right=None), Facts(1, "d", ("completion",)))
    assert broken.tries == 2 and not broken.usable  # it doesn't go on for minutes


def test_a_slow_one_is_called_slow():
    assert "5 seconds" in trial.verdict("a", Notes(right=8, tries=8, step=5.0), "B") and trial.verdict("a", Notes(right=8, tries=8, step=0.3), "B") == "a is ready."


def test_tried_out_once(home, monkeypatch):
    said, ran = [], []
    monkeypatch.setattr(models, "facts", lambda url, name: Facts(9000, digest[0], ("completion", "vision")))
    monkeypatch.setattr(machine, "read", lambda: FOUR)

    def run(planner, facts, stop):
        ran.append(planner.model)
        planner.notes = Notes(boxes="yx", right=8, tries=8, step=0.4, digest=facts.digest)
        return planner.notes
    monkeypatch.setattr(trial, "run", run)
    digest = ["d1"]
    first = trial.planner(Config(), "new:9b", said.append)
    again = trial.planner(Config(), "new:9b", said.append)
    assert ran == ["new:9b"] and len(said) == 2 and first.notes == again.notes == models.notes("new:9b", "d1")
    assert first.layers is None  # more than the card holds
    digest[0] = "d2"  # a newer one by the same name
    trial.planner(Config(), "new:9b", said.append)
    assert len(ran) == 2
    trial.planner(Config(), "qwen3-vl:4b-instruct", said.append)
    assert len(ran) == 2  # known


def test_damaged_notes_do_no_harm(home):
    (home / "models.json").write_text("[1]")
    assert models.notes("new:4b") is None
    models.remember("new:4b", Notes(right=5, tries=8))
    assert models.notes("new:4b").right == 5


def test_a_box_that_covers_everything_is_no_answer():
    assert place([0, 0, 1000, 1000], "xy", SHOT) is None and place([10, 10, 5, 5], "xy", SHOT) is None
    assert Shot(SHOT.jpeg, (0, 0), (1, 1)).pixels == (1024, 576)


class Window:
    def __init__(self, did):
        self.did, self.models = did, None
        self.choose = lambda *a: did.append(("choose", *a))
        self.get_model = lambda: did.append("get model")
        self.get_speech = lambda: did.append("get speech")


@pytest.fixture
def app(monkeypatch):
    from types import SimpleNamespace

    from swoop.ui.app import App
    did = []
    monkeypatch.setattr(machine, "read", lambda: FOUR)
    monkeypatch.setattr(speech, "where", lambda name: "here" if name in ("parakeet", "small") else None)
    fake = SimpleNamespace(cfg=Config(), welcome=Window(did), _welcome=lambda: did.append("window"), _use_model=lambda n: did.append(("model", n)),
                           _use_ears=lambda n, l: did.append(("ears", n, l)))
    return lambda *a: (did.clear(), App._other_choice(fake, *a), list(did))[-1]


def test_what_is_here_is_used_at_once_and_the_rest_is_fetched_in_the_window(app):
    here = ["qwen3-vl:4b-instruct", "mine:7b"]
    assert app(here, "", "", "en") == []  # nothing was changed
    assert app(here, "mine:7b", "", "en") == [("model", "mine:7b")]
    assert app(here, "", "small", "hi") == [("ears", "small", "hi")]
    assert app(here, "gemma4:e4b", "", "en") == ["window", ("choose", "gemma4:e4b", "", "en"), "get model"]
    assert app(here, "", "", "de") == ["window", ("choose", "", "", "de"), "get speech"]
    assert app(here, "mine:7b", "", "hi") == ["window", ("choose", "mine:7b", "", "hi"), ("model", "mine:7b"), "get speech"]
