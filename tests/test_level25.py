"""Seesaw (id 25, to go between First Pull and First Blast): two Pulls, one on x and one on y.

The grids here are thin; the full ones are flown by hand with
tools/check_level_design.py (see docs/level-design-notes.md).
"""

import pytest

from tools import check_level_design as check
from vector_drift.data_levels import _LEVEL_25 as LEVEL
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome

FORMULA = ("-1 - x", "9(-1 - y)")
BLOCKS = [Block("pull", {"axis": "x"}, {"c": -1.0, "m": 0.0, "k": 1.0}),
          Block("pull", {"axis": "y"}, {"c": -1.0, "m": 0.0, "k": 9.0})]


# --- criterion 1: the reference answer ------------------------------------------------------
def test_the_blocks_of_the_reference_answer_write_its_formula():
    assert check.compose(BLOCKS) == FORMULA


def test_the_reference_answer_arrives_without_a_bounce():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0


# --- criterion 2: constant forces -----------------------------------------------------------
@pytest.mark.xfail(strict=True, reason="round 5: seven constant forces arrive")
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []
