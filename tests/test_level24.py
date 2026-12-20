"""Rush Hour (id 24): three screens against the clock, each with an Extratime that is a must.

Section 1 gives one kick with a Switch and coasts under a wall and over a column.
The grids here are thin; tools/check_level_design.py flies the full ones.
"""

import pytest

from tools import check_level_design as check
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_24_SECTION_1
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome


def _screen(section):
    """A section as a level of its own."""
    return LevelSpec(id=24, name="Rush Hour", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles, pickups=section.pickups,
                     holes=section.holes)


SECTIONS = [_screen(_LEVEL_24_SECTION_1)]
FORMULAS = [("1.5(-(x + 5) + abs(x + 5))", "5(-2 - y)")]
BLOCKS = [[Block("pull", {"axis": "y"}, {"c": -2.0, "m": 0.0, "k": 5.0}),
           Block("switch", {"target": "fx", "var": "x", "side": "below"}, {"c": -5.0, "k": 1.5})]]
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


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []
