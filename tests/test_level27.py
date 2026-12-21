"""Leash (id 27, between Shortcut and Winding Road): a Swirl that a Pull holds back.

Section 2 is designed first and lives in a module constant until section 1 is
done. The grids here are thin; tools/check_level_design.py flies the full ones
(see docs/level-design-notes.md).
"""

import math

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_27_SECTION_2 as S2
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer
from vector_drift.physics import Outcome

SECTION_2 = LevelSpec(id=27, name="Leash", ship_id="ship01", start=S2.start, target_center=S2.target_center,
                      target_radius=S2.target_radius, time_limit=S2.time_limit, obstacles=S2.obstacles,
                      pickups=S2.pickups, holes=S2.holes)
FORMULA_2 = ("-(y - 1)", "x - 2 + 4(1 - y)")
BLOCKS_2 = [Block("swirl", {"direction": "ccw"}, {"a": 2.0, "b": 1.0, "sx": 1.0, "sy": 1.0}),
            Block("pull", {"axis": "y"}, {"c": 1.0, "m": 0.0, "k": 4.0})]


# --- section 2, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_two_write_its_formula():
    assert check.compose(BLOCKS_2) == FORMULA_2


def test_the_reference_answer_of_section_two_arrives_without_a_bounce():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0


def test_section_two_climbs_left_of_the_low_column_drops_between_and_rises_right_of_the_high_one():
    path = list(check.fly(SECTION_2, *FORMULA_2).trail)
    top = max(range(len(path)), key=lambda i: path[i][1])
    bottom = min(range(top, len(path)), key=lambda i: path[i][1])
    assert path[top][1] > 5 and path[top][0] < 0                 # over the low column
    assert path[bottom][1] < -4 and 0 < path[bottom][0] < 2      # under the high one
    drop = [x for x, y in path[top:bottom] if -2 < y < 3]
    assert max(drop) - min(drop) < 0.5                            # nearly straight down between them


# --- section 2, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_two():
    assert check.arrivals(SECTION_2, check.constant_pushes()) == []


# --- section 2, criterion 3: no key element, so the Swirl itself -------------------------------
def test_section_two_has_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(SECTION_2) is None


def test_hardly_any_two_blocks_without_a_swirl_arrive_in_section_two():
    # The full 20,000 of --without swirl: one, F = (-7.35(x - 1.1), -7.55(y + 1.3)).
    answers = check.answers_without("swirl", 2000)
    assert all(block.kind != "swirl" for answer in answers for block in answer)
    assert len(check.answers_that_arrive(SECTION_2, answers)) <= 1


# --- section 2, criteria 4 and 6: simpler answers and random ones -------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_two():
    # The full grid (13,267,701): one Pull on x, after 16 bounces (--lucky 5 allows it).
    size, found = check.single_blocks(SECTION_2, every=32)
    assert size > 3000 and found == []


def test_the_one_single_block_that_arrives_in_section_two_needs_ten_bounces():
    flight = check.fly(SECTION_2, "5.25(1.2 - 0.4y - x)", "0")
    assert flight.outcome is Outcome.REACHED and flight.bounces >= 10


def test_random_answers_hardly_ever_arrive_in_section_two():
    found = check.answers_that_arrive(SECTION_2, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 2, criteria 5 and 7: small changes, spare time ------------------------------------
def test_half_of_the_neighbours_of_section_two_arrive():
    near = [check.arrives(SECTION_2, blocks) for blocks in check.neighbours(BLOCKS_2)]
    assert len(near) == 14 and 2 * sum(near) >= len(near)


def test_the_reference_answer_of_section_two_has_a_second_to_spare():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.time <= SECTION_2.time_limit - check.SPARE_SECONDS


# --- section 2, criterion 8: its part of the index ------------------------------------------------
def test_section_two_scores_under_the_top_of_the_range():
    score = difficulty_index.section_score(SECTION_2, HintAnswer(*FORMULA_2, blocks=tuple(BLOCKS_2)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 6, 0, 0, 0)
    assert 6.2 <= score.total <= 7.5          # 6.97; the level adds 0.4 for its second section
