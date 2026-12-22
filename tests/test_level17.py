"""U-Turn (id 17, right after Borrowed Time): a wormhole with a turn on either side.

The reference answer F = (-0.2x, -3y) swings the ship over a column of rocks
into the black hole, and the same field turns it round under a second column
to the planet. The grids here are thin; tools/check_level_design.py --level 17
flies the full ones.
"""

from dataclasses import replace

import pytest

from tools import check_level_design as check
from vector_drift import config, data
from vector_drift.data import SHIPS, LevelSpec, default_ship_id, get_level, level_number
from vector_drift.field_blocks import Block
from vector_drift.hints import get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome
from vector_drift.pickups import discs_overlap

LEVEL = get_level(17)
HULL = SHIPS[LEVEL.ship_id].hull_radius
WITHOUT = replace(LEVEL, holes=())
ANSWER = [Block("pull", {"axis": "x"}, {"c": 0.0, "m": 0.0, "k": 0.2}),
          Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 3.0})]


# --- the level ------------------------------------------------------------------------
def test_u_turn_is_a_fixed_level_right_after_borrowed_time():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "U-Turn"
    assert not is_dynamic_level(17)
    ids = [level.id for level in data.LEVELS]
    assert ids.index(17) == ids.index(16) + 1
    assert ids.index(17) == ids.index(8) - 1                    # right before New Horizon
    assert level_number(17) == 13


def test_start_planet_clock_and_wormhole():
    assert LEVEL.start == (-7.0, -3.0)
    assert LEVEL.target_center == (7.7, 2.5) and LEVEL.target_radius == 1.0
    assert LEVEL.time_limit == 8.0 and LEVEL.lives == 5
    (hole,) = LEVEL.holes
    assert (hole.black_center, hole.white_center, hole.radius) == ((-2.4, 0.0), (3.0, 4.0), 0.5)
    assert LEVEL.pickups == () and LEVEL.sections == ()


def test_the_rocks():
    wall = [(0.0, y) for y in (-7.2, -5.65, -4.1, -2.55, -1.0, 0.55, 2.1, 3.65, 5.2, 6.75, 8.2)]
    left = [(-4.7, y) for y in (-1.5, -3.0, -4.5, -6.0, -7.5)]
    right = [(5.7, y) for y in (7.3, 5.8, 4.3, 2.8, 1.3, -0.2)]
    assert sorted(o.center for o in LEVEL.obstacles) == sorted(wall + left + right)
    assert {o.radius for o in LEVEL.obstacles} == {0.8}


def test_no_rock_overlaps_a_hole_the_planet_or_the_ship():
    (hole,) = LEVEL.holes
    for rock in LEVEL.obstacles:
        for center, radius in ((hole.black_center, hole.radius), (hole.white_center, hole.radius),
                               (LEVEL.target_center, LEVEL.target_radius), (LEVEL.start, HULL)):
            assert not discs_overlap(rock.center, rock.radius, center, radius)


# --- the only way across ------------------------------------------------------------------
def test_the_wormhole_is_the_only_way_across():
    assert not check.open_way(WITHOUT)              # the wall is closed past both map edges
    ys = sorted(o.center[1] for o in LEVEL.obstacles if o.center[0] == 0.0)
    assert max(b - a for a, b in zip(ys, ys[1:])) < 2 * 0.8
    assert ys[0] - 0.8 < -config.WORLD_HALF_H and ys[-1] + 0.8 > config.WORLD_HALF_H


# --- criteria 1, 5 and 7: the reference answer ---------------------------------------------
def test_the_reference_answer_arrives_through_the_wormhole_with_time_to_spare():
    flight = check.fly(LEVEL, "-0.2x", "-3y")
    assert flight.outcome is Outcome.REACHED
    assert flight.teleports == 1 and flight.bounces == 0
    assert flight.time <= LEVEL.time_limit - check.SPARE_SECONDS


def test_the_hint_answer_is_the_reference_answer():
    (answer,) = get_hint(17).answers
    assert (answer.fx, answer.fy) == ("-0.2x", "-3y")
    assert list(answer.blocks) == ANSWER


def test_the_ship_turns_on_both_sides_of_the_wormhole():
    flight = check.fly(LEVEL, "-0.2x", "-3y")
    left = [(x, y) for x, y, *_ in flight.trail if x < 0]
    right = [(x, y) for x, y, *_ in flight.trail if x > 0]
    assert max(y for _x, y in left) > 2.5                       # over the column, then down to y = 0
    assert left[-1][1] < 1.0
    lowest = min(right, key=lambda p: p[1])
    assert lowest[1] < -4.0 and right.index(lowest) not in (0, len(right) - 1)      # down, then up


def test_half_of_the_neighbours_of_the_reference_answer_arrive():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(ANSWER)]
    assert len(near) == 12 and 2 * sum(near) >= len(near)


# --- criterion 2: without a turn ----------------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: the wormhole --------------------------------------------------------------------
def test_no_answer_tried_arrives_without_the_wormhole():
    answers = check.random_answers(200) + check.same_kind_answers(ANSWER, 300)
    assert check.answers_that_arrive(WITHOUT, answers) == []
    assert len(check.answers_that_arrive(LEVEL, answers)) > 10


# --- criteria 4 and 6: one block, random answers ------------------------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive():
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and found == []


def test_random_answers_hardly_ever_arrive():
    assert len(check.answers_that_arrive(LEVEL, check.random_answers(200))) < check.RANDOM_LIMIT * 200


# --- rewards --------------------------------------------------------------------------------------------
def test_u_turn_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(17) == 340


def test_u_turn_flies_the_ship_of_its_number():
    assert default_ship_id(17) == "ship13"


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_u_turn_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    hint = get_hint(17)
    texts = ["U-Turn", *hint.steps, hint.answer_note]
    assert [text for text in texts if text not in catalog] == []
