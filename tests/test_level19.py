"""First Ramp (id 19): a force that grows with the position.

The reference answer F = (2, 2(x + 5.5)) dives under a hanging wall and climbs
steeply behind it. The grids here are thin; tools/check_level_design.py flies
the full ones.
"""

import pytest

from tools import check_level_design as check
from vector_drift.data_levels import _LEVEL_19 as LEVEL
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome

ANSWER = [Block("push", {}, {"fx": 2.0, "fy": 0.0}),
          Block("ramp", {"target": "fy", "var": "x"}, {"c": -5.5, "k": 2.0})]


# --- criterion 1: the reference answer ---------------------------------------------------
def test_the_reference_answer_is_a_push_with_a_ramp():
    assert check.compose(ANSWER) == ("2", "2(x + 5.5)")


def test_the_reference_answer_arrives_without_a_bounce():
    flight = check.fly(LEVEL, "2", "2(x + 5.5)")
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0


# --- criterion 2: constant forces --------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: the Ramp -----------------------------------------------------------------
def test_two_blocks_without_a_ramp_do_not_arrive():
    # There is no pickup or wormhole to take away here; the Ramp itself is the lesson.
    assert check.answers_that_arrive(LEVEL, check.answers_without("ramp", 2000)) == []


def test_the_push_alone_or_the_ramp_alone_does_not_arrive():
    for block in ANSWER:
        assert check.fly(LEVEL, *check.compose([block])).outcome is not Outcome.REACHED


# --- criterion 4: one block -------------------------------------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive():
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and found == []


@pytest.mark.parametrize("a, b, sx, sy, bounces", [(-6.8, 3.2, 1.25, 6.65, 1), (-4.8, 9.6, 0.25, 2.05, 2)])
def test_the_two_known_swirls_arrive_after_a_bounce(a, b, sx, sy, bounces):
    # Criterion 4 is not fully met: of the 13,267,701 single blocks on the full
    # grid these 2 arrive. A Swirl's Fy = sy(x - a) grows with x just like the Ramp's.
    swirl = [Block("swirl", {"direction": "ccw"}, {"a": a, "b": b, "sx": sx, "sy": sy})]
    flight = check.fly(LEVEL, *check.compose(swirl))
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == bounces


# --- criterion 6: random answers ------------------------------------------------------------------
def test_random_answers_hardly_ever_arrive():
    assert len(check.answers_that_arrive(LEVEL, check.random_answers(200))) < check.RANDOM_LIMIT * 200


# --- criteria 5 and 7: small changes, spare time ------------------------------------------------------
def test_half_of_the_neighbours_of_the_reference_answer_arrive():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(ANSWER)]
    assert len(near) == 8 and 2 * sum(near) >= len(near)


def test_the_reference_answer_has_a_second_to_spare():
    assert LEVEL.time_limit == 9.0
    assert check.fly(LEVEL, "2", "2(x + 5.5)").time <= LEVEL.time_limit - check.SPARE_SECONDS
