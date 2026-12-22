"""Jump Start (id 26, Level 8, between First Extratime and First Unbound): First Pull's swing through First Wormhole.

The grids here are thin; the full ones are flown by hand with
tools/check_level_design.py --level 26 (see docs/level-design-notes.md).
"""

from dataclasses import replace

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift import data
from vector_drift.data import LevelSpec, default_ship_id, get_level, level_number
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer, get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome

LEVEL = get_level(26)

FORMULA = ("1", "-4y")
BLOCKS = [Block("push", {}, {"fx": 1.0, "fy": 0.0}),
          Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 4.0})]
NO_HOLE = replace(LEVEL, holes=())


# --- the level ------------------------------------------------------------------------------
def test_jump_start_is_a_fixed_one_screen_level_between_first_extratime_and_first_unbound():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Jump Start" and not LEVEL.sections
    assert not is_dynamic_level(26)
    ids = [level.id for level in data.LEVELS]
    place = ids.index(26)
    assert ids[place - 1:place + 2] == [5, 26, 6]
    assert level_number(26) == 8


def test_jump_start_uses_only_what_was_taught_before_it():
    # A review: no Ramp, Switch, operator, Unbound or Shield.
    assert {pickup.kind for pickup in LEVEL.pickups} <= {"shockwave", "extratime"}
    for answer in get_hint(26).answers:
        assert {block.kind for block in answer.blocks} <= {"push", "pull", "swirl"}
        assert all(block.op == "+" for block in answer.blocks)


# --- criterion 1: the reference answer ------------------------------------------------------
def test_the_blocks_of_the_reference_answer_write_its_formula():
    assert check.compose(BLOCKS) == FORMULA


def test_the_hint_answer_is_the_reference_answer():
    (answer,) = get_hint(26).answers
    assert (answer.fx, answer.fy) == FORMULA
    assert list(answer.blocks) == BLOCKS


def test_the_reference_answer_arrives_through_the_wormhole():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.outcome is Outcome.REACHED and flight.teleports == 1 and flight.bounces == 0


def test_the_reference_answer_falls_into_the_black_hole_then_swings_under_the_column():
    path = list(check.fly(LEVEL, *FORMULA).trail)
    jump = next(i for i in range(1, len(path)) if abs(path[i][0] - path[i - 1][0]) > 2)
    assert path[jump - 1][1] < path[jump - 10][1]               # falling as it goes in
    after = path[jump:]
    assert min(y for x, y in after if -1 < x < 2) < -3.5        # well under the column's foot
    assert after[-1][1] > 2.5                                   # up at the planet


# --- criterion 2: constant forces -----------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: the wormhole is the key element --------------------------------------------
def test_the_wormhole_is_the_key_element():
    assert check.without_key_element(LEVEL)[0] == "wormhole"


def test_the_wall_closes_every_way_but_the_wormhole():
    assert not check.open_way(NO_HOLE)


def test_no_answer_tried_arrives_without_the_wormhole():
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS, 300)
    assert check.answers_that_arrive(NO_HOLE, answers) == []
    assert len(check.answers_that_arrive(LEVEL, answers)) > 5          # the set does hold answers


# --- criteria 4 and 6: simpler answers and random ones ----------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive():
    # The full grid (13,267,701 single blocks, every 4th slider step): none arrives either.
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and found == []


def test_no_clockwise_swirl_of_a_finer_grid_arrives():
    # Up to round 9 clockwise Swirls went up into the black hole from below; the guard stops them.
    swirls = check.grid("swirl", {"direction": "cw"}, a=check.slider("swirl", "a", 16),
                        b=check.slider("swirl", "b", 16), sx=check.slider("swirl", "sx", 16),
                        sy=check.slider("swirl", "sy", 16))
    assert check.arrivals(LEVEL, [swirls]) == []


ROUND_9_SWIRLS = [  # clockwise Swirls that went up into the black hole from below and arrived in round 9
    ("6.25(y + 6)", "-3.05(x - 8)"), ("9.25(y + 8.8)", "-9.45(x - 6.4)"), ("8.85(y + 9.2)", "-8.25(x - 9.2)"),
    ("1.25(y + 8.4)", "-1.05(x - 9.2)"), ("7.65(y + 5.6)", "-3.25(x - 8)"),
]


def test_the_guard_under_the_black_hole_turns_back_the_swirls_of_round_9():
    assert not any(check.fly(LEVEL, fx, fy).outcome is Outcome.REACHED for fx, fy in ROUND_9_SWIRLS)


def test_random_answers_hardly_ever_arrive():
    found = check.answers_that_arrive(LEVEL, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- criteria 5 and 7: small changes, spare time -------------------------------------------
def test_half_of_the_neighbours_of_the_reference_answer_arrive():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(BLOCKS)]
    assert len(near) == 10 and 2 * sum(near) >= len(near)


def test_the_reference_answer_has_a_second_to_spare():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.time <= LEVEL.time_limit - check.SPARE_SECONDS


# --- criterion 8: the difficulty index ----------------------------------------------------------
def test_the_index_lies_between_first_extratime_and_first_unbound():
    score = difficulty_index.section_score(LEVEL, HintAnswer(*FORMULA, blocks=tuple(BLOCKS)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 2, 0, 1, 0)
    assert 4.0 <= difficulty_index.level_index([score.total]) <= 5.3          # 5.30


# --- rewards and ship -----------------------------------------------------------------------------------
def test_jump_start_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(26) == 240


def test_jump_start_flies_the_ship_of_its_number():
    assert default_ship_id(26) == "ship08"


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_jump_start_has_a_name_in_every_language(language):
    from vector_drift import i18n
    assert "Jump Start" in i18n._CATALOGS[language]


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_hint_of_jump_start_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = [*get_hint(26).steps, get_hint(26).answer_note]
    assert [text for text in texts if text not in catalog] == []
