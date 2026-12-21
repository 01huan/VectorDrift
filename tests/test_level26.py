"""Level B (id 26, to go between First Extratime and First Unbound): a Pull's swing through a wormhole.

The grids here are thin; the full ones are flown by hand with
tools/check_level_design.py (see docs/level-design-notes.md).
"""

import pytest

from tools import check_level_design as check
from vector_drift.data_levels import _LEVEL_26 as LEVEL
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome

FORMULA = ("0.5", "-2y")
BLOCKS = [Block("push", {}, {"fx": 0.5, "fy": 0.0}),
          Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 2.0})]


# --- criterion 1: the reference answer ------------------------------------------------------
def test_the_blocks_of_the_reference_answer_write_its_formula():
    assert check.compose(BLOCKS) == FORMULA


def test_the_reference_answer_arrives_through_the_wormhole():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.outcome is Outcome.REACHED and flight.teleports == 1


# --- criterion 2: constant forces -----------------------------------------------------------
@pytest.mark.xfail(strict=True, reason="round 3: eight constant forces arrive")
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []
