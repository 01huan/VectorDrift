"""Breakthrough (id 23, between Ascent and Shortcut): a Ramp that a wormhole turns round, then a Shield.

Section 1 dives into a black hole and is pushed up again behind it by the same
two Ramps, section 2 takes a Shield at the bottom of a swing to get into a box. The
grids here are thin; tools/check_level_design.py --level 23 flies the full
ones.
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

LEVEL = get_level(23)
SECTIONS = [section_level(LEVEL, 0), section_level(LEVEL, 1)]
FORMULAS = [("y + 3", "1.5(x + 1)"), ("2", "-4y")]
BLOCKS = [[Block("ramp", {"target": "fx", "var": "y"}, {"c": -3.0, "k": 1.0}),
           Block("ramp", {"target": "fy", "var": "x"}, {"c": -1.0, "k": 1.5})],
          [Block("push", {}, {"fx": 2.0, "fy": 0.0}),
           Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 4.0})]]
KEYS = ["wormhole", "Shield"]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- the level ------------------------------------------------------------------------
def test_breakthrough_is_a_fixed_two_section_level_between_ascent_and_shortcut():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Breakthrough"
    assert not is_dynamic_level(23) and section_count(LEVEL) == 2
    ids = [level.id for level in data.LEVELS]
    place = ids.index(23)
    assert ids[place - 1:place + 2] == [9, 23, 10]
    assert level_number(23) == 17
    assert LEVEL.lives == 5
    assert section_shift(LEVEL, 0) == pytest.approx((15.1, 9.2))


@EACH
def test_no_rock_overlaps_the_key_element_the_target_or_the_ship(k):
    section = SECTIONS[k]
    discs = [(section.target_center, section.target_radius), (section.start, SHIPS[LEVEL.ship_id].hull_radius)]
    discs += [(p.center, p.radius) for p in section.pickups]
    discs += [(center, h.radius) for h in section.holes for center in (h.black_center, h.white_center)]
    for rock in section.obstacles:
        assert not any(discs_overlap(rock.center, rock.radius, *disc) for disc in discs)


# --- criterion 1: the reference answers ---------------------------------------------------
@EACH
def test_the_blocks_of_the_reference_answer_write_its_formula(k):
    assert check.compose(BLOCKS[k]) == FORMULAS[k]


@EACH
def test_the_hint_answer_is_the_reference_answer(k):
    (answer,) = get_hint(23, k).answers
    assert (answer.fx, answer.fy) == FORMULAS[k]
    assert list(answer.blocks) == BLOCKS[k]


def test_the_reference_answer_of_section_one_dives_through_the_wormhole_then_climbs():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0 and flight.teleports == 1
    behind = [y for x, y in flight.trail if x > -1]
    assert min(behind) < -4.5 and behind[-1] > 4        # down under the exit, then up


def test_the_reference_answer_of_section_two_swings_to_the_shield_then_into_the_box():
    flight = check.fly(SECTIONS[1], *FORMULAS[1])
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["shield", "shield_used"]
    assert max(y for x, y in flight.trail if x < -5) > 3.9          # high over the wall first


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: the key element -------------------------------------------------------------------
def _without(k):
    return replace(SECTIONS[k], pickups=(), holes=())


@EACH
def test_the_rocks_close_every_way_to_the_target(k):
    assert check.without_key_element(SECTIONS[k])[0] == KEYS[k]
    assert not check.open_way(_without(k))          # so only the key element gets a ship there


@EACH
def test_no_answer_tried_arrives_without_the_key_element(k):
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(_without(k), answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 5       # the set does hold answers


def test_the_shield_is_not_on_a_straight_way():
    # Every constant push toward the Shield's disc hits a rock first.
    (sx, sy), (px, py) = SECTIONS[1].start, SECTIONS[1].pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        fx, fy = px - sx, py + side - sy
        assert check.fly(SECTIONS[1], str(fx), str(fy)).pickup_events == []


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
    assert 2 * sum(near) >= len(near) >= 8


@EACH
def test_the_reference_answer_has_a_second_to_spare(k):
    assert SECTIONS[k].time_limit == 8.0
    assert check.fly(SECTIONS[k], *FORMULAS[k]).time <= SECTIONS[k].time_limit - check.SPARE_SECONDS


# --- what the parts do alone ---------------------------------------------------------------------------------------
def test_each_section_needs_its_own_answer():
    assert check.fly(SECTIONS[0], *FORMULAS[1]).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *FORMULAS[0]).outcome is not Outcome.REACHED


@EACH
def test_no_block_of_the_reference_answer_is_enough_alone(k):
    for block in BLOCKS[k]:
        assert not check.arrives(SECTIONS[k], [block])


# --- the game: checkpoint, pan, win ------------------------------------------------------------------
@pytest.mark.usefixtures("pygame_display")
def test_breakthrough_plays_through_its_checkpoint_to_the_win():
    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 23
    scene = GameScene(manager)
    manager.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for k, expected in enumerate((PANNING, ARRIVED)):
        assert scene.section_index == k and scene.level.start == SECTIONS[k].start
        scene.editor.set_lines(list(FORMULAS[k]))
        scene._on_text_change(scene.editor)
        scene._try_launch()
        flight = scene.flight
        assert (flight.x, flight.y) == SECTIONS[k].start        # its own coordinates
        assert (flight.vx, flight.vy) == (0.0, 0.0)
        assert flight.teleports == 0 and flight.pickup_events == []     # nothing is left of section 1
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
    assert scene.section_index == 1 and scene.lives == LEVEL.lives
    assert scene.total_time == pytest.approx(3.31 + 4.09, abs=0.15)


# --- rewards --------------------------------------------------------------------------------------------
def test_breakthrough_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(23) == 420


def test_breakthrough_flies_the_ship_of_its_number():
    assert default_ship_id(23) == "ship17"              # it is Level 17


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_breakthrough_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = ["Breakthrough"]
    for k in range(2):
        texts += [*get_hint(23, k).steps, get_hint(23, k).answer_note]
    assert [text for text in texts if text not in catalog] == []
