"""tutorial.toml's [blocks_lesson], "Field Blocks": its format, its checks and its flights.

Every page has been flown with the game's physics: the page's own values
miss, the reference solution reaches the planet. If a map or a value changes,
these tests say which page no longer works that way.
"""

import copy

import pytest

from vector_drift.data_models import SHIPS
from vector_drift.field_blocks import (BLOCK_OPTIONS, BLOCK_PARAMS, OPERATORS, Block, compose,
                                       with_operator)
from vector_drift.physics import Flight, Outcome
from vector_drift.tutorial import TutorialFormatError, force_field, parse_tutorial, tutorial

from tests.test_lesson_data import _data as _vector_lesson_data

SHIP = SHIPS["ship01"]

PAGE = {"kind": "block", "id": "swirl", "title": "Swirl", "text": "Turns.", "goal": "Reach it.",
        "map": {"start": [-7, 0], "target": [-2.5, -3.7]},
        "fixed": [{"kind": "push", "params": {"fx": 3, "fy": 0}}],
        "block": {"kind": "swirl", "options": {"direction": "ccw"},
                  "params": {"a": 0, "b": 0, "sx": 1, "sy": 1}},
        "editable": ["a", "b", "direction"],
        "solution": {"a": -4, "b": 2.4, "direction": "cw"}}


def _data(**changes):
    data = _vector_lesson_data()
    page = copy.deepcopy(PAGE)
    page.update(changes)
    data["blocks_lesson"] = {"title": "Field Blocks", "page": [page]}
    return data


def _page(**changes):
    (page,) = parse_tutorial(_data(**changes)).blocks_lesson.pages
    return page


# --- format ---------------------------------------------------------------------------------
def test_every_field_is_read():
    lesson = parse_tutorial(_data()).blocks_lesson
    assert lesson.title == "Field Blocks"
    (page,) = lesson.pages
    assert (page.kind, page.id, page.title, page.text, page.goal) == (
        "block", "swirl", "Swirl", "Turns.", "Reach it.")
    assert page.map.start == (-7.0, 0.0) and page.map.target == (-2.5, -3.7)
    assert page.map.target_radius == 1.0 and page.map.time_limit == 10.0     # the defaults
    assert page.fixed == (Block("push", params={"fx": 3, "fy": 0}),)
    assert page.block == Block("swirl", params={"a": 0, "b": 0})
    assert page.editable == ("a", "b", "direction")
    assert page.solution == Block("swirl", options={"direction": "cw"}, params={"a": -4, "b": 2.4})


def test_fixed_may_be_empty_or_left_out():
    assert _page(fixed=[]).fixed == ()
    data = _data()
    del data["blocks_lesson"]["page"][0]["fixed"]
    assert parse_tutorial(data).blocks_lesson.pages[0].fixed == ()


def test_the_solution_keeps_what_it_does_not_name():
    page = _page(solution={"a": -4})
    assert page.solution == Block("swirl", params={"a": -4, "b": 0})


def test_a_block_may_combine_with_an_operator():
    page = _page(block={"kind": "swirl", "op": "*"}, editable=["op", "a"])
    assert page.block.op == "*"
    assert page.editable == ("op", "a")


def test_the_solution_keeps_the_operator():
    page = _page(block={"kind": "swirl", "op": "*"}, solution={"a": -4})
    assert page.solution.op == "*"


def test_the_solution_may_change_an_editable_operator():
    page = _page(block={"kind": "swirl", "op": "*"}, editable=["op", "a"],
                 solution={"op": "/", "a": -4})
    assert page.solution.op == "/"


def test_a_tutorial_without_the_blocks_lesson_still_loads():
    assert parse_tutorial(_vector_lesson_data()).blocks_lesson is None


@pytest.mark.parametrize("changes, where, message", [
    ({"kind": "read"}, "page 1", "'kind' must be one of ['block']"),
    ({"title": ""}, "page 1", "'title' is missing or empty"),
    ({"id": ""}, "page 1", "'id' is missing or empty"),
    ({"id": "   "}, "page 1", "'id' is missing or empty"),
    ({"id": 3}, "page 1", "'id' must be a string"),
    ({"goal": ""}, "page 1", "'goal' is missing or empty"),
    ({"text": 3}, "page 1", "'text' must be a string"),
    ({"map": {"start": [0, 0], "target": [1, 1], "speed": 2}}, "page 1 map", "unknown keys ['speed']"),
    ({"extra": 1}, "page 1", "unknown keys ['extra']"),
    ({"block": {"kind": "magnet"}}, "page 1 block", "unknown block kind 'magnet'"),
    ({"block": {"kind": "swirl", "options": {"direction": "up"}}}, "page 1 block", "'up' is not one of"),
    ({"block": "swirl"}, "page 1 block", "must be a table"),
    ({"fixed": [{"kind": "push", "params": {"fz": 1}}]}, "page 1 fixed 1", "has no param 'fz'"),
    ({"fixed": {"kind": "push"}}, "page 1", "'fixed' must be a list"),
    ({"editable": ["a", "k"]}, "page 1 editable", "'k' is not a parameter or option of swirl"),
    ({"editable": ["a", "a"]}, "page 1 editable", "'a' is listed twice"),
    ({"editable": []}, "page 1 editable", "needs at least one name"),
    ({"editable": "a"}, "page 1 editable", "must be a list of names"),
    ({"solution": {"q": 1}}, "page 1 solution", "'q' is not a parameter or option of swirl"),
    ({"solution": {"a": 11}}, "page 1 solution", "a = 11 is outside [-10, 10]"),
    ({"solution": {"a": 0.25}}, "page 1 solution", "a = 0.25 is not on the step grid (step 0.1)"),
    ({"solution": {"a": "left"}}, "page 1 solution", "a must be a number"),
    ({"solution": {"direction": "up"}}, "page 1 solution", "direction must be one of ['ccw', 'cw']"),
    ({"solution": {"op": "^"}}, "page 1 solution", "op must be one of ['+', '-', '*', '/']"),
    ({"fixed": [], "editable": ["op", "a"]}, "page 1 editable", "'op' needs a fixed block"),
    ({"fixed": [], "solution": {"op": "*"}}, "page 1 solution", "'op' needs a fixed block"),
    ({"solution": []}, "page 1 solution", "must be a table"),
])
def test_a_malformed_page_says_which_page_and_field(changes, where, message):
    with pytest.raises(TutorialFormatError) as err:
        parse_tutorial(_data(**changes))
    text = str(err.value)
    assert text.startswith(f"tutorial.toml blocks_lesson {where}:"), text
    assert message in text, text


@pytest.mark.parametrize("key", ["kind", "id", "title", "text", "goal", "map", "block", "editable", "solution"])
def test_a_page_needs_every_field_but_fixed(key):
    data = _data()
    del data["blocks_lesson"]["page"][0][key]
    with pytest.raises(TutorialFormatError, match="blocks_lesson page 1"):
        parse_tutorial(data)


def test_two_pages_cannot_share_an_id():
    data = _data()
    page = copy.deepcopy(data["blocks_lesson"]["page"][0])
    page["title"] = "Another"
    data["blocks_lesson"]["page"].append(page)
    with pytest.raises(TutorialFormatError) as err:
        parse_tutorial(data)
    assert str(err.value) == ("tutorial.toml blocks_lesson page 2: id 'swirl' is already used "
                              "by page 1")


def test_the_lesson_needs_a_title_and_pages():
    data = _data()
    data["blocks_lesson"]["page"] = []
    with pytest.raises(TutorialFormatError, match="needs at least one page"):
        parse_tutorial(data)
    data = _data()
    del data["blocks_lesson"]["title"]
    with pytest.raises(TutorialFormatError, match="'title' is missing"):
        parse_tutorial(data)


# --- the shipped lesson ---------------------------------------------------------------------
LESSON = tutorial().blocks_lesson
PAGES = LESSON.pages
IDS = [f"page-{n}" for n in range(1, len(PAGES) + 1)]


def test_the_shipped_lesson_has_eight_block_pages():
    assert LESSON.title == "Field Blocks"
    assert len(PAGES) == 8 and {p.kind for p in PAGES} == {"block"}
    assert [p.id for p in PAGES] == ["push", "pull", "adding", "swirl", "stretch", "ramp", "switch",
                                   "operator"]
    assert [p.block.kind for p in PAGES] == ["push", "pull", "pull", "swirl", "swirl", "ramp", "switch",
                                           "ramp"]
    assert [p.title for p in PAGES] == [
        "Push: the same force everywhere", "Pull: toward a line", "Adding blocks",
        "Swirl: around a center", "Stretching a swirl", "Ramp: grows with position",
        "Switch: one side only", "Operators: multiply two blocks"]


def test_the_shipped_pages_are_as_specified():
    push, pull, adding, swirl, stretch, ramp, switch, operator = PAGES
    assert push.editable == ("fx", "fy") and push.fixed == ()
    # The first page points to the Builder on the game screen.
    # Only the levels and the daily challenge have it, not custom or community levels.
    assert push.text.endswith(" In the levels and the daily challenge, the Blocks tab above the "
                              "editor lets you build a field from these blocks.")
    assert pull.block == Block("pull", options={"axis": "x"}, params={"c": -3, "m": 0, "k": 1})
    assert pull.editable == ("c", "k")
    assert adding.fixed == (Block("push", params={"fx": 3, "fy": 0}),)
    assert adding.block == Block("pull", options={"axis": "y"}, params={"c": 0, "m": 0, "k": 2})
    assert adding.editable == ("c", "m")
    assert swirl.editable == ("a", "b", "direction")
    assert stretch.block == Block("swirl", params={"a": -6, "b": 0})
    assert stretch.editable == ("sx", "sy") and len(stretch.map.obstacles) == 14
    rocks = sorted(o.center for o in stretch.map.obstacles)
    assert rocks[0] == (-5.5, -4.5) and rocks[-1] == (4.1, 4.5)
    assert {o.radius for o in stretch.map.obstacles} == {0.8}
    assert ramp.fixed == (Block("push", params={"fx": 0, "fy": 2}),)
    assert ramp.block == Block("ramp", options={"target": "fx", "var": "y"})
    assert switch.block == Block("switch", options={"target": "fy", "var": "x", "side": "above"})
    assert switch.fixed == (Block("push", params={"fx": 3, "fy": 0}),)
    assert operator.fixed == (
        Block("push", params={"fx": 2, "fy": 0}),
        Block("pull", options={"axis": "y"}, params={"c": 0, "m": 0, "k": 1}))
    assert operator.block == Block("ramp", options={"target": "fy", "var": "x"},
                                   params={"c": -6, "k": 0.5})
    assert operator.editable == ("op",)
    assert operator.solution.op == "*"
    for page in PAGES:
        assert page.map.target_radius == 1.0 and page.map.time_limit == 10.0


def _fly(page, block):
    """The page's map flown with its fixed blocks and ``block``, as the page flies it."""
    fx, fy = compose(list(page.fixed) + [block])
    flight = Flight(force_field((fx, fy)), SHIP, page.map.level(page.title))
    while flight.running:
        flight.step()
    return flight.outcome


@pytest.mark.parametrize("page", PAGES, ids=IDS)
def test_the_page_values_miss(page):
    assert _fly(page, page.block) is not Outcome.REACHED


@pytest.mark.parametrize("page", PAGES, ids=IDS)
def test_the_reference_solution_reaches_the_planet(page):
    assert _fly(page, page.solution) is Outcome.REACHED


@pytest.mark.parametrize("op", OPERATORS)
def test_only_multiplying_reaches_the_planet_on_the_operators_page(op):
    (page,) = [p for p in PAGES if p.id == "operator"]
    reached = _fly(page, with_operator(page.block, op)) is Outcome.REACHED
    assert reached is (op == "*")


@pytest.mark.parametrize("page", PAGES, ids=IDS)
def test_the_solution_only_changes_what_the_page_lets_the_player_change(page):
    assert page.solution.kind == page.block.kind
    changed = {name for name in BLOCK_PARAMS[page.block.kind]
               if page.solution.params[name] != page.block.params[name]}
    changed |= {name for name in BLOCK_OPTIONS[page.block.kind]
                if page.solution.options[name] != page.block.options[name]}
    if page.solution.op != page.block.op:
        changed.add("op")
    assert changed and changed <= set(page.editable)
