"""Rush Hour (id 24): three screens against the clock, each with an Extratime that is a must.

Section 1 gives one kick with a Switch and coasts under a wall and over a column,
section 2 drops through a shaft with a Pull toward a line that slopes down,
section 3 drops through a floor with a Swirl that a Pull holds back. The grids here are thin; tools/check_level_design.py flies the full ones.
"""

from dataclasses import replace

import pytest

from tools import check_level_design as check
from vector_drift import config
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_24_SECTION_1, _LEVEL_24_SECTION_2, _LEVEL_24_SECTION_3
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome


def _screen(section):
    """A section as a level of its own."""
    return LevelSpec(id=24, name="Rush Hour", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles, pickups=section.pickups,
                     holes=section.holes)


SECTIONS = [_screen(_LEVEL_24_SECTION_1), _screen(_LEVEL_24_SECTION_2), _screen(_LEVEL_24_SECTION_3)]
FORMULAS = [("1.5(-(x + 5) + abs(x + 5))", "5(-2 - y)"), ("1.5", "4(-3 - 0.5x - y)"),
            ("-1.5(y - 2)", "1.5(x - 1) + 5(2 - y)")]
BLOCKS = [[Block("pull", {"axis": "y"}, {"c": -2.0, "m": 0.0, "k": 5.0}),
           Block("switch", {"target": "fx", "var": "x", "side": "below"}, {"c": -5.0, "k": 1.5})],
          [Block("push", {}, {"fx": 1.5, "fy": 0.0}),
           Block("pull", {"axis": "y"}, {"c": -3.0, "m": -0.5, "k": 4.0})],
          [Block("swirl", {"direction": "ccw"}, {"a": 1.0, "b": 2.0, "sx": 1.5, "sy": 1.5}),
           Block("pull", {"axis": "y"}, {"c": 2.0, "m": 0.0, "k": 5.0})]]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- criterion 1: the reference answers ---------------------------------------------------
@EACH
def test_the_blocks_of_the_reference_answer_write_its_formula(k):
    assert check.compose(BLOCKS[k]) == FORMULAS[k]


@EACH
def test_the_reference_answer_takes_the_extratime_and_arrives(k):
    flight = check.fly(SECTIONS[k], *FORMULAS[k])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["extratime"]
    assert flight.time > SECTIONS[k].time_limit             # it would have been too late


def test_the_reference_answer_of_section_one_coasts_after_the_kick():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    path = list(flight.trail)
    steps = {round(b[0] - a[0], 9) for a, b in zip(path, path[1:-1]) if a[0] > -5}
    assert len(steps) == 1                                  # no push to the right any more


def test_the_reference_answer_of_section_two_goes_over_the_wall_then_far_down():
    path = list(check.fly(SECTIONS[1], *FORMULAS[1]).trail)
    assert max(y for _x, y in path) > 5 and min(y for _x, y in path) < -6


def test_the_reference_answer_of_section_three_comes_to_the_planet_from_below():
    path = list(check.fly(SECTIONS[2], *FORMULAS[2]).trail)
    assert max(y for _x, y in path) > 6 and path[-1][1] > path[-30][1]      # over the wall; rising
    assert min(y for x, y in path if x > 1) < -2


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: the Extratime -------------------------------------------------------------------
def _without(k):
    return replace(SECTIONS[k], pickups=())


@EACH
def test_the_extratime_fills_the_only_way(k):
    (pickup,) = SECTIONS[k].pickups
    assert pickup.kind == "extratime"
    assert not check.open_way(SECTIONS[k])          # no flight gets home without touching it
    assert check.open_way(_without(k))              # it is a gap, not a wall: only the clock needs it


@EACH
def test_no_answer_tried_arrives_without_the_extratime(k):
    bare = _without(k)
    answers = check.random_answers(1000, sizes=(2, 2)) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(bare, answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 5       # the set does hold answers
    _size, found = check.single_blocks(bare, every=32)
    assert found == []


@EACH
def test_the_limit_is_too_short_for_the_same_path_at_full_strength(k):
    # A field n times as strong flies the same path sqrt(n) times as fast; n is set by the
    # first slider that reaches its end.
    ends = {"k": 10.0, "sx": 10.0, "sy": 10.0, "fx": 10.0, "fy": 10.0}
    n = min(ends[name] / abs(value) for block in BLOCKS[k] for name, value in block.params.items()
            if name in ends and value)
    assert check.fly(SECTIONS[k], *FORMULAS[k]).time / n ** 0.5 > SECTIONS[k].time_limit


@EACH
def test_the_extratime_is_not_on_a_straight_way(k):
    (sx, sy), (px, py) = SECTIONS[k].start, SECTIONS[k].pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        for dx, dy in ((side, 0.0), (0.0, side)):
            fx, fy = px + dx - sx, py + dy - sy
            assert check.fly(SECTIONS[k], str(fx), str(fy)).pickup_events == []


# --- criteria 4 and 6: simpler answers and random ones ------------------------------------------------------
@EACH
def test_one_block_of_a_thin_grid_does_not_arrive(k):
    size, found = check.single_blocks(SECTIONS[k], every=32)
    assert size > 3000 and found == []


@EACH
def test_random_answers_hardly_ever_arrive(k):
    found = check.answers_that_arrive(SECTIONS[k], check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- criteria 5 and 7: small changes, spare time ----------------------------------------------------------------
@EACH
def test_half_of_the_neighbours_of_the_reference_answer_arrive(k):
    near = [check.arrives(SECTIONS[k], blocks) for blocks in check.neighbours(BLOCKS[k])]
    assert 2 * sum(near) >= len(near) >= 10


@EACH
def test_the_reference_answer_has_a_second_to_spare(k):
    flight = check.fly(SECTIONS[k], *FORMULAS[k])
    limit = flight.max_steps * config.DT                    # with the 3 s of the Extratime
    assert limit == pytest.approx(SECTIONS[k].time_limit + 3.0, abs=0.01)
    assert flight.time <= limit - check.SPARE_SECONDS
