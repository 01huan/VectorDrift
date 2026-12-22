"""Borrowed Time (id 16, right after First Ramp): the Extratime is a must.

The reference answer F = (1.5, -7.5y) swings the ship over a rock, down
through the gap that holds the Extratime, over the second wall and down into
the planet. The grids here are thin; tools/check_level_design.py --level 16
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
from vector_drift.pickups import EXTRATIME_DURATION, discs_overlap

LEVEL = get_level(16)
HULL = SHIPS[LEVEL.ship_id].hull_radius
EXTRATIME = LEVEL.pickups[0]
WITHOUT = replace(LEVEL, pickups=())
ANSWER = [Block("push", {}, {"fx": 1.5, "fy": 0.0}),
          Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 7.5})]


def _swirl(direction, a, b, sx, sy):
    return [Block("swirl", {"direction": direction}, {"a": a, "b": b, "sx": sx, "sy": sy})]


# --- the level ------------------------------------------------------------------------
def test_borrowed_time_is_a_fixed_level_right_after_first_ramp():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Borrowed Time"
    assert not is_dynamic_level(16)
    ids = [level.id for level in data.LEVELS]
    assert ids.index(16) == ids.index(19) + 1
    assert level_number(16) == 12


def test_start_planet_clock_and_pickup():
    assert LEVEL.start == (-8.0, -3.0)
    assert LEVEL.target_center == (8.7, -3.0) and LEVEL.target_radius == 1.0
    assert LEVEL.time_limit == 3.0 and LEVEL.lives == 5
    assert [(p.kind, p.center, p.radius) for p in LEVEL.pickups] == [("extratime", (-4.0, -3.0), 0.45)]
    assert LEVEL.holes == () and LEVEL.sections == ()


def test_the_rocks():
    rocks = [(o.center, o.radius) for o in LEVEL.obstacles]
    wall_one = [((-4.0, y), 0.8) for y in (-7.2, -5.8, -4.4, -1.6, -0.1, 1.4, 2.9, 4.4, 5.9, 7.4)]
    wall_two = [((1.0, y), 0.8) for y in (-7.8, -6.3, -4.8, -3.3, -1.8, -0.3, 1.2)]
    others = [((-6.2, -3.0), 1.1), ((1.8, 1.2), 0.8), ((7.4, -1.1), 0.8), ((6.3, -5.0), 0.8)]
    assert sorted(rocks) == sorted(wall_one + wall_two + others)


def test_no_prop_overlaps_a_pickup_or_the_planet():
    for rock in LEVEL.obstacles:
        for center, radius in ((EXTRATIME.center, EXTRATIME.radius),
                               (LEVEL.target_center, LEVEL.target_radius), (LEVEL.start, HULL)):
            assert not discs_overlap(rock.center, rock.radius, center, radius)


# --- the way through --------------------------------------------------------------------
def test_the_gap_in_the_first_wall_is_inside_the_reach_of_the_extratime():
    # The ship's center fits through the gap only between these two heights.
    low, high = -4.4 + 0.8 + HULL, -1.6 - 0.8 - HULL
    assert low < EXTRATIME.center[1] < high
    reach = EXTRATIME.radius + HULL
    assert EXTRATIME.center[1] - reach < low and high < EXTRATIME.center[1] + reach


def test_every_way_to_the_planet_takes_the_extratime():
    assert not check.open_way(LEVEL)
    assert check.open_way(WITHOUT)          # only the pickup closes the gap: the rocks do not


# --- criteria 1, 5 and 7: the reference answer ---------------------------------------------
def test_the_reference_answer_arrives_with_a_second_to_spare():
    flight = check.fly(LEVEL, "1.5", "-7.5y")
    assert flight.outcome is Outcome.REACHED
    assert flight.time > LEVEL.time_limit                       # it needs the added time
    assert flight.max_steps * config.DT == LEVEL.time_limit + EXTRATIME_DURATION == 6.0
    assert flight.time <= 6.0 - check.SPARE_SECONDS
    assert flight.bounces == 0


def test_the_hint_answer_is_the_reference_answer():
    (answer,) = get_hint(16).answers
    assert (answer.fx, answer.fy) == ("1.5", "-7.5y")
    assert list(answer.blocks) == ANSWER


def test_the_reference_answer_runs_out_of_time_without_the_extratime():
    assert check.fly(WITHOUT, "1.5", "-7.5y").outcome is Outcome.TIMEOUT


def test_half_of_the_neighbours_of_the_reference_answer_arrive():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(ANSWER)]
    assert len(near) == 10 and 2 * sum(near) >= len(near)


# --- criterion 2: constant forces ------------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: the Extratime ---------------------------------------------------------------
def test_no_answer_tried_arrives_without_the_extratime():
    answers = check.random_answers(200) + check.same_kind_answers(ANSWER, 300)
    assert check.answers_that_arrive(WITHOUT, answers) == []
    assert len(check.answers_that_arrive(LEVEL, answers)) > 10


# --- criterion 4: one block ----------------------------------------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive():
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and found == []


@pytest.mark.parametrize("swirl", [_swirl("ccw", -3.6, 0.4, 7.05, 0.05),
                                   _swirl("cw", -7.6, -10.0, 4.45, 9.85),
                                   _swirl("cw", -5.6, -7.2, 4.05, 9.25)])
def test_the_three_known_lucky_swirls_need_bounces(swirl):
    # Criterion 4 is not fully met: of the 13,267,701 single blocks on the full
    # grid these 3 arrive. Each one is a lucky chain of bounces, not a path to aim for.
    flight = check.fly(LEVEL, *check.compose(swirl))
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces >= 3


# --- criterion 6: random answers ------------------------------------------------------------------
def test_random_answers_hardly_ever_arrive():
    assert len(check.answers_that_arrive(LEVEL, check.random_answers(200))) < check.RANDOM_LIMIT * 200


# --- rewards ------------------------------------------------------------------------------------------
def test_borrowed_time_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(16) == 320


def test_borrowed_time_flies_the_ship_of_its_number():
    assert default_ship_id(16) == "ship12"


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_borrowed_time_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    hint = get_hint(16)
    texts = ["Borrowed Time", *hint.steps, hint.answer_note]
    assert [text for text in texts if text not in catalog] == []
