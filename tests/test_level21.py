"""Grand Tour (id 21): a screen each for Ramp, Switch and an operator.

Section 1 flies a wall with a push that two Ramps turn from down to up. The
grids here are thin; tools/check_level_design.py flies the full ones.
"""

import pytest

from tools import check_level_design as check
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_21_SECTION_1
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome


def _screen(section):
    """A section as a one-screen level."""
    return LevelSpec(id=21, name="Grand Tour", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles,
                     pickups=section.pickups, holes=section.holes)


def _push(fx, fy):
    return Block("push", {}, {"fx": fx, "fy": fy})


def _ramp(target, var, c, k, op="+"):
    return Block("ramp", {"target": target, "var": var}, {"c": c, "k": k}, op)


SECTIONS = [_screen(_LEVEL_21_SECTION_1)]
FORMULAS = [("10 + 2y", "3(x + 4.5)")]
BLOCKS = [[_push(10.0, 0.0), _ramp("fx", "y", 0.0, 2.0), _ramp("fy", "x", -4.5, 3.0)]]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- criterion 1: the reference answers ---------------------------------------------------
def test_the_blocks_of_the_reference_answers_write_their_formulas():
    assert [check.compose(blocks) for blocks in BLOCKS] == FORMULAS


def test_the_reference_answer_of_section_one_dives_under_the_wall():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    start, target = SECTIONS[0].start, SECTIONS[0].target_center
    assert min(y for _x, y in flight.trail) < min(start[1], target[1]) - 3


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: a section without a key pickup needs its block ----------------------------------
WITHOUT = ["ramp"]


@EACH
def test_hardly_any_answer_without_the_block_of_the_section_arrives(k):
    answers = check.answers_without(WITHOUT[k], 400)
    assert all(block.kind != WITHOUT[k] for answer in answers for block in answer)
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) <= 1      # the full 20,000: at most 5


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
    assert SECTIONS[k].time_limit == 8.0
    assert check.fly(SECTIONS[k], *FORMULAS[k]).time <= SECTIONS[k].time_limit - check.SPARE_SECONDS
