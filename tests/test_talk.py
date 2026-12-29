"""Follow-ups, chains, other windows, and never saying "done" without a reason."""

import json

import pytest
from conftest import FakePlanner, el, snap

from swoop import ground, reflex, talk
from swoop.journal import Journal, readable
from swoop.planner import ModelError, describe, facts, labels, obvious, reachable, schema, stray
from swoop.reflex import Step
from swoop.skills import Skills
from swoop.win import api


def youtube(*more, title="YouTube - Microsoft Edge"):
    return snap("msedge", title, el("field", "Search"), el("link", "Home"), *more)


WRONG = "Mix - American Authors - Best Day Of My Life"


@pytest.mark.parametrize("text", ["not rohan bhatra, rohan mehta", "no i meant miles davis", "open that one", "play it on spotify instead", "do it for the other file",
                                  "what about mumbai", "tell her i will be late", "open the newest file there", "now blue ones", "send that to priya"])
def test_follow_ups_are_noticed(text):
    assert talk.points_back(text)


@pytest.mark.parametrize("text", ["open spotify", "open the video that is best of rohan", "scroll down", "email asha that I'll be late", "read this page", "close this window"])
def test_plain_requests_are_not_follow_ups(text):
    assert not talk.points_back(text)


def test_a_correction_changes_the_last_request(make):
    """Real run: "not rohan bhatra" was taken as a new request, searched for, and learned."""
    planner = FakePlanner((Step("click", target="Home"), "Home"), (Step("done", "Opened."), None), (Step("done", "Playing."), None))
    planner.meaning = {"not rohan bhatra, rohan mehta": "look through the clips of rohan mehta"}
    a = make(youtube(), youtube(el("button", "Pause")), youtube(el("button", "Pause")), planner=planner)
    a.run("look through the clips of rohan bhatra")
    a.run("not rohan bhatra, rohan mehta")
    assert planner.resolved[0][1] == ['"look through the clips of rohan bhatra"']
    assert planner.asked[-1][0] == "look through the clips of rohan mehta"
    assert "rohan bhatra" in planner.earlier and a.talk.last.request == "look through the clips of rohan mehta"


def test_a_correction_forgets_what_was_learned(make):
    one, two = snap("spotify", "Spotify", el("button", "Shuffle off")), snap("spotify", "Spotify", el("button", "Shuffle on"))
    a = make(one, two, planner=FakePlanner((Step("click", target="Shuffle off"), "Shuffle off"), (Step("done", "Shuffling."), None)))
    a.run("mix up my songs")
    assert len(a.skills.items) == 1
    assert "meant" in a.run("no") and not a.skills.items


def test_no_and_then_what_was_meant(make):
    planner = FakePlanner((Step("done", "Playing."), None), (Step("done", "Playing."), None))
    planner.meaning = {"no, miles davis": "put on miles davis"}
    a = make(snap("spotify", "Spotify", el("button", "Pause")), planner=planner)
    a.run("put on daft punk")
    a.run("no")
    a.run("miles davis")
    assert planner.asked[-1][0] == "put on miles davis"


def test_without_history_nothing_is_resolved(make):
    planner = FakePlanner((Step("done", "Playing."), None))
    make(youtube(), planner=planner).run("play it")
    assert not planner.resolved


def test_a_chain_is_done_one_part_at_a_time(make):
    s = snap("spotify", "Spotify", el("button", "Shuffle"))
    planner = FakePlanner((Step("done", "Music is on."), None))
    a = make(s, planner=planner)
    a.run("open spotify, put on something calm and set the volume to 40 percent")
    assert [r for r, _, _ in planner.asked] == ["put on something calm"]
    assert [t for t, _ in a.events.steps] == ["opened spotify", "volume set 40"]


def test_a_later_part_knows_the_earlier_ones(make):
    planner = FakePlanner((Step("done", "It is open."), None), (Step("done", "Replied."), None))
    planner.meaning = {"reply to it": "reply to the mail from asha"}
    make(snap("olk", "Mail", el("button", "Reply")), planner=planner).run("find the mail from asha and send a reply to it")
    assert planner.resolved[0][1] == ['"find the mail from asha"']


def test_a_message_is_not_cut_in_two():
    assert reflex.parts("text mom saying come home and open the door") == ["text mom saying come home and open the door"]
    assert reflex.parts("text mom saying come home, then open spotify") == ["text mom saying come home", "open spotify"]
    assert reflex.parts("open notepad and type hello and save it") == ["open notepad", "type hello", "save it"]


def test_keep_going_takes_up_what_is_left(make):
    planner = FakePlanner(*[(Step("click", target="Home"), "Home")] * 7)
    a = make(snap("a", "A", el("tab", "Home")), planner=planner)
    assert "circles" in a.run("do the thing and press enter")
    assert a.talk.last.left == ["do the thing", "press enter"]
    planner.choices = [(Step("done", "The thing is there."), None)]
    a.run("keep going")
    assert a.hands.log[-1] == ("press", "enter") and not a.talk.last.left


def test_again_repeats_the_last_request(make):
    a = make(snap("a", "A", el("tab", "Home")))
    a.run("press enter")
    a.run("do it again")
    assert a.hands.log == [("press", "enter")] * 2


def test_a_choice_does_not_end_the_chain(make):
    a = make(snap("olk", "Mail", el("button", "Reply"), el("button", "Reply")))
    a.run("click reply and press enter")
    a.run("two")
    assert [x[0] for x in a.hands.log] == ["click", "press"]


# -- "done" --------------------------------------------------------------------


def test_done_is_checked_and_not_believed(make):
    one, two = youtube(), youtube(el("button", "Pause"), title="Best of Rohan - YouTube - Edge")
    planner = FakePlanner((Step("done", "Done."), None), (Step("click", target="Home"), "Home"), (Step("done", "It is playing."), None))
    planner.verdicts = [(False, "", "nothing is playing yet"), (True, "a video", "")]
    a = make(one, two, planner=planner)
    assert a.run("put the clips on") == "It is playing."
    assert "nothing is playing yet" in planner.asked[1][2] and planner.could_finish == [True, False, True]


def test_an_unfinished_job_says_what_is_missing_and_is_not_learned(make):
    planner = FakePlanner((Step("click", target="Home"), "Home"), *[(Step("done", "Done."), None)] * 3)
    planner.verdicts = [(False, "", "press Save")] * 3
    a = make(youtube(), youtube(el("link", "Shorts")), planner=planner)
    assert a.run("store my changes") == "Clicked Home. Still missing: press Save."
    assert a.events.finished == [(False, "Clicked Home. Still missing: press Save.")] and not a.skills.items


@pytest.mark.parametrize("text", ["Done.", "All done!", "The task is completed.", "Okay.", "It's done.", ""])
def test_never_just_says_done(make, text):
    a = make(youtube(), youtube(el("link", "Shorts")), planner=FakePlanner((Step("click", target="Home"), "Home"), (Step("done", text or "Done"), None)))
    assert a.run("bring me to the start") == "Clicked Home."


def test_one_video_among_many_is_not_a_habit(make):
    a = make(youtube(el("link", WRONG)), youtube(el("button", "Pause")), planner=FakePlanner((Step("click", target=WRONG), WRONG), (Step("done", "Playing."), None)))
    a.run("put on whatever fits")
    assert not a.skills.items


def test_skills_from_before_the_check_are_set_aside(tmp_path):
    path = tmp_path / "skills.json"
    path.write_text(json.dumps({"skills": [{"request": "{0} not rohan bhatra", "app": "msedge", "steps": []}], "routines": {"movie time": "open netflix"}}), "utf-8")
    sk = Skills(path)
    assert not sk.items and sk.routine("movie time") and "bhatra" in (tmp_path / "skills.old.json").read_text("utf-8")
    assert sk.learn("rohan mehta not rohan bhatra", "msedge", [Step("type", "rohan mehta", target="Search")]) is None


# -- what is on the screen, and what is not --------------------------------------


def test_a_lookalike_is_not_what_was_asked_for():
    link = el("link", WRONG)
    assert stray("open the video that is best of rohan mehta", link)
    assert not stray("open the video that is best of rohan mehta", el("link", "Best of Rohan Mehta 14 minutes"))
    assert not stray("open the video that is best of rohan mehta", el("button", "Skip this long ad"))
    assert not stray("play some music", link) and not stray("turn on shuffle", link)


def test_a_named_video_that_is_not_there_is_searched_for():
    choice = obvious(youtube(el("link", WRONG)), "open the video that is best of rohan mehta", [])
    assert (choice.step.do, choice.step.text, choice.element.name) == ("type", "best of rohan mehta", "Search")


def test_the_second_video_is_the_second_video():
    page = youtube(el("link", "Lofi hip hop radio beats to relax"), el("link", "Lofi hip hop radio"), el("link", "Lofi Girl"), el("link", "Jazz lofi mix for the night"))
    step = reflex.one("open the second video")
    assert ground.find(step.target, page.elements).element.name == "Jazz lofi mix for the night"


def test_the_first_video_is_on_the_page_and_not_in_the_browser():
    """Real run: "the first video" was "Manage favorites now", in Edge's own toolbar."""
    page = youtube(el("link", "Manage favorites now"), el("link", "What is lofi and why"), el("link", "Lofi beats to study 2 hours, 3 minutes"))
    assert ground.find("first video", page.elements).element.name.startswith("Lofi beats")
    page = youtube(el("link", "Manage favorites now"), el("link", "The best of everything"))
    assert ground.find("first result", page.elements, page=(0, 115, 800, 600)).element.name == "The best of everything"


def test_among_videos_the_second_one_is_a_video():
    """Real run: "the second one" was the channel's card above the videos."""
    page = youtube(el("link", "Lo-Fi Beats @WRLDMusic 7.44K subscribers"), *(el("link", f"{n} by Someone 3 minutes, 4 seconds") for n in ("Rain", "Snow", "Fog")))
    assert ground.find("second one", page.elements).element.name.startswith("Snow")


def test_the_second_one_stays_the_second_one(make):
    planner = FakePlanner()
    a = make(youtube(el("link", "Mozart for a rainy day"), el("link", "Beethoven for a rainy night")), planner=planner)
    a.run("press enter")
    assert a.run("open the second one") == "Clicked Beethoven for a rainy night." and not planner.resolved


def test_suggestions_are_not_the_new_page(make):
    """Real run: it went on while the results were still loading."""
    start = youtube()
    drop = youtube(*(el("item", f"mozart {x}") for x in "abcdefgh"))
    there = youtube(el("link", "The Best of Mozart"), title="mozart - YouTube - Microsoft Edge")
    looks = [drop, drop, drop, there, there]
    a = make(start)
    a.eye.look = lambda *_, **__: looks.pop(0) if len(looks) > 1 else looks[0]
    assert a.settle(start, 5, new_page=True) is there


def test_the_next_command_waits_for_the_page(make, monkeypatch):
    """Real run: "go back", then "open the second one" clicked on the page it was leaving."""
    old = youtube(el("link", "Old one here"), el("link", "Old two here"), title="A video - YouTube - Edge")
    new = youtube(el("link", "New one here"), el("link", "New two here"), title="Results - YouTube - Edge")
    a = make(old, planner=FakePlanner())
    monkeypatch.setattr("swoop.agent.api.foreground", lambda: old.window)
    a.hands.press = lambda keys: None
    a.run("go back")
    looks = [old, old, new, new, new]
    a.eye.look = lambda *_, **__: looks.pop(0) if len(looks) > 1 else looks[0]
    assert a.run("open the second one") == "Clicked New two here."


def test_going_to_another_window_yourself_stops_it(monkeypatch):
    from swoop.win import watch
    monkeypatch.setattr(watch.api, "cursor", lambda: (5, 5))
    t = watch.Takeover()
    assert not t.taken()
    monkeypatch.setattr(watch.person, "switched", t.since + 1)
    assert t.taken()


def test_opening_the_right_thing_is_the_end_of_it(make):
    """Real run: the video was open, and the model pressed Enter once more."""
    name = "The Best of Mozart 1 hour, 56 minutes"
    planner = FakePlanner((Step("click", target=name), name))
    a = make(youtube(el("link", name)), youtube(el("button", "Pause"), title="The Best of Mozart - YouTube - Edge"), planner=planner)
    assert a.run("open the clip that is best of mozart") == f"Clicked {name}." and len(planner.asked) == 1


def test_plain_facts():
    assert "Something is playing now" in facts(youtube(el("button", "Pause (k)")))
    assert "The text is not saved" in facts(snap("notepad", "*hello - Notepad", el("field", "Text editor")))


OTHERS = [api.Window(8, "Inbox - Outlook", "olk", 43, "", (0, 0, 9, 9)), api.Window(9, "Budget.xlsx - Excel", "excel", 44, "", (0, 0, 9, 9))]


def test_the_model_knows_the_other_windows():
    s = youtube()
    s.others = OTHERS
    assert '"Inbox - Outlook"' in describe(s, labels(s.elements))
    assert '"switch"' in json.dumps(schema(labels(s.elements), windows=["Inbox - Outlook"]))


def test_only_windows_the_request_is_about_are_offered():
    """Real run: stuck on a search, the model went through the person's other windows."""
    s = youtube()
    s.others = OTHERS
    assert reachable(s, "open the video that is best of mozart") == []
    assert reachable(s, "copy the total from the budget") == ["Budget.xlsx - Excel"]
    assert reachable(s, "check outlook for the invoice") == ["Inbox - Outlook"]
    assert len(reachable(s, "go to the other window")) == 2


def test_search_for_uses_the_search_box_that_is_there(make):
    a = make(youtube(), youtube(el("link", "Lofi hip hop radio")))
    assert a.run("search for lofi beats") == 'Searched "lofi beats" in Search.' and not a.apps.opened
    b = make(snap("notepad", "Notepad", el("tab", "Home")))
    b.run("search for lofi beats")
    assert b.apps.opened == ["https://www.google.com/search?q=lofi+beats"]


def test_the_same_search_is_not_repeated_forever(make):
    search, home = (Step("type", "mozart", target="Search"), "Search"), (Step("click", target="Home"), "Home")
    planner = FakePlanner(search, home, search, home, search, home)
    a = make(*[youtube(), youtube(el("link", "Shorts"))] * 9, planner=planner)
    assert "circles" in a.run("bring up the clips") and len(planner.asked) <= 5


def test_stopping_while_the_model_answers_is_a_stop(make):
    planner = FakePlanner()

    def cut_off(*a, **k):
        agent.stop()
        raise ModelError("The model’s answer was cut off.")
    planner.next = cut_off
    agent = make(youtube(), planner=planner)
    assert agent.run("bring up the clips") == "Stopped."


def test_switching_prefers_a_window_that_is_open(make, monkeypatch):
    a = make(youtube())
    monkeypatch.setattr("swoop.agent.api.windows", lambda: OTHERS)
    assert a.run("switch to the budget window") == "Switched to Budget.xlsx - Excel." and not a.apps.opened


def test_a_question_about_another_window_reads_that_one(make):
    planner = FakePlanner()
    seen = []
    planner.answer_from_text = lambda request, s, stop: seen.append(s.title) or "Lunch is at one."
    a = make(youtube(), planner=planner)
    a.eye.others, a.eye.behind = OTHERS, snap("olk", "Inbox - Outlook", el("button", "Reply"))
    assert a.run("when is lunch in outlook") == "Lunch is at one." and seen == ["Inbox - Outlook"]


# -- safety and the log ----------------------------------------------------------


def test_only_the_person_can_say_delete(make):
    """A model filled in "delete" for "do that": so it asks, though a spoken "click delete" would not."""
    planner = FakePlanner()
    planner.meaning = {"the other one instead": "click delete"}
    a = make(snap("a", "A", el("button", "Delete"), el("button", "Keep")), planner=planner, yes=False)
    a.run("click keep")
    assert a.run("the other one instead") == "Okay, I didn’t." and a.events.asked == ["Press “Delete”?"]


def test_made_up_words_are_not_used():
    assert talk.faithful("play blues on spotify", "no, blues", '"play jazz on spotify"')
    assert not talk.faithful("delete the holiday photos from drive", "no, blues", '"play jazz on spotify"')


def test_the_journal_tells_the_story(make, tmp_path):
    a = make(snap("a", "A", el("tab", "Home")))
    a.journal = Journal(tmp_path / "log.jsonl")
    a.run("click home")
    rows = a.journal.read()
    assert [r["what"] for r in rows] == ["asked", "did", "ended"] and "clicked Home" in readable(rows)


def test_a_full_journal_starts_afresh(tmp_path):
    j = Journal(tmp_path / "log.jsonl")
    j.LIMIT = 500
    for _ in range(20):
        j.write("did", text="x" * 50)
    assert j.path.stat().st_size < 700 and (tmp_path / "log.old.jsonl").exists()
