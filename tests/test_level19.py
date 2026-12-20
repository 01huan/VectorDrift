"""First Ramp (id 19): a force that grows with the position.

The reference answer F = (2, 2(x + 5.5)) dives under a hanging wall and climbs
steeply behind it. The grids here are thin; tools/check_level_design.py flies
the full ones.
"""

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
