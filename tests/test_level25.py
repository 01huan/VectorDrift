"""Seesaw (id 25, to go between First Pull and First Blast): two Pulls, one on x and one on y.

The grids here are thin; the full ones are flown by hand with
tools/check_level_design.py (see docs/level-design-notes.md).
"""

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift.data_levels import _LEVEL_25 as LEVEL
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer
from vector_drift.physics import Outcome

FORMULA = ("-1 - x", "9(-1 - y)")
BLOCKS = [Block("pull", {"axis": "x"}, {"c": -1.0, "m": 0.0, "k": 1.0}),
          Block("pull", {"axis": "y"}, {"c": -1.0, "m": 0.0, "k": 9.0})]


# --- criterion 1: the reference answer ------------------------------------------------------
def test_the_blocks_of_the_reference_answer_write_its_formula():
    assert check.compose(BLOCKS) == FORMULA


def test_the_reference_answer_arrives_without_a_bounce():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0


# --- criterion 2: constant forces -----------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: no key element, so the Pull itself -----------------------------------------
def test_there_is_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(LEVEL) is None


def test_two_blocks_without_a_pull_do_not_arrive():
    # tools/check_level_design.py --level 25 --without pull flies 20,000 of them: none arrives.
    assert check.answers_that_arrive(LEVEL, check.answers_without("pull", 2000)) == []


# --- criteria 4 and 6: simpler answers and random ones ----------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive():
    # The full grid (13,267,701 single blocks, every 4th slider step): none arrives either.
    size, found = check.single_blocks(LEVEL, every=32)
    assert size > 3000 and found == []


def test_no_single_swirl_of_a_finer_grid_arrives():
    swirls = [check.grid("swirl", {"direction": d}, a=check.slider("swirl", "a", 16),
                         b=check.slider("swirl", "b", 16), sx=check.slider("swirl", "sx", 16),
                         sy=check.slider("swirl", "sy", 16)) for d in ("cw", "ccw")]
    assert all(check.arrivals(LEVEL, [batch]) == [] for batch in swirls)


def test_random_answers_hardly_ever_arrive():
    found = check.answers_that_arrive(LEVEL, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- criteria 5 and 7: small changes, spare time -------------------------------------------
def test_half_of_the_neighbours_of_the_reference_answer_arrive():
    near = [check.arrives(LEVEL, blocks) for blocks in check.neighbours(BLOCKS)]
    assert len(near) == 12 and 2 * sum(near) >= len(near)


def test_the_reference_answer_has_a_second_to_spare():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.time <= LEVEL.time_limit - check.SPARE_SECONDS


def test_the_reference_answer_goes_over_the_rock_under_the_column_and_up():
    path = list(check.fly(LEVEL, *FORMULA).trail)
    assert max(y for x, y in path if x < -3) > 2                # over the rock on the bottom edge
    assert min(y for x, y in path if 2 < x < 4) < -4            # under the hanging column
    assert path[-1][1] > path[-20][1]                           # rising into the planet


# --- criterion 8: the difficulty index ----------------------------------------------------------
def test_the_index_lies_between_first_pull_and_first_blast():
    score = difficulty_index.section_score(LEVEL, HintAnswer(*FORMULA, blocks=tuple(BLOCKS)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 4, 0, 0, 0)
    assert 5.0 <= difficulty_index.level_index([score.total]) <= 6.3          # 5.60


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_seesaw_has_a_name_in_every_language(language):
    from vector_drift import i18n
    assert "Seesaw" in i18n._CATALOGS[language]
