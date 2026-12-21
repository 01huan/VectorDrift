"""tools/difficulty_index.py: how complex a reference answer is and how hard it is to hit by chance."""

import math

import pytest

from tools import difficulty_index as index
from vector_drift import data
from vector_drift.data import get_level, section_level
from vector_drift.hints import get_hint


def test_a_screen_scores_the_sum_of_its_weighted_parts():
    score = index.SectionScore(blocks=2, nz=3, frac=1, near=0.5, rand=0, key=1, timed=1)
    assert score.luck == 1.0
    assert score.total == pytest.approx(2 + 1.2 + 0.4 + 1.0 + 2.0 + 0.5 + 0.7)


def test_luck_is_zero_for_the_213_random_answers_of_first_drift():
    assert index.SectionScore(1, 1, 0, 1.0, 213, 0, 0).luck == pytest.approx(0.0)
    assert index.SectionScore(1, 1, 0, 1.0, 9, 0, 0).luck == pytest.approx(1 - 1 / math.log10(214))


def test_a_level_scores_its_hardest_screen_and_0_4_for_every_other_screen():
    assert index.level_index([3.0]) == 3.0
    assert index.level_index([4.0, 5.5, 5.0]) == 6.3


def test_a_coin_is_not_a_key_element_but_a_wormhole_is():
    assert not index.has_key(get_level(2))              # First Swirl has only a coin
    assert index.has_key(get_level(4))                  # First Wormhole
    assert index.has_key(get_level(5))                  # First Extratime


def test_a_quick_score_of_one_screen_has_every_part():
    level = section_level(get_level(15), 0)
    score = index.section_score(level, get_hint(15, 0).answers[0], count=100)
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 3, 0, 0, 0)
    assert 0.0 <= score.near <= 1.0 and 0 <= score.rand <= 100


def test_the_script_prints_one_level_with_its_parts(capsys):
    assert index.main(["--level", "1", "--quick", "--jobs", "1"]) == 0
    out = capsys.readouterr().out
    assert "First Drift" in out and "section 1: blocks 1, nz 1, frac 0" in out


def test_the_table_lists_levels_in_campaign_order_with_the_step_between_them():
    lines = []
    rows = [(level.id, [index.SectionScore(1, 1, 0, 1.0, 213, 0, 0)]) for level in data.LEVELS[:2]]
    index.table(rows, out=lines.append)
    assert data.LEVELS[0].name in lines[1] and data.LEVELS[1].name in lines[2]
    assert lines[2].rstrip().endswith("+0.00")


# --- the index of the levels it was defined on ----------------------------------------------------
@pytest.mark.parametrize("level_id, sections, expected", [
    (1, [1.40], 1.40),                      # First Drift
    (18, [5.90, 8.10], 8.50),               # Winding Road
    (24, [7.60, 7.80, 8.69], 9.49),         # Rush Hour
], ids=["First Drift", "Winding Road", "Rush Hour"])
def test_the_index_of_a_measured_level(level_id, sections, expected):
    scores = index.level_scores(level_id)
    assert [round(s.total, 2) for s in scores] == pytest.approx(sections, abs=0.005)
    assert index.level_index([s.total for s in scores]) == pytest.approx(expected, abs=0.005)
