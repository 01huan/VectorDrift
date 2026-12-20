"""Grand Tour (id 21, right before Boomerang): a screen each for Ramp, Switch and an operator.

Section 1 flies a wall with a push that two Ramps turn from down to up, section 2
goes under one wall and over the next with two Switches, section 3 multiplies a
Pull by a Ramp and goes through a wormhole. The grids here are thin;
tools/check_level_design.py --level 21 flies the full ones.
"""

import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tools import check_level_design as check
from vector_drift import config, data
from vector_drift.data import (SHIPS, LevelSpec, default_ship_id, get_level, level_number,
                               section_count, section_level, section_shift)
from vector_drift.field_blocks import Block
from vector_drift.hints import get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome
from vector_drift.pickups import discs_overlap


def _push(fx, fy):
    return Block("push", {}, {"fx": fx, "fy": fy})


def _ramp(target, var, c, k, op="+"):
    return Block("ramp", {"target": target, "var": var}, {"c": c, "k": k}, op)


def _switch(c, k):
    """A vertical force that is on right of x = c."""
    return Block("switch", {"target": "fy", "var": "x", "side": "above"}, {"c": c, "k": k})


LEVEL = get_level(21)
SECTIONS = [section_level(LEVEL, k) for k in range(3)]
HULL = SHIPS[LEVEL.ship_id].hull_radius
FORMULAS = [("10 + 2y", "3(x + 4.5)"), ("1", "(x + 5) + abs(x + 5) - 4(x + abs(x))"),
            ("2", "-0.5y * (x + 9)")]
BLOCKS = [[_push(10.0, 0.0), _ramp("fx", "y", 0.0, 2.0), _ramp("fy", "x", -4.5, 3.0)],
          [_push(1.0, 0.0), _switch(-5.0, 1.0), _switch(0.0, -4.0)],
          [Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 0.5}),
           _ramp("fy", "x", -9.0, 1.0, "*"), _push(2.0, 0.0)]]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- the level ------------------------------------------------------------------------
def test_grand_tour_is_a_fixed_three_section_level_right_before_boomerang():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Grand Tour"
    assert not is_dynamic_level(21) and section_count(LEVEL) == 3
    ids = [level.id for level in data.LEVELS]
    place = ids.index(21)
    assert ids[place - 1:place + 2] == [13, 21, 14]
    assert level_number(21) == 20
    assert LEVEL.lives == 5


def test_starts_targets_clocks_and_the_wormhole():
    assert [(s.start, s.target_center) for s in SECTIONS] == [
        ((-8.1, 0.0), (5.7, 4.7)), ((-8.0, -6.5), (8.6, -1.0)), ((-8.6, -6.0), (8.7, -3.9))]
    assert {s.target_radius for s in SECTIONS} == {1.0} and {s.time_limit for s in SECTIONS} == {8.0}
    assert [[(h.black_center, h.white_center, h.radius) for h in s.holes] for s in SECTIONS] == [
        [], [], [((-2.2, 2.3), (3.0, 7.0), 0.5)]]
    assert all(s.pickups == () for s in SECTIONS)
    assert section_shift(LEVEL, 0) == pytest.approx((13.7, 11.2))
    assert section_shift(LEVEL, 1) == pytest.approx((17.2, 5.0))


def test_the_rocks():
    first = ([(0.0, y) for y in (7.5, 6.0, 4.5, 3.0, 1.5, 0.0, -1.6, -3.3, -5.0)] + [(1.5, -5.0), (-7.1, -3.1)])
    second = ([(-2.5, y) for y in (-4.0, -2.45, -0.9, 0.65, 2.2, 3.75, 5.3, 6.85)]
              + [(4.5, y) for y in (-6.5, -4.95, -3.4, -1.85, -0.3, 1.25, 2.8)] + [(6.0, 2.6)])
    third = ([(0.0, -7.5 + 1.5 * i) for i in range(11)]
             + [(-6.0, 0.5), (-5.0, 1.0), (-4.2, 2.2), (-3.1, 3.5), (-1.3, 3.6)]
             + [(-2.0, 0.5), (2.0, 4.8), (3.5, 5.3)])
    for section, expected in zip(SECTIONS, (first, second, third)):
        assert sorted(o.center for o in section.obstacles) == sorted(expected)
        assert {o.radius for o in section.obstacles} == {0.8}


@EACH
def test_no_rock_overlaps_the_wormhole_the_target_or_the_ship(k):
    section = SECTIONS[k]
    discs = [(section.target_center, 1.0), (section.start, HULL)]
    for hole in section.holes:
        discs += [(hole.black_center, hole.radius), (hole.white_center, hole.radius)]
    for rock in section.obstacles:
        for center, radius in discs:
            assert not discs_overlap(rock.center, rock.radius, center, radius)


# --- criterion 1: the reference answers ---------------------------------------------------
def test_the_blocks_of_the_reference_answers_write_their_formulas():
    assert [check.compose(blocks) for blocks in BLOCKS] == FORMULAS


@EACH
def test_the_hint_answer_is_the_reference_answer(k):
    (answer,) = get_hint(21, k).answers
    assert (answer.fx, answer.fy) == FORMULAS[k]
    assert list(answer.blocks) == BLOCKS[k]


def test_the_reference_answer_of_section_one_dives_under_the_wall():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    start, target = SECTIONS[0].start, SECTIONS[0].target_center
    assert min(y for _x, y in flight.trail) < min(start[1], target[1]) - 3


def test_the_reference_answer_of_section_two_flies_straight_then_under_then_over():
    flight = check.fly(SECTIONS[1], *FORMULAS[1])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    height = {wall: min(flight.trail, key=lambda p: abs(p[0] - wall))[1] for wall in (-5.5, -2.5, 4.5)}
    assert height[-5.5] == SECTIONS[1].start[1]         # no force up or down before the first line
    assert height[-2.5] < -5.2 and height[4.5] > 3.9


def test_the_reference_answer_of_section_three_swings_into_the_wormhole_and_down():
    flight = check.fly(SECTIONS[2], *FORMULAS[2])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0 and flight.teleports == 1
    right = [(x, y) for x, y, *_ in flight.trail if x > 0]
    (exit_x, exit_y) = SECTIONS[2].holes[0].white_center
    assert right[0] == (exit_x, exit_y) and max(y for _x, y in right) < exit_y + 0.6


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: a section without a key pickup needs its block, or its wormhole ----------------------------------
WITHOUT = ["ramp", "switch"]


@pytest.mark.parametrize("k", range(len(WITHOUT)), ids=lambda k: f"section{k + 1}")
def test_hardly_any_answer_without_the_block_of_the_section_arrives(k):
    answers = check.answers_without(WITHOUT[k], 400)
    assert all(block.kind != WITHOUT[k] for answer in answers for block in answer)
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) <= 1      # the full 20,000: at most 5


def test_the_rocks_of_section_three_close_every_way_but_the_wormhole():
    assert not check.open_way(replace(SECTIONS[2], holes=()))


def test_no_answer_tried_arrives_in_section_three_without_the_wormhole():
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS[2], 300)
    assert check.answers_that_arrive(replace(SECTIONS[2], holes=()), answers) == []
    assert len(check.answers_that_arrive(SECTIONS[2], answers)) > 5       # the set does hold answers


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
    for k, section in enumerate(SECTIONS):
        passed = [check.fly(section, *formula).outcome is Outcome.REACHED for formula in FORMULAS]
        assert passed == [i == k for i in range(3)]


def test_section_three_needs_the_product_not_the_sum():
    pull, ramp, push = BLOCKS[2]
    added = [pull, Block(ramp.kind, ramp.options, ramp.params), push]
    assert check.fly(SECTIONS[2], *check.compose(added)).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[2], *check.compose([pull, push])).outcome is not Outcome.REACHED


# --- the game: checkpoint, pan, win ------------------------------------------------------------------
@pytest.mark.usefixtures("pygame_display")
def test_grand_tour_plays_through_its_checkpoints_to_the_win():
    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 21
    scene = GameScene(manager)
    manager.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for k, expected in enumerate((PANNING, PANNING, ARRIVED)):
        assert scene.section_index == k and scene.level.start == SECTIONS[k].start
        scene.editor.set_lines(list(FORMULAS[k]))
        scene._on_text_change(scene.editor)
        scene._try_launch()
        flight = scene.flight
        assert (flight.x, flight.y) == SECTIONS[k].start        # its own coordinates
        assert (flight.vx, flight.vy) == (0.0, 0.0)
        assert flight.teleports == 0
        for _ in range(400):
            if scene.state != FLIGHT:
                break
            scene.update(0.05)
            assert all(math.isfinite(v) for v in (flight.x, flight.y, flight.vx, flight.vy))
        assert scene.state == expected                          # it never got stuck
        for _ in range(400):
            if scene.state != PANNING:
                break
            scene.update(0.05)
            scene.draw(surface)
    assert scene.section_index == 2 and scene.lives == LEVEL.lives
    assert scene.total_time == pytest.approx(2.73 + 5.80 + 3.33, abs=0.2)


# --- rewards --------------------------------------------------------------------------------------------
def test_grand_tour_gives_level_twenty_xp():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(21) == 480


def test_grand_tour_flies_the_first_ship_again():
    assert default_ship_id(21) == "ship01"              # there are 15 ships for the first 15 levels


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_grand_tour_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = ["Grand Tour"]
    for k in range(3):
        texts += [*get_hint(21, k).steps, get_hint(21, k).answer_note]
    assert [text for text in texts if text not in catalog] == []
