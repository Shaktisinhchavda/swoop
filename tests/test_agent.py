from conftest import FakePlanner, el, snap

from swoop.reflex import Step


def test_reflexes_never_call_the_model(make):
    planner = FakePlanner()
    a = make(snap("notepad", "Notepad", el("button", "Bold", invokable=True)), planner=planner)
    assert a.run("open notepad and type hello") == 'Opened notepad, then wrote "hello".'
    assert a.apps.opened == ["notepad"] and a.hands.log == [("type", "hello")] and not planner.asked


def test_presses_without_the_mouse_when_it_can(make):
    a = make(snap("notepad", "Notepad", el("button", "Bold", invokable=True), el("tab", "Home")))
    a.run("click bold")
    assert a.eye.invoked == ["Bold"] and not a.hands.log
    a.run("click home")
    assert a.hands.log[0][0] == "click"


def test_twins_get_numbers_and_a_number_picks(make):
    a = make(snap("olk", "Mail", el("button", "Reply"), el("button", "Reply")))
    assert "Which number" in a.run("click reply")
    assert len(a.events.marked) == 2
    a.run("two")
    assert a.hands.log == [("click", 110, 72, "left", 1)] and a.events.marked == []


def test_what_reflexes_miss_goes_to_the_model(make):
    one = snap("notepad", "Notepad", el("menuitem", "File"))
    two = snap("notepad", "Notepad", el("menuitem", "Save as"))
    planner = FakePlanner((Step("click", target="File"), "File"), (Step("done", "Saved."), None))
    a = make(one, two, planner=planner)
    assert a.run("click the thing for exporting") == "Saved."
    assert planner.asked[0][0] == "click the thing for exporting" or planner.asked[0][0] == "click thing for exporting"
    assert planner.asked[1][1] == ["clicked File"]


def test_a_risky_step_from_the_model_waits_for_yes(make):
    s = snap("olk", "Mail", el("button", "Send"))
    a = make(s, planner=FakePlanner((Step("click", target="Send"), "Send")), yes=False)
    assert a.run("tidy up my inbox") == "Okay, I didn’t."
    assert a.events.asked == ["Press “Send”?"] and not a.hands.log


def test_the_second_time_needs_no_model(make):
    one, two = snap("spotify", "Spotify", el("button", "Shuffle off")), snap("spotify", "Spotify", el("button", "Shuffle on"))
    planner = FakePlanner((Step("click", target="Shuffle off"), "Shuffle off"), (Step("done", "Shuffling."), None))
    a = make(one, two, planner=planner)
    a.run("mix up my songs")
    assert len(planner.asked) == 2
    a.eye.screens = [one, two]
    assert a.run("mix up my songs") == "Clicked Shuffle off."
    assert len(planner.asked) == 2 and a.events.steps[-1] == ("clicked Shuffle off", "memory")


def test_never_types_into_a_password_field(make):
    a = make(snap("brave", "Sign in"))
    a.eye.password = True
    assert "password" in a.run("type hunter2") and not a.hands.log


def test_search_boxes_get_enter(make):
    a = make(snap("spotify", "Spotify", el("field", "Search")))
    a.run("type miles davis in the search box")
    assert a.hands.log[-2:] == [("type", "miles davis"), ("press", "enter")]


def test_going_in_circles_ends(make):
    s = snap("a", "A", el("tab", "Home"))
    a = make(s, planner=FakePlanner(*[(Step("click", target="Home"), "Home")] * 6))
    assert "circles" in a.run("do the thing")


def test_stop_lands_before_the_next_action(make):
    a = make(snap("a", "A", el("tab", "Home")))
    a._stop.set()
    a._stop.clear = lambda: None  # Esc came right after the request
    assert a.run("click home") == "Stopped." and not a.hands.log


def test_dry_run_touches_nothing(make):
    a = make(snap("a", "A", el("tab", "Home")), dry_run=True)
    a.run("click home and press enter")
    assert not a.hands.log and [t for t, _ in a.events.steps] == ["clicked Home", "pressed enter"]


def test_questions_get_an_answer(make):
    a = make(snap("a", "A", el("tab", "Home")), planner=FakePlanner())
    assert a.run("what does this page say") == "an answer"


def test_going_back_and_forth_is_noticed(make):
    """Real run: Trigonometry, Scientific notation, Trigonometry, ... until the steps ran out."""
    one, two = snap("calc", "Calc", el("tab", "Trig")), snap("calc", "Calc", el("tab", "Notation"))
    planner = FakePlanner(*[(Step("click", target="Trig"), "Trig"), (Step("click", target="Notation"), "Notation")] * 7)
    a = make(*[one, two] * 7, planner=planner)
    assert "circles" in a.run("do the thing")
    assert planner.avoided and "did not help" in planner.asked[-1][2] and len(planner.asked) < 9


def test_nothing_is_pressed_in_a_window_that_was_not_looked_at(make, monkeypatch):
    a = make(snap("notepad", "Notepad", el("tab", "Home")))
    a.eye.at_front = 99
    monkeypatch.setattr("swoop.agent.api.foreground", lambda: None)
    assert "Another window" in a.run("click home") and not a.hands.log


def test_typing_stops_when_another_window_comes(make):
    a = make(snap("notepad", "Notepad"))

    def interrupted(text, stop):
        a.eye.at_front = 99
        return 3 if stop() else len(text)
    a.hands.type_text = interrupted
    assert "stopped" in a.run("type hello there world")


def test_talking_over_a_run_starts_the_new_one(make):
    import threading
    import time
    a = make(snap("a", "A", el("tab", "Home")))
    first = threading.Thread(target=a.run, args=("wait 20 seconds",))
    first.start()
    time.sleep(0.2)
    assert "still working" in a.run("click home")
    a.stop()
    assert a.run("click home") == "Clicked Home."
    first.join(2)
    assert not first.is_alive() and a.hands.log


def test_the_words_on_screen_come_before_a_picture(make):
    planner = FakePlanner()
    planner.quick = "It shows 360."
    a = make(snap("calc", "Calc", el("tab", "Home"), texts=["Display is 360"]), planner=planner)
    assert a.run("what number is there") == "It shows 360."
