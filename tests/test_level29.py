"""Plan B (id 29, between New Horizon and Ascent): two screens that need different answers.

The sections live in module constants until both are done. The grids here are
thin; tools/check_level_design.py flies the full ones (see docs/level-design-notes.md).
"""

import math

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift import config
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_29_SECTION_1 as S1
from vector_drift.data_levels import _LEVEL_29_SECTION_2 as S2
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer
from vector_drift.physics import Outcome


def screen(section):
    return LevelSpec(id=29, name="Plan B", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles)


SECTION_1 = screen(S1)
FORMULA_1 = ("-1", "-3y")
BLOCKS_1 = [Block("push", {}, {"fx": -1.0, "fy": 0.0}),
            Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 3.0})]

SECTION_2 = screen(S2)
FORMULA_2 = ("-y", "2(x - 7)")
BLOCKS_2 = [Block("swirl", {"direction": "ccw"}, {"a": 7.0, "b": 0.0, "sx": 1.0, "sy": 2.0})]


# --- section 1, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_one_write_its_formula():
    assert check.compose(BLOCKS_1) == FORMULA_1


def test_the_reference_answer_of_section_one_arrives_without_a_bounce():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0


def test_section_one_goes_under_the_column_and_over_the_pillar():
    path = list(check.fly(SECTION_1, *FORMULA_1).trail)
    bottom = min((p for p in path if p[0] > 4), key=lambda p: p[1])
    top = max((p for p in path if p[0] < 4), key=lambda p: p[1])
    assert bottom[1] < -3 and 5 < bottom[0] < 8            # one Swirl cannot turn left here
    assert top[1] > 3 and 0 < top[0] < 3                   # and right here


# --- section 1, criteria 2 and 3: constant forces, two blocks without a Pull ---------------------
def test_no_constant_force_arrives_in_section_one():
    assert check.arrivals(SECTION_1, check.constant_pushes()) == []


def test_hardly_any_two_blocks_without_a_pull_arrive_in_section_one():
    # The full 20,000 of --without pull: one, F = (-2.5, 0.1 - 5.5(y + 1.3)) after 2 bounces.
    answers = check.answers_without("pull", 2000)
    assert all(block.kind != "pull" for answer in answers for block in answer)
    assert check.answers_that_arrive(SECTION_1, answers) == []


def test_section_one_has_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(SECTION_1) is None


# --- section 1, criteria 4 and 6: simpler answers and random ones -----------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_one():
    # The full grid (13,267,701): two Swirls, after 24 and 22 bounces.
    size, found = check.single_blocks(SECTION_1, every=32)
    assert size > 3000 and found == []


def test_random_answers_hardly_ever_arrive_in_section_one():
    found = check.answers_that_arrive(SECTION_1, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 1, criteria 5 and 7: small changes, spare time ------------------------------------------
def test_every_neighbour_of_section_one_arrives():
    near = [check.arrives(SECTION_1, blocks) for blocks in check.neighbours(BLOCKS_1)]
    assert len(near) == 10 and all(near)


def test_the_reference_answer_of_section_one_has_no_clock_to_beat():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert 8 <= SECTION_1.time_limit <= 10
    assert flight.time <= SECTION_1.time_limit - 3               # 5.68 s of 9 s


# --- section 1, criterion 8: its part of the index -----------------------------------------------------
def test_section_one_scores_between_a_first_screen_and_an_ascent():
    score = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 2, 0, 0, 0)
    assert 3.8 <= score.total <= 5.1                              # 4.54


# --- section 2, criterion 1: the reference answer ----------------------------------------------
def test_the_block_of_section_two_writes_its_formula():
    assert check.compose(BLOCKS_2) == FORMULA_2


def test_the_reference_answer_of_section_two_arrives_without_a_bounce():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0


def test_section_two_goes_over_the_big_rock():
    path = list(check.fly(SECTION_2, *FORMULA_2).trail)
    assert max(y for x, y in path if 0 < x < 3) > 4


# --- section 2, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_two():
    assert check.arrivals(SECTION_2, check.constant_pushes()) == []


# --- section 2, criterion 3: two blocks without a Swirl ------------------------------------------
def test_hardly_any_two_blocks_without_a_swirl_arrive_in_section_two():
    # The full 20,000 of --without swirl: two, F = (-7.5, 8.1(-8.2 + 1.1x - y)) after
    # 5 bounces and F = (-8.3(x - 1), 10(-1.6 + 0.6x - y)) after 2.
    answers = check.answers_without("swirl", 2000)
    assert all(block.kind != "swirl" for answer in answers for block in answer)
    assert check.answers_that_arrive(SECTION_2, answers) == []


def test_section_two_has_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(SECTION_2) is None


# --- section 2, criteria 4 and 6: simpler answers and random ones -----------------------------------
def test_only_swirls_arrive_among_the_single_blocks_of_section_two():
    # One Swirl is the answer here, so single Swirls may arrive, but not many: 343 of
    # the 879,476 single blocks with every 8th slider step (2,600 allowed), and no
    # Push and no Pull of the full grid (262,701).
    size, found = check.single_blocks(SECTION_2, every=32)
    assert size > 3000 and len(found) <= 16
    assert {blocks[0].kind for blocks in found} <= {"swirl"}


def test_random_answers_hardly_ever_arrive_in_section_two():
    found = check.answers_that_arrive(SECTION_2, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 2, criteria 5 and 7: small changes, spare time ------------------------------------------
def test_every_neighbour_of_section_two_arrives():
    near = [check.arrives(SECTION_2, blocks) for blocks in check.neighbours(BLOCKS_2)]
    assert len(near) == 8 and all(near)


def test_the_reference_answer_of_section_two_has_no_clock_to_beat():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert 8 <= SECTION_2.time_limit <= 10
    assert flight.time <= SECTION_2.time_limit - 3               # 3.87 s of 9 s


# --- criterion 8: the difficulty index -----------------------------------------------------------------
def test_the_index_of_plan_b_lies_between_new_horizon_and_ascent():
    one = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    two = difficulty_index.section_score(SECTION_2, HintAnswer(*FORMULA_2, blocks=tuple(BLOCKS_2)))
    assert (two.blocks, two.nz, two.frac, two.key, two.timed) == (1, 3, 0, 0, 0)
    assert 3.8 <= max(one.total, two.total) <= 5.1                       # 4.54 and 4.20
    assert 4.2 <= difficulty_index.level_index([one.total, two.total]) <= 5.5     # 4.94


# --- criterion 9: a new section is a new map -------------------------------------------------------------
def test_each_section_of_plan_b_needs_its_own_answer():
    sections, formulas = (SECTION_1, SECTION_2), (FORMULA_1, FORMULA_2)
    for k, section in enumerate(sections):
        for j, formula in enumerate(formulas):
            assert (check.fly(section, *formula).outcome is Outcome.REACHED) == (j == k)


def test_the_sections_of_plan_b_use_different_kinds_of_blocks():
    assert {b.kind for b in BLOCKS_1}.isdisjoint(b.kind for b in BLOCKS_2)


# --- the whole level: checkpoint, pan, win ----------------------------------------------------------------------
def _plan_b():
    from vector_drift.data_models import multi_section_level
    return multi_section_level(id=29, name="Plan B", ship_id="ship01", sections=(S1, S2))


def test_the_strip_both_screens_of_plan_b_show_holds_only_the_checkpoint():
    from vector_drift.data import section_shift
    dx, dy = section_shift(_plan_b(), 0)
    assert (dx, dy) == pytest.approx((-16.8, -3.3))          # down and to the left
    # The part of section 2 that section 1 also shows, in section 2's coordinates.
    left, bottom = -config.WORLD_HALF_W - dx, -config.WORLD_HALF_H - dy
    for rock in S2.obstacles:
        (x, y), r = rock.center, rock.radius
        assert x + r < left or y + r < bottom
    for rock in S1.obstacles:                       # the same part in section 1's coordinates
        (x, y), r = rock.center, rock.radius
        assert x - r > config.WORLD_HALF_W + dx or y - r > config.WORLD_HALF_H + dy


@pytest.mark.usefixtures("pygame_display")
def test_plan_b_plays_through_its_checkpoint_to_the_win(monkeypatch):
    from types import SimpleNamespace

    import pygame

    from vector_drift import data
    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    level = _plan_b()
    if all(entry.id != 29 for entry in data.LEVELS):
        monkeypatch.setattr(data, "LEVELS", [*data.LEVELS, level])
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 29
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
        assert flight.max_steps * config.DT == pytest.approx(sections[k].time_limit, abs=0.01)
        for _ in range(400):
            if scene.state != FLIGHT:
                break
            scene.update(0.05)
            assert all(math.isfinite(v) for v in (flight.x, flight.y, flight.vx, flight.vy))
        assert scene.state == expected                          # it never got stuck
        assert flight.time <= flight.max_steps * config.DT - 1
        for _ in range(400):
            if scene.state != PANNING:
                break
            scene.update(0.05)
            scene.draw(surface)
    assert scene.section_index == 1 and scene.lives == level.lives
    assert scene.total_time == pytest.approx(5.68 + 3.87, abs=0.2)


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_plan_b_has_a_name_in_every_language(language):
    from vector_drift import i18n
    assert "Plan B" in i18n._CATALOGS[language]
