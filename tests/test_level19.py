"""First Ramp (id 19, between First Shield and Borrowed Time): a force that grows with the position.

The reference answer F = (2, 2(x + 5.5)) dives under a hanging wall and climbs
steeply behind it. The grids here are thin; tools/check_level_design.py
--level 19 --without ramp flies the full ones.
"""

import pytest

from tools import check_level_design as check
from vector_drift import data
from vector_drift.data import SHIPS, LevelSpec, default_ship_id, get_level, level_number
from vector_drift.field_blocks import Block
from vector_drift.hints import get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome
from vector_drift.pickups import discs_overlap

LEVEL = get_level(19)
HULL = SHIPS[LEVEL.ship_id].hull_radius
ANSWER = [Block("push", {}, {"fx": 2.0, "fy": 0.0}),
          Block("ramp", {"target": "fy", "var": "x"}, {"c": -5.5, "k": 2.0})]


# --- the level ------------------------------------------------------------------------
def test_first_ramp_is_a_fixed_level_between_first_shield_and_borrowed_time():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "First Ramp"
    assert not is_dynamic_level(19)
    ids = [level.id for level in data.LEVELS]
    place = ids.index(19)
    assert ids[place - 1:place + 2] == [7, 19, 16]
    assert level_number(19) == 11


def test_start_planet_and_clock():
    assert LEVEL.start == (-8.0, 2.7)
    assert LEVEL.target_center == (7.9, 5.3) and LEVEL.target_radius == 1.0
    assert LEVEL.time_limit == 9.0 and LEVEL.lives == 5
    assert LEVEL.pickups == LEVEL.holes == LEVEL.sections == ()


def test_the_rocks():
    wall = [((round(1.5 + 0.4 * i, 1), round(-4.6 + 1.5 * i, 1)), 0.8) for i in range(9)]
    assert [(o.center, o.radius) for o in LEVEL.obstacles] == wall + [((-5.7, -4.0), 0.5)]


def test_no_rock_overlaps_the_planet_or_the_ship():
    for rock in LEVEL.obstacles:
        assert not discs_overlap(rock.center, rock.radius, LEVEL.target_center, LEVEL.target_radius)
        assert not discs_overlap(rock.center, rock.radius, LEVEL.start, HULL)


# --- criterion 1: the reference answer ---------------------------------------------------
def test_the_reference_answer_is_a_push_with_a_ramp():
    assert check.compose(ANSWER) == ("2", "2(x + 5.5)")


def test_the_hint_answer_is_the_reference_answer():
    (answer,) = get_hint(19).answers
    assert (answer.fx, answer.fy) == ("2", "2(x + 5.5)")
    assert list(answer.blocks) == ANSWER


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


# --- criterion 4: one block -------------------------------------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive():
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and found == []


@pytest.mark.parametrize("a, b, sx, sy, bounces", [(-6.8, 3.2, 1.25, 6.65, 1), (-4.8, 9.6, 0.25, 2.05, 2)])
def test_the_two_known_swirls_arrive_after_a_bounce(a, b, sx, sy, bounces):
    # Criterion 4 is not fully met: of the 13,267,701 single blocks on the full
    # grid these 2 arrive. A Swirl's Fy = sy(x - a) grows with x just like the Ramp's.
    swirl = [Block("swirl", {"direction": "ccw"}, {"a": a, "b": b, "sx": sx, "sy": sy})]
    flight = check.fly(LEVEL, *check.compose(swirl))
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == bounces


# --- criterion 6: random answers ------------------------------------------------------------------
def test_random_answers_hardly_ever_arrive():
    assert len(check.answers_that_arrive(LEVEL, check.random_answers(200))) < check.RANDOM_LIMIT * 200


# --- criteria 5 and 7: small changes, spare time ------------------------------------------------------
def test_half_of_the_neighbours_of_the_reference_answer_arrive():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(ANSWER)]
    assert len(near) == 8 and 2 * sum(near) >= len(near)


def test_the_reference_answer_has_a_second_to_spare():
    assert LEVEL.time_limit == 9.0
    assert check.fly(LEVEL, "2", "2(x + 5.5)").time <= LEVEL.time_limit - check.SPARE_SECONDS


# --- rewards --------------------------------------------------------------------------------------------
def test_first_ramp_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(19) == 300


def test_first_ramp_flies_the_ship_of_its_number():
    assert default_ship_id(19) == "ship11"


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_first_ramp_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    hint = get_hint(19)
    texts = ["First Ramp", *hint.steps, hint.answer_note]
    assert [text for text in texts if text not in catalog] == []
