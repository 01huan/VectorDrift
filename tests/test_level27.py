"""Leash (id 27, between Shortcut and Winding Road): a swing through a Shockwave's gap, then a Swirl that a Pull holds back.

The sections live in module constants until both are done. The grids here are
thin; tools/check_level_design.py flies the full ones (see docs/level-design-notes.md).
"""

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_27_SECTION_1 as S1
from vector_drift.data_levels import _LEVEL_27_SECTION_2 as S2
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer
from vector_drift.physics import Outcome

SECTION_1 = LevelSpec(id=27, name="Leash", ship_id="ship01", start=S1.start, target_center=S1.target_center,
                      target_radius=S1.target_radius, time_limit=S1.time_limit, obstacles=S1.obstacles,
                      pickups=S1.pickups, holes=S1.holes)
FORMULA_1 = ("1.5", "-4y")
BLOCKS_1 = [Block("push", {}, {"fx": 1.5, "fy": 0.0}),
            Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 4.0})]
SECTION_2 = LevelSpec(id=27, name="Leash", ship_id="ship01", start=S2.start, target_center=S2.target_center,
                      target_radius=S2.target_radius, time_limit=S2.time_limit, obstacles=S2.obstacles,
                      pickups=S2.pickups, holes=S2.holes)
FORMULA_2 = ("-(y - 1)", "x - 2 + 4(1 - y)")
BLOCKS_2 = [Block("swirl", {"direction": "ccw"}, {"a": 2.0, "b": 1.0, "sx": 1.0, "sy": 1.0}),
            Block("pull", {"axis": "y"}, {"c": 1.0, "m": 0.0, "k": 4.0})]


# --- section 1, criteria 1 to 3 -----------------------------------------------------------------
def test_the_blocks_of_section_one_write_its_formula():
    assert check.compose(BLOCKS_1) == FORMULA_1


def test_the_reference_answer_of_section_one_takes_the_shockwave_and_arrives():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [event["kind"] for event in flight.pickup_events] == ["shockwave"]


def test_no_constant_force_arrives_in_section_one():
    assert check.arrivals(SECTION_1, check.constant_pushes()) == []


def test_the_shockwave_is_the_key_element_of_section_one():
    what, without = check.without_key_element(SECTION_1)
    assert what == "Shockwave" and not check.open_way(without)


# --- section 1, criteria 4 to 8 ------------------------------------------------------------------
LUCKY_SINGLES_1 = (("-6.45(y - 9.6)", "5.85(x + 7.6)"),     # 25 bounces
                   ("-7.05(y - 4.4)", "7.25(x + 6.8)"),     # 12
                   ("-6.25(y - 6)", "7.25(x + 6.8)"))       # 11


def test_one_block_of_a_thin_grid_does_not_arrive_in_section_one():
    # The full grid (13,267,701): the three Swirls below (--lucky 5 allows them).
    size, found = check.single_blocks(SECTION_1, every=32)
    assert size > 3000 and found == []


def test_the_single_blocks_that_arrive_in_section_one_need_ten_bounces():
    for formula in LUCKY_SINGLES_1:
        flight = check.fly(SECTION_1, *formula)
        assert flight.outcome is Outcome.REACHED and flight.bounces >= 10, formula


def test_random_answers_hardly_ever_arrive_in_section_one():
    found = check.answers_that_arrive(SECTION_1, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


def test_half_of_the_neighbours_of_section_one_arrive():
    near = [check.arrives(SECTION_1, blocks) for blocks in check.neighbours(BLOCKS_1)]
    assert len(near) == 10 and 2 * sum(near) >= len(near)


def test_the_reference_answer_of_section_one_has_a_second_to_spare():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.time <= SECTION_1.time_limit - check.SPARE_SECONDS


def test_section_one_is_the_easier_screen():
    one = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    two = difficulty_index.section_score(SECTION_2, HintAnswer(*FORMULA_2, blocks=tuple(BLOCKS_2)))
    assert (one.blocks, one.nz, one.frac, one.key, one.timed) == (2, 2, 1, 1, 0)
    assert one.total < two.total              # 5.90 against 6.97


# --- section 2, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_two_write_its_formula():
    assert check.compose(BLOCKS_2) == FORMULA_2


def test_the_reference_answer_of_section_two_arrives_without_a_bounce():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0


def test_section_two_climbs_left_of_the_low_column_drops_between_and_rises_right_of_the_high_one():
    path = list(check.fly(SECTION_2, *FORMULA_2).trail)
    top = max(range(len(path)), key=lambda i: path[i][1])
    bottom = min(range(top, len(path)), key=lambda i: path[i][1])
    assert path[top][1] > 5 and path[top][0] < 0                 # over the low column
    assert path[bottom][1] < -4 and 0 < path[bottom][0] < 2      # under the high one
    drop = [x for x, y in path[top:bottom] if -2 < y < 3]
    assert max(drop) - min(drop) < 0.5                            # nearly straight down between them


# --- section 2, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_two():
    assert check.arrivals(SECTION_2, check.constant_pushes()) == []


# --- section 2, criterion 3: no key element, so the Swirl itself -------------------------------
def test_section_two_has_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(SECTION_2) is None


def test_hardly_any_two_blocks_without_a_swirl_arrive_in_section_two():
    # The full 20,000 of --without swirl: one, F = (-7.35(x - 1.1), -7.55(y + 1.3)).
    answers = check.answers_without("swirl", 2000)
    assert all(block.kind != "swirl" for answer in answers for block in answer)
    assert len(check.answers_that_arrive(SECTION_2, answers)) <= 1


# --- section 2, criteria 4 and 6: simpler answers and random ones -------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_two():
    # The full grid (13,267,701): one Pull on x, after 16 bounces (--lucky 5 allows it).
    size, found = check.single_blocks(SECTION_2, every=32)
    assert size > 3000 and found == []


def test_the_one_single_block_that_arrives_in_section_two_needs_ten_bounces():
    flight = check.fly(SECTION_2, "5.25(1.2 - 0.4y - x)", "0")
    assert flight.outcome is Outcome.REACHED and flight.bounces >= 10


def test_random_answers_hardly_ever_arrive_in_section_two():
    found = check.answers_that_arrive(SECTION_2, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 2, criteria 5 and 7: small changes, spare time ------------------------------------
def test_half_of_the_neighbours_of_section_two_arrive():
    near = [check.arrives(SECTION_2, blocks) for blocks in check.neighbours(BLOCKS_2)]
    assert len(near) == 14 and 2 * sum(near) >= len(near)


def test_the_reference_answer_of_section_two_has_a_second_to_spare():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.time <= SECTION_2.time_limit - check.SPARE_SECONDS


# --- section 2, criterion 8: its part of the index ------------------------------------------------
def test_section_two_scores_under_the_top_of_the_range():
    score = difficulty_index.section_score(SECTION_2, HintAnswer(*FORMULA_2, blocks=tuple(BLOCKS_2)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 6, 0, 0, 0)
    assert 6.2 <= score.total <= 7.5          # 6.97; the level adds 0.4 for its second section


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_leash_has_a_name_in_every_language(language):
    from vector_drift import i18n
    assert "Leash" in i18n._CATALOGS[language]


# --- the whole level: checkpoint, pan, win ----------------------------------------------------------------------
def _leash():
    from vector_drift.data_models import multi_section_level
    return multi_section_level(id=27, name="Leash", ship_id="ship01", sections=(S1, S2))


def test_each_section_of_leash_needs_its_own_answer():
    sections, formulas = (SECTION_1, SECTION_2), (FORMULA_1, FORMULA_2)
    for k, section in enumerate(sections):
        for j, formula in enumerate(formulas):
            assert (check.fly(section, *formula).outcome is Outcome.REACHED) == (j == k)


def test_the_strip_both_screens_show_holds_only_the_checkpoint():
    from vector_drift import config
    from vector_drift.data import section_shift
    level = _leash()
    dx, dy = section_shift(level, 0)
    assert (dx, dy) == pytest.approx((14.4, 11.3))
    # Section 2's corner that section 1 also shows, in section 2's coordinates.
    left, bottom = -config.WORLD_HALF_W, -config.WORLD_HALF_H
    right, top = config.WORLD_HALF_W - dx, config.WORLD_HALF_H - dy
    for rock in S2.obstacles:
        (x, y), r = rock.center, rock.radius
        assert x - r > right or y - r > top or x + r < left or y + r < bottom
    for rock in S1.obstacles:                       # the same corner in section 1's coordinates
        (x, y), r = rock.center, rock.radius
        assert x + r < left + dx or y + r < bottom + dy


@pytest.mark.usefixtures("pygame_display")
def test_leash_plays_through_its_checkpoint_to_the_win(monkeypatch):
    import math
    from types import SimpleNamespace

    import pygame

    from vector_drift import config, data
    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    level = _leash()
    if all(entry.id != 27 for entry in data.LEVELS):
        monkeypatch.setattr(data, "LEVELS", [*data.LEVELS, level])
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 27
    scene = GameScene(manager)
    manager.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    sections, formulas = (SECTION_1, SECTION_2), (FORMULA_1, FORMULA_2)
    for k, expected in enumerate((PANNING, ARRIVED)):
        assert scene.section_index == k and scene.level.start == sections[k].start
        scene.editor.set_lines(list(formulas[k]))
        scene._on_text_change(scene.editor)
        scene._try_launch()
        flight = scene.flight
        assert (flight.x, flight.y) == sections[k].start        # its own coordinates
        assert (flight.vx, flight.vy) == (0.0, 0.0)
        assert flight.pickup_events == []                       # nothing is left of the section before
        assert flight.max_steps * config.DT == pytest.approx(sections[k].time_limit, abs=0.01)
        for _ in range(400):
            if scene.state != FLIGHT:
                break
            scene.update(0.05)
            assert all(math.isfinite(v) for v in (flight.x, flight.y, flight.vx, flight.vy))
        assert scene.state == expected                          # it never got stuck
        assert flight.time <= sections[k].time_limit - 1        # a second to spare on each screen
        for _ in range(400):
            if scene.state != PANNING:
                break
            scene.update(0.05)
            scene.draw(surface)
    assert scene.section_index == 1 and scene.lives == level.lives
    assert scene.total_time == pytest.approx(4.51 + 4.17, abs=0.2)
