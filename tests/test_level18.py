"""Winding Road (id 18, between Shortcut and Off the Map): a swing, then a turn.

Section 1 is a pull that swings from side to side while a push climbs, section
2 a swirl held back by a pull; both go through a closed wall with a Shield. The
grids here are thin; tools/check_level_design.py --level 18 flies the full ones.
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

LEVEL = get_level(18)
SECTIONS = [section_level(LEVEL, 0), section_level(LEVEL, 1)]
HULL = SHIPS[LEVEL.ship_id].hull_radius


def _pull(axis, k):
    return Block("pull", {"axis": axis}, {"c": 0.0, "m": 0.0, "k": k})


FORMULAS = [("-4x", "1.2"), ("-0.5y - 2x", "0.5x - 2y")]
BLOCKS = [[_pull("x", 4.0), Block("push", {}, {"fx": 0.0, "fy": 1.2})],
          [Block("swirl", {"direction": "ccw"}, {"a": 0.0, "b": 0.0, "sx": 0.5, "sy": 0.5}),
           _pull("x", 2.0), _pull("y", 2.0)]]
EACH = pytest.mark.parametrize("k", [0, 1], ids=["section1", "section2"])


def _without(k):
    return replace(SECTIONS[k], pickups=())


# --- the level ------------------------------------------------------------------------
def test_winding_road_is_a_fixed_two_section_level_between_shortcut_and_off_the_map():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Winding Road"
    assert not is_dynamic_level(18) and section_count(LEVEL) == 2
    ids = [level.id for level in data.LEVELS]
    place = ids.index(18)
    assert ids[place - 1:place + 2] == [10, 18, 11]
    assert level_number(18) == 17
    assert LEVEL.lives == 5


def test_starts_targets_clocks_and_shields():
    first, second = SECTIONS
    assert (first.start, first.target_center) == ((-6.0, -7.0), (6.0, 6.0))
    assert (second.start, second.target_center) == ((0.0, -6.0), (-4.6, -1.2))
    assert {s.target_radius for s in SECTIONS} == {1.0} and {s.time_limit for s in SECTIONS} == {8.0}
    assert [[(p.kind, p.center, p.radius) for p in s.pickups] for s in SECTIONS] == [
        [("shield", (-4.4, -2.4), 0.45)], [("shield", (-2.2, 4.9), 0.45)]]
    assert first.holes == second.holes == ()
    assert section_shift(LEVEL, 0) == (6.0, 12.0)


def test_the_rocks():
    def row(x, y, count, step=1.55):
        return [(round(x + step * i, 2), y) for i in range(count)]
    first = row(-10.65, -5.2, 8) + row(-10.55, -0.9, 14) + row(-1.25, 0.5, 8)
    second = ([(-1.6, round(-3.7 + 1.55 * i, 2)) for i in range(5)] + [(0.0, 2.3)]
              + row(-10.15, 1.2, 6) + row(-10.9, -3.7, 6))
    for section, expected in zip(SECTIONS, (first, second)):
        assert sorted(o.center for o in section.obstacles) == sorted(expected)
        assert {o.radius for o in section.obstacles} == {0.8}


@EACH
def test_no_rock_overlaps_the_shield_the_target_or_the_ship(k):
    section = SECTIONS[k]
    for rock in section.obstacles:
        for center, radius in ((section.pickups[0].center, 0.45), (section.target_center, 1.0),
                               (section.start, HULL)):
            assert not discs_overlap(rock.center, rock.radius, center, radius)


# --- criterion 3: the Shield --------------------------------------------------------------
@EACH
def test_the_rocks_close_every_way_to_the_target(k):
    assert not check.open_way(_without(k))          # so only a Shield gets a ship through


@EACH
def test_no_answer_tried_arrives_without_the_shield(k):
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(_without(k), answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 10


# --- criteria 1, 5 and 7: the reference answers ---------------------------------------------
@EACH
def test_the_reference_answer_passes_one_rock_and_arrives_with_time_to_spare(k):
    flight = check.fly(SECTIONS[k], *FORMULAS[k])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["shield", "shield_used"]
    assert flight.time <= SECTIONS[k].time_limit - check.SPARE_SECONDS


@EACH
def test_the_hint_answer_is_the_reference_answer(k):
    (answer,) = get_hint(18, k).answers
    assert (answer.fx, answer.fy) == FORMULAS[k]
    assert list(answer.blocks) == BLOCKS[k]


@EACH
def test_half_of_the_neighbours_of_the_reference_answer_arrive(k):
    near = [check.arrives(SECTIONS[k], blocks) for blocks in check.neighbours(BLOCKS[k])]
    assert 2 * sum(near) >= len(near) >= 10


def test_each_section_needs_its_own_answer():
    assert {b.kind for b in BLOCKS[0]} != {b.kind for b in BLOCKS[1]}
    assert check.fly(SECTIONS[0], *FORMULAS[1]).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *FORMULAS[0]).outcome is not Outcome.REACHED


def test_the_swirl_alone_flings_the_ship_out_and_the_pulls_alone_hit_the_rocks():
    swirl, *pulls = BLOCKS[1]
    assert check.fly(SECTIONS[1], *check.compose([swirl])).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *check.compose(pulls)).outcome is not Outcome.REACHED


# --- criteria 2, 4 and 6: simpler answers and random ones ----------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


@EACH
def test_one_block_of_a_thin_grid_does_not_arrive(k):
    size, found = check.single_blocks(SECTIONS[k], every=32)
    assert size > 3000 and found == []


@EACH
def test_random_answers_hardly_ever_arrive(k):
    found = check.answers_that_arrive(SECTIONS[k], check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- the game: checkpoint, pan, win ------------------------------------------------------------------
@pytest.mark.usefixtures("pygame_display")
def test_winding_road_plays_through_its_checkpoint_to_the_win():
    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 18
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
        assert flight.shield_remaining == 0.0                   # section 1's Shield is gone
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
    assert scene.total_time == pytest.approx(4.47 + 3.34, abs=0.15)


# --- rewards --------------------------------------------------------------------------------------------
def test_winding_road_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(18) == 420


def test_winding_road_flies_the_first_ship_again():
    assert default_ship_id(18) == "ship01"              # there are 15 ships for the first 15 levels


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_winding_road_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = ["Winding Road"]
    for k in (0, 1):
        texts += [*get_hint(18, k).steps, get_hint(18, k).answer_note]
    assert [text for text in texts if text not in catalog] == []
