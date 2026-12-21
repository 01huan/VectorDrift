"""Second Wind (id 28, between Change of Course and Rush Hour): a Switch's kick without a clock, then an Extratime that the clock needs.

The sections live in module constants until both are done. The grids here are
thin; tools/check_level_design.py flies the full ones (see docs/level-design-notes.md).
"""

import math
from dataclasses import replace

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_28_SECTION_1 as S1
from vector_drift.data_levels import _LEVEL_28_SECTION_2 as S2
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer
from vector_drift.physics import Outcome

SECTION_1 = LevelSpec(id=28, name="Second Wind", ship_id="ship01", start=S1.start, target_center=S1.target_center,
                      target_radius=S1.target_radius, time_limit=S1.time_limit, obstacles=S1.obstacles,
                      pickups=S1.pickups, holes=S1.holes)
FORMULA_1 = ("-(x + 6) + abs(x + 6)", "-3y")
BLOCKS_1 = [Block("switch", {"target": "fx", "var": "x", "side": "below"}, {"c": -6.0, "k": 1.0}),
            Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 3.0})]

SECTION_2 = LevelSpec(id=28, name="Second Wind", ship_id="ship01", start=S2.start, target_center=S2.target_center,
                      target_radius=S2.target_radius, time_limit=S2.time_limit, obstacles=S2.obstacles,
                      pickups=S2.pickups, holes=S2.holes)
FORMULA_2 = ("1.5", "8(-0.2x - y)")
BLOCKS_2 = [Block("push", {}, {"fx": 1.5, "fy": 0.0}),
            Block("pull", {"axis": "y"}, {"c": 0.0, "m": -0.2, "k": 8.0})]


def pickup_time(level, formula):
    """When the flight first touches the level's Extratime, and the flight."""
    flight = check.fly(level, *formula)
    path = list(flight.trail)
    step = flight.time / (len(path) - 1)
    (px, py), reach = level.pickups[0].center, level.pickups[0].radius + 0.2
    return next(i * step for i, (x, y) in enumerate(path) if math.hypot(x - px, y - py) <= reach), flight


# --- section 1, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_one_write_its_formula():
    assert check.compose(BLOCKS_1) == FORMULA_1


def test_the_reference_answer_of_section_one_arrives_without_a_bounce():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0 and flight.pickup_events == []


def test_section_one_coasts_after_the_kick_over_the_pillar_and_under_the_column():
    flight = check.fly(SECTION_1, *FORMULA_1)
    path = list(flight.trail)
    step = flight.time / (len(path) - 1)
    after = [i for i, (x, _) in enumerate(path) if x > -5.9]
    speeds = [(path[i + 1][0] - path[i][0]) / step for i in after[:-1]]
    assert max(speeds) - min(speeds) < 0.01                      # one kick, then a steady speed
    top = max(range(len(path)), key=lambda i: path[i][1])
    bottom = min(range(top, len(path)), key=lambda i: path[i][1])
    assert path[top][1] > 3.5 and -4.5 < path[top][0] < -2.5      # over the pillar
    assert path[bottom][1] < -3.5 and 2 < path[bottom][0] < 4     # under the column


# --- section 1, criteria 2 and 3: constant forces, two blocks without a Switch --------------------
def test_no_constant_force_arrives_in_section_one():
    assert check.arrivals(SECTION_1, check.constant_pushes()) == []


def test_section_one_has_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(SECTION_1) is None


def test_hardly_any_two_blocks_without_a_switch_arrive_in_section_one():
    # The full 20,000 of --without switch: two, F = (1.75(4y - x), 8.4(1 + 0.15x - y))
    # after 3 bounces and F = (4.1, -5.65(y + 0.6) + 9.4) after 2.
    answers = check.answers_without("switch", 2000)
    assert all(block.kind != "switch" for answer in answers for block in answer)
    assert check.answers_that_arrive(SECTION_1, answers) == []


# --- section 1, criteria 4 to 8 ------------------------------------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_one():
    # The full grid (13,267,701): none.
    size, found = check.single_blocks(SECTION_1, every=32)
    assert size > 3000 and found == []


def test_random_answers_hardly_ever_arrive_in_section_one():
    found = check.answers_that_arrive(SECTION_1, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


def test_half_of_the_neighbours_of_section_one_arrive():
    near = [check.arrives(SECTION_1, blocks) for blocks in check.neighbours(BLOCKS_1)]
    assert len(near) == 10 and 2 * sum(near) >= len(near)


def test_the_reference_answer_of_section_one_has_no_clock_to_beat():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert SECTION_1.time_limit >= 8 and flight.time <= SECTION_1.time_limit - check.SPARE_SECONDS


def test_section_one_scores_its_part_of_the_index():
    score = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 3, 0, 0, 0)
    assert score.total < 6.9                  # 5.20; section 2 carries the level's index


# --- section 2, criterion 1: the reference answer, against the clock ---------------------------
def test_the_blocks_of_section_two_write_its_formula():
    assert check.compose(BLOCKS_2) == FORMULA_2


def test_the_reference_answer_of_section_two_takes_the_extratime_and_arrives():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [event["kind"] for event in flight.pickup_events] == ["extratime"]


def test_the_extratime_of_section_two_is_taken_well_before_the_clock_runs_out():
    taken, _ = pickup_time(SECTION_2, FORMULA_2)
    assert SECTION_2.time_limit >= 3.5 and taken <= SECTION_2.time_limit - 0.8


def test_the_limit_of_section_two_is_too_short_for_the_same_path_at_full_strength():
    # Every force times 1.25 puts k at 10, the end of its slider: the same path, faster.
    flight = check.fly(replace(SECTION_2, pickups=(), time_limit=9.0), "1.875", "10(-0.2x - y)")
    assert flight.outcome is Outcome.REACHED and flight.time > SECTION_2.time_limit


# --- section 2, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_two():
    assert check.arrivals(SECTION_2, check.constant_pushes()) == []
