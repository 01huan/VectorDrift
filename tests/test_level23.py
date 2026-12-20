"""Breakthrough (id 23): a Ramp that a wormhole turns round, then a Shield.

Section 1 dives into a black hole and is pushed up again behind it by the same
two Ramps, section 2 takes a Shield at the bottom of a swing to get into a box. The
grids here are thin; tools/check_level_design.py flies the full
ones.
"""

from dataclasses import replace

import pytest

from tools import check_level_design as check
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_23_SECTION_1, _LEVEL_23_SECTION_2
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome


def _screen(section):
    """A section as a level of its own."""
    return LevelSpec(id=23, name="Breakthrough", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles, pickups=section.pickups,
                     holes=section.holes)


SECTIONS = [_screen(_LEVEL_23_SECTION_1), _screen(_LEVEL_23_SECTION_2)]
FORMULAS = [("y + 3", "1.5(x + 1)"), ("2", "-4y")]
BLOCKS = [[Block("ramp", {"target": "fx", "var": "y"}, {"c": -3.0, "k": 1.0}),
           Block("ramp", {"target": "fy", "var": "x"}, {"c": -1.0, "k": 1.5})],
          [Block("push", {}, {"fx": 2.0, "fy": 0.0}),
           Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 4.0})]]
KEYS = ["wormhole", "Shield"]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- criterion 1: the reference answers ---------------------------------------------------
@EACH
def test_the_blocks_of_the_reference_answer_write_its_formula(k):
    assert check.compose(BLOCKS[k]) == FORMULAS[k]


def test_the_reference_answer_of_section_one_dives_through_the_wormhole_then_climbs():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0 and flight.teleports == 1
    behind = [y for x, y in flight.trail if x > -1]
    assert min(behind) < -4.5 and behind[-1] > 4        # down under the exit, then up


def test_the_reference_answer_of_section_two_swings_to_the_shield_then_into_the_box():
    flight = check.fly(SECTIONS[1], *FORMULAS[1])
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["shield", "shield_used"]
    assert max(y for x, y in flight.trail if x < -5) > 3.9          # high over the wall first


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: the key element -------------------------------------------------------------------
def _without(k):
    return replace(SECTIONS[k], pickups=(), holes=())


@EACH
def test_the_rocks_close_every_way_to_the_target(k):
    assert check.without_key_element(SECTIONS[k])[0] == KEYS[k]
    assert not check.open_way(_without(k))          # so only the key element gets a ship there


@EACH
def test_no_answer_tried_arrives_without_the_key_element(k):
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(_without(k), answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 5       # the set does hold answers


def test_the_shield_is_not_on_a_straight_way():
    # Every constant push toward the Shield's disc hits a rock first.
    (sx, sy), (px, py) = SECTIONS[1].start, SECTIONS[1].pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        fx, fy = px - sx, py + side - sy
        assert check.fly(SECTIONS[1], str(fx), str(fy)).pickup_events == []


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
    assert 2 * sum(near) >= len(near) >= 8


@EACH
def test_the_reference_answer_has_a_second_to_spare(k):
    assert SECTIONS[k].time_limit == 8.0
    assert check.fly(SECTIONS[k], *FORMULAS[k]).time <= SECTIONS[k].time_limit - check.SPARE_SECONDS


# --- what the parts do alone ---------------------------------------------------------------------------------------
def test_each_section_needs_its_own_answer():
    assert check.fly(SECTIONS[0], *FORMULAS[1]).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *FORMULAS[0]).outcome is not Outcome.REACHED


@EACH
def test_no_block_of_the_reference_answer_is_enough_alone(k):
    for block in BLOCKS[k]:
        assert not check.arrives(SECTIONS[k], [block])
