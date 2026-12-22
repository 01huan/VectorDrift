"""First Switch (id 22, between Off the Map and Turning Point): a force that comes on only after a line.

The reference answer F = (2, 2 - 4(x + |x|)) flies straight over a wall, then
drops behind it. The grids here are thin; tools/check_level_design.py --level 22
flies the full ones.
"""

import pytest

from tools import check_level_design as check
from vector_drift import data
from vector_drift.data import LevelSpec, default_ship_id, get_level, level_number, section_count
from vector_drift.field_blocks import Block
from vector_drift.hints import get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome

LEVEL = get_level(22)
FORMULA = ("2", "2 - 4(x + abs(x))")
ANSWER = [Block("push", {}, {"fx": 2.0, "fy": 2.0}),
          Block("switch", {"target": "fy", "var": "x", "side": "above"}, {"c": 0.0, "k": -4.0})]


# --- the level ------------------------------------------------------------------------
def test_first_switch_is_a_fixed_one_screen_level_between_off_the_map_and_turning_point():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "First Switch"
    assert not is_dynamic_level(22) and section_count(LEVEL) == 1
    ids = [level.id for level in data.LEVELS]
    place = ids.index(22)
    assert ids[place - 1:place + 2] == [11, 22, 12]
    assert level_number(22) == 19
    assert LEVEL.lives == 5


# --- criterion 1: the reference answer ---------------------------------------------------
def test_the_reference_answer_is_a_push_with_a_switch():
    assert check.compose(ANSWER) == FORMULA


def test_the_hint_answer_is_the_reference_answer():
    (answer,) = get_hint(22).answers
    assert (answer.fx, answer.fy) == FORMULA
    assert list(answer.blocks) == ANSWER


def test_the_reference_answer_flies_straight_over_the_wall_then_drops():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0
    start_x, start_y = LEVEL.start
    before = [(x - start_x, y - start_y) for x, y in flight.trail if x < 0]
    assert len(before) > 200 and all(abs(dx - dy) < 1e-9 for dx, dy in before)     # a straight line
    assert max(y for _x, y in flight.trail) > 5 > 0 > flight.y                     # up, then far down


# --- criterion 2: constant forces --------------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: the Switch is needed ---------------------------------------------------------------
def test_two_blocks_without_a_switch_hardly_ever_arrive():
    # 4 of the full 20,000 do, three of them by bouncing; 5 are allowed.
    found = check.answers_that_arrive(LEVEL, check.answers_without("switch", 2000))
    assert len(found) <= 1


def test_the_push_alone_flies_over_the_wall_and_off_the_map():
    flight = check.fly(LEVEL, "2", "2")
    assert flight.outcome is Outcome.OUT_OF_BOUNDS and flight.x > 0 and flight.bounces == 0


def test_the_switch_line_stands_where_the_wall_is():
    wall = [o.center for o in LEVEL.obstacles if o.center[0] == 0.0]
    assert len(wall) == 6 and ANSWER[1].params["c"] == 0.0


# --- criteria 4 and 6: simpler answers and random ones ------------------------------------------------------
def test_one_block_of_a_thin_grid_hardly_ever_arrives():
    # The full grid, 13,267,701 answers, holds 5 that arrive, all of them Swirls that bounce
    # 3 to 8 times.
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and len(found) <= 1


def test_the_single_blocks_that_still_arrive_all_bounce():
    left = [("cw", -4.4, -7.6, 0.65, 8.85), ("cw", -4.4, -6.0, 1.45, 5.65), ("cw", -3.2, -6.8, 1.25, 7.85),
            ("cw", -5.6, -6.4, 2.65, 7.25), ("cw", -4.8, -6.4, 3.05, 9.45)]
    bounces = []
    for direction, a, b, sx, sy in left:
        swirl = Block("swirl", {"direction": direction}, {"a": a, "b": b, "sx": sx, "sy": sy})
        flight = check.fly(LEVEL, *check.compose([swirl]))
        assert flight.outcome is Outcome.REACHED
        bounces.append(flight.bounces)
    assert bounces == [3, 5, 6, 8, 8]


def test_random_answers_hardly_ever_arrive():
    found = check.answers_that_arrive(LEVEL, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- criteria 5 and 7: small changes, spare time ----------------------------------------------------------------
def test_every_neighbour_of_the_reference_answer_arrives():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(ANSWER)]
    assert len(near) == 8 and all(near)


def test_the_reference_answer_has_a_second_to_spare():
    assert LEVEL.time_limit == 9.0
    assert check.fly(LEVEL, *FORMULA).time <= LEVEL.time_limit - check.SPARE_SECONDS


# --- rewards --------------------------------------------------------------------------------------------
def test_first_switch_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(22) == 460


def test_first_switch_flies_the_first_ship_again():
    assert default_ship_id(22) == "ship01"              # there are 15 ships for the first 15 levels


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_first_switch_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    hint = get_hint(22)
    texts = ["First Switch", *hint.steps, hint.answer_note]
    assert [text for text in texts if text not in catalog] == []
