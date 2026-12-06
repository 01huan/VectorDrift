"""tutorial.toml's [lesson], "What is a vector field?": its format, its texts and its flights."""

import copy
import math
import re

import pytest

from vector_drift import config
from vector_drift.data_models import SHIPS
from vector_drift.expr_registry import CONSTANTS, FUNCTIONS
from vector_drift.physics import Flight, Outcome
from vector_drift.tutorial import TutorialFormatError, force_field, parse_tutorial, tutorial

# --- format ---------------------------------------------------------------------------------
BASICS = {"step": [{"kind": "card", "title": "t", "text": "x", "button": "ok",
                    "map": {"start": [0, 0]}}]}
GUIDE = {"category": [{"name": "c", "item": [
    {"name": "i", "icon": "rock", "part": [{"text": "x", "force": ["1", "0"], "cap": 1.0,
                                            "start": [0, 0]}]}]}]}
LESSON = {"title": "Lesson", "page": [
    {"kind": "read", "title": "One", "text": "a\nb", "force": ["-x", "0"]},
    {"kind": "examples", "title": "Two", "text": "c", "example": [
        {"label": "F", "force": ["5", "0"], "start": [-7, 0], "cap": 3.0, "text": "why"}]},
    {"kind": "try", "title": "Three", "text": "d", "force": ["-x", "-y"],
     "map": {"start": [-7, 0], "time_limit": 20}},
]}
READ, EXAMPLES, TRY = 0, 1, 2


def _data():
    return {"basics": copy.deepcopy(BASICS), "guide": copy.deepcopy(GUIDE),
            "lesson": copy.deepcopy(LESSON)}


def test_every_field_is_read():
    lesson = parse_tutorial(_data()).lesson
    assert lesson.title == "Lesson"
    assert [p.kind for p in lesson.pages] == ["read", "examples", "try"]
    read, examples, page3 = lesson.pages
    assert (read.title, read.text, read.force) == ("One", "a\nb", ("-x", "0"))
    assert (examples.title, examples.text) == ("Two", "c")
    example, = examples.examples
    assert example.label == "F" and example.part.force == ("5", "0")
    assert example.part.cap == 3.0 and example.part.text == "why"
    assert example.part.map.start == (-7.0, 0.0) and not example.part.map.has_target
    assert (page3.title, page3.text, page3.force) == ("Three", "d", ("-x", "-y"))
    assert page3.map.start == (-7.0, 0.0) and page3.map.time_limit == 20.0
    assert not page3.map.has_target


def test_an_example_never_times_out_before_its_cap():
    data = _data()
    data["lesson"]["page"][EXAMPLES]["example"][0]["cap"] = 30.0
    part = parse_tutorial(data).lesson.pages[EXAMPLES].examples[0].part
    assert part.map.time_limit >= part.cap


@pytest.mark.parametrize("page, key", [
    (READ, "kind"), (READ, "title"), (READ, "text"), (READ, "force"),
    (EXAMPLES, "title"), (EXAMPLES, "text"), (EXAMPLES, "example"),
    (TRY, "title"), (TRY, "text"), (TRY, "force"), (TRY, "map"),
])
def test_a_missing_page_field_is_reported(page, key):
    data = _data()
    del data["lesson"]["page"][page][key]
    with pytest.raises(TutorialFormatError, match=f"lesson page {page + 1}"):
        parse_tutorial(data)


@pytest.mark.parametrize("key", ["label", "force", "start", "cap", "text"])
def test_a_missing_example_field_is_reported(key):
    data = _data()
    del data["lesson"]["page"][EXAMPLES]["example"][0][key]
    with pytest.raises(TutorialFormatError, match="lesson page 2 example 1"):
        parse_tutorial(data)


@pytest.mark.parametrize("key", ["start", "time_limit"])
def test_a_missing_try_map_field_is_reported(key):
    data = _data()
    del data["lesson"]["page"][TRY]["map"][key]
    with pytest.raises(TutorialFormatError, match="lesson page 3 map"):
        parse_tutorial(data)


@pytest.mark.parametrize("page, key, value", [
    (READ, "kind", "quiz"), (READ, "title", 1), (READ, "text", ["a"]), (READ, "force", "-x"),
    (READ, "force", ["1 +", "0"]), (READ, "extra", 1), (EXAMPLES, "example", "F"),
    (EXAMPLES, "example", [1]), (TRY, "map", [0, 0]), (TRY, "force", ["-x"]),
])
def test_a_wrong_page_field_is_reported(page, key, value):
    data = _data()
    data["lesson"]["page"][page][key] = value
    with pytest.raises(TutorialFormatError, match=f"lesson page {page + 1}"):
        parse_tutorial(data)


@pytest.mark.parametrize("key, value", [
    ("label", 5), ("force", ["5", 0]), ("start", [1]), ("cap", "3"), ("cap", -1.0), ("text", 2),
    ("target", [0, 0]),
])
def test_a_wrong_example_field_is_reported(key, value):
    data = _data()
    data["lesson"]["page"][EXAMPLES]["example"][0][key] = value
    with pytest.raises(TutorialFormatError, match="lesson page 2 example 1"):
        parse_tutorial(data)


@pytest.mark.parametrize("lesson, message", [
    ("text", "lesson"), ({"page": LESSON["page"]}, "'title'"), ({"title": "t"}, "at least one page"),
    ({"title": "t", "page": "x"}, "'page'"), ({"title": "t", "page": [3]}, "lesson page 1"),
    ({"title": "t", "page": LESSON["page"], "more": 1}, "unknown keys"),
])
def test_a_wrong_lesson_is_reported(lesson, message):
    with pytest.raises(TutorialFormatError, match=message):
        parse_tutorial({**_data(), "lesson": lesson})


# --- the lesson in tutorial.toml ------------------------------------------------------------
SHIP = SHIPS["ship01"]


def page(n):
    return tutorial().lesson.pages[n - 1]


def test_the_lesson_is_required():
    data = _data()
    del data["lesson"]
    with pytest.raises(TutorialFormatError, match="lesson"):
        parse_tutorial(data)


def test_the_lesson_has_three_pages_in_order():
    lesson = tutorial().lesson
    assert lesson.title == "What is a vector field?"
    assert [p.kind for p in lesson.pages] == ["read", "examples", "try"]
    assert [p.title for p in lesson.pages] == [
        "A force at every point", "Different rules, different fields", "Try it yourself"]


def test_page_1():
    assert page(1).force == ("-x", "0")
    assert page(1).text == (
        "Fx and Fy are not one force. They are a rule, like a function: give it a point (x, y), "
        "and it gives back the force at that point.\n"
        "Move the mouse over the map to see the force at any point. Here the rule is Fx = -x, Fy = 0.\n"
        "Your ship has a mass of 1 kg, so a force of 1 N gives it 1 m/s² of acceleration.")


def test_page_2():
    assert page(2).text == ("Each rule puts different arrows in different places. "
                            "The ship always follows the arrows.")
    assert [(e.label, e.part.force, e.part.map.start, e.part.cap, e.part.text)
            for e in page(2).examples] == [
        ("F = (5, 0)", ("5", "0"), (-7.0, 0.0), 3.0,
         "The same arrow everywhere: a constant force. This is the field from Basics."),
        ("F = (-x, 0)", ("-x", "0"), (-6.0, 2.0), 7.0,
         "Pulls toward the line x = 0, harder the farther away. The ship swings back and forth."),
        ("F = (-y, x)", ("-y", "x"), (1.0, 0.0), 5.0,
         "Always pushes sideways, turning the ship around (0, 0). It never pulls inward, so the ship "
         "curves around the center while drifting outward."),
    ]


def test_page_3():
    assert page(3).force == ("-x", "-y")
    assert page(3).map.start == (-7.0, 0.0) and page(3).map.time_limit == 20.0
    assert page(3).text == (
        "Type any rule for Fx and Fy. The arrows change as you type. Press Play to watch the ship fly. "
        "There is no planet here.\n"
        "You can use: x and y, numbers, + - * / ^ and brackets, pi and e, and the functions sin, cos, "
        "tan, cot, sec, csc, arcsin, arccos, arctan, sinh, cosh, tanh, exp, log, ln, log10, sqrt, abs, floor, ceil, min, max.")


def test_page_3_lists_exactly_the_functions_and_constants_the_game_knows():
    """Adding or removing a function in expr_registry means changing this page's text."""
    listed = re.search(r"brackets, (?P<constants>[^.]+?), and the functions (?P<functions>[^.]+)\.",
                       page(3).text)
    constants = re.split(r", | and ", listed["constants"])
    functions = listed["functions"].split(", ")
    assert sorted(constants) == sorted(CONSTANTS)
    assert sorted(functions) == sorted(FUNCTIONS)


# --- page 2's examples, flown ---------------------------------------------------------------
def fly(example):
    """Fly ``example`` with the game's own engine and step up to its cap: (flight, points)."""
    part = example.part
    flight = Flight(force_field(part.force), SHIP, part.map.level())
    assert flight.dt == config.DT
    points = [(flight.x, flight.y)]
    while flight.running and flight.steps < round(part.cap / flight.dt):
        flight.step()
        points.append((flight.x, flight.y))
    return flight, points


def test_the_constant_force_leaves_through_the_right_edge():
    flight, _points = fly(page(2).examples[0])
    assert flight.outcome is Outcome.OUT_OF_BOUNDS and flight.time < 3.0
    assert flight.x > config.WORLD_HALF_W and flight.y == pytest.approx(0.0)


def test_the_pull_toward_x_0_swings_back_and_forth_on_the_map():
    flight, points = fly(page(2).examples[1])
    assert flight.running and flight.time == pytest.approx(7.0)
    assert all(abs(x) <= config.WORLD_HALF_W and abs(y) <= config.WORLD_HALF_H for x, y in points)
    assert any(a[0] < 0 <= b[0] or b[0] < 0 <= a[0] for a, b in zip(points, points[1:]))


def test_the_sideways_push_turns_the_ship_around_the_center():
    flight, points = fly(page(2).examples[2])
    turned = 0.0
    for a, b in zip(points, points[1:]):
        turned += math.remainder(math.atan2(b[1], b[0]) - math.atan2(a[1], a[0]), math.tau)
    assert turned >= 0.3 * math.tau
    assert flight.outcome is Outcome.OUT_OF_BOUNDS or flight.time == pytest.approx(5.0)
    assert math.hypot(*points[-1]) > math.hypot(*points[0])     # drifting outward
