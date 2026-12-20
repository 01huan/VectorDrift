"""Back Door (id 20): blast a gap, then come in from outside the map.

Section 1 is two Pulls that swing the ship through a Shockwave and then through
the gap it blasts. The grids here are thin; tools/check_level_design.py flies
the full ones.
"""

import pytest

from tools import check_level_design as check
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_20_SECTION_1
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome


def _screen(section):
    """A section as a one-screen level."""
    return LevelSpec(id=20, name="Back Door", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles,
                     pickups=section.pickups, holes=section.holes)


def _pull(axis, c, k):
    return Block("pull", {"axis": axis}, {"c": c, "m": 0.0, "k": k})


SECTIONS = [_screen(_LEVEL_20_SECTION_1)]
FORMULAS = [("-0.5x", "-4.5y")]
BLOCKS = [[_pull("x", 0.0, 0.5), _pull("y", 0.0, 4.5)]]
KEYS = ["shockwave"]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- criterion 1: the reference answers ---------------------------------------------------
def test_the_blocks_of_the_reference_answers_write_their_formulas():
    assert [check.compose(blocks) for blocks in BLOCKS] == FORMULAS


def test_the_reference_answer_of_section_one_flies_through_the_gap_it_blasts():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    (blast,) = flight.pickup_events
    assert blast["kind"] == "shockwave" and len(blast["destroyed"]) == 4


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []
