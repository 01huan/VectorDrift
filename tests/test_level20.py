"""Back Door (id 20): blast a gap, then come in from outside the map.

Section 1 is two Pulls that swing the ship through a Shockwave and then through
the gap it blasts, section 2 a Swirl held back by two Pulls that leaves the map
through an Unbound and comes back over the top edge. The grids here are thin;
tools/check_level_design.py flies the full ones.
"""

from dataclasses import replace

import pytest

from tools import check_level_design as check
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_20_SECTION_1, _LEVEL_20_SECTION_2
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


SECTIONS = [_screen(_LEVEL_20_SECTION_1), _screen(_LEVEL_20_SECTION_2)]
FORMULAS = [("-0.5x", "-4.5y"), ("-(y + 2) + 2(3 - x)", "x - 3 + 3(-2 - y)")]
BLOCKS = [[_pull("x", 0.0, 0.5), _pull("y", 0.0, 4.5)],
          [Block("swirl", {"direction": "ccw"}, {"a": 3.0, "b": -2.0, "sx": 1.0, "sy": 1.0}),
           _pull("x", 3.0, 2.0), _pull("y", -2.0, 3.0)]]
KEYS = ["shockwave", "unbound"]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


def _without(k):
    return replace(SECTIONS[k], pickups=())


# --- criterion 1: the reference answers ---------------------------------------------------
def test_the_blocks_of_the_reference_answers_write_their_formulas():
    assert [check.compose(blocks) for blocks in BLOCKS] == FORMULAS


def test_the_reference_answer_of_section_one_flies_through_the_gap_it_blasts():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    (blast,) = flight.pickup_events
    assert blast["kind"] == "shockwave" and len(blast["destroyed"]) == 4


def test_the_reference_answer_of_section_two_comes_back_over_the_top_edge():
    flight = check.fly(SECTIONS[1], *FORMULAS[1])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["unbound"]
    path = list(flight.trail)
    assert max(x for x, _y in path) < 17.5 and 8.0 < max(y for _x, y in path) < 9.0   # not far out
    crossing = [x for (x, y), (_x, later) in zip(path, path[1:]) if y > 7.5 >= later]
    assert len(crossing) == 1 and -10 < crossing[0] < 7.0       # left of the column


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: the key pickup ----------------------------------------------------------------------
@EACH
def test_the_rocks_close_every_way_to_the_target(k):
    assert [p.kind for p in SECTIONS[k].pickups] == [KEYS[k]]
    assert not check.open_way(_without(k))          # so only the pickup gets a ship there


@EACH
def test_no_answer_tried_arrives_without_the_pickup(k):
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(_without(k), answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 5       # the set does hold answers


@EACH
def test_the_pickup_is_not_on_a_straight_way(k):
    # Every constant push toward the pickup's disc hits a rock first.
    (sx, sy), (px, py) = SECTIONS[k].start, SECTIONS[k].pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        fx, fy = px - sx, py + side - sy
        assert check.fly(SECTIONS[k], str(fx), str(fy)).pickup_events == []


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


# --- what the parts do alone ---------------------------------------------------------------------------------------
def test_each_section_needs_its_own_answer():
    assert check.fly(SECTIONS[0], *FORMULAS[1]).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *FORMULAS[0]).outcome is not Outcome.REACHED


def test_section_two_needs_both_the_swirl_and_the_pulls():
    swirl, *pulls = BLOCKS[1]
    assert check.fly(SECTIONS[1], *check.compose([swirl])).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *check.compose(pulls)).outcome is not Outcome.REACHED
