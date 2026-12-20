"""Back Door (id 20, between Change of Course and Boomerang): blast a gap, then come in from outside the map.

Section 1 is two Pulls that swing the ship through a Shockwave and then through
the gap it blasts, section 2 a Swirl held back by two Pulls that leaves the map
through an Unbound and comes back over the top edge. The grids here are thin;
tools/check_level_design.py --level 20 flies the full ones.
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


def _pull(axis, c, k):
    return Block("pull", {"axis": axis}, {"c": c, "m": 0.0, "k": k})


LEVEL = get_level(20)
SECTIONS = [section_level(LEVEL, 0), section_level(LEVEL, 1)]
HULL = SHIPS[LEVEL.ship_id].hull_radius
FORMULAS = [("-0.5x", "-4.5y"), ("-(y + 2) + 2(3 - x)", "x - 3 + 3(-2 - y)")]
BLOCKS = [[_pull("x", 0.0, 0.5), _pull("y", 0.0, 4.5)],
          [Block("swirl", {"direction": "ccw"}, {"a": 3.0, "b": -2.0, "sx": 1.0, "sy": 1.0}),
           _pull("x", 3.0, 2.0), _pull("y", -2.0, 3.0)]]
KEYS = ["shockwave", "unbound"]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


def _without(k):
    return replace(SECTIONS[k], pickups=())


# --- the level ------------------------------------------------------------------------
def test_back_door_is_a_fixed_two_section_level_between_change_of_course_and_boomerang():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Back Door"
    assert not is_dynamic_level(20) and section_count(LEVEL) == 2
    ids = [level.id for level in data.LEVELS]
    place = ids.index(20)
    assert ids[place - 1:place + 2] == [13, 20, 14]
    assert level_number(20) == 21
    assert LEVEL.lives == 5


def test_starts_targets_clocks_and_pickups():
    first, second = SECTIONS
    assert (first.start, first.target_center) == ((-8.0, -3.0), (7.5, 2.2))
    assert (second.start, second.target_center) == ((-9.0, -6.5), (-4.5, 4.2))
    assert {s.target_radius for s in SECTIONS} == {1.0} and {s.time_limit for s in SECTIONS} == {8.0}
    assert [[(p.kind, p.center, p.radius) for p in s.pickups] for s in SECTIONS] == [
        [("shockwave", (4.6, -2.8), 0.45)], [("unbound", (8.5, -3.2), 0.45)]]
    assert first.holes == second.holes == ()
    assert section_shift(LEVEL, 0) == (16.5, 8.7)


def test_the_rocks():
    first = ([(-4.0, -7.5 + 1.5 * i) for i in range(7)] + [(x, 0.0) for x in (2.3, 3.85, 5.4, 6.95, 8.5, 10.05)]
             + [(5.4, y) for y in (1.55, 3.1, 4.65, 6.2, 7.75)])
    second = ([(round(-9.9 + 1.55 * i, 2), 0.0) for i in range(14)] + [(7.0, y) for y in (1.5, 3.1, 4.7, 6.3)]
              + [(0.0, -4.2)])
    for section, expected in zip(SECTIONS, (first, second)):
        assert sorted(o.center for o in section.obstacles) == sorted(expected)
        assert {o.radius for o in section.obstacles} == {0.8}


@EACH
def test_no_rock_overlaps_the_pickup_the_target_or_the_ship(k):
    section = SECTIONS[k]
    for rock in section.obstacles:
        for center, radius in ((section.pickups[0].center, 0.45), (section.target_center, 1.0),
                               (section.start, HULL)):
            assert not discs_overlap(rock.center, rock.radius, center, radius)


# --- criterion 1: the reference answers ---------------------------------------------------
def test_the_blocks_of_the_reference_answers_write_their_formulas():
    assert [check.compose(blocks) for blocks in BLOCKS] == FORMULAS


@EACH
def test_the_hint_answer_is_the_reference_answer(k):
    (answer,) = get_hint(20, k).answers
    assert (answer.fx, answer.fy) == FORMULAS[k]
    assert list(answer.blocks) == BLOCKS[k]


def test_the_reference_answer_of_section_one_flies_through_the_gap_it_blasts():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    (blast,) = flight.pickup_events
    assert blast["kind"] == "shockwave" and len(blast["destroyed"]) == 4


def test_the_reference_answer_of_section_two_comes_back_over_the_top_edge():
    flight = check.fly(SECTIONS[1], *FORMULAS[1])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["unbound"]
    path = list(flight.trail)
    assert max(x for x, _y in path) < 17.5 and 8.0 < max(y for _x, y in path) < 9.0   # not far out
    crossing = [x for (x, y), (_x, later) in zip(path, path[1:]) if y > 7.5 >= later]
    assert len(crossing) == 1 and -10 < crossing[0] < 7.0       # left of the column


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: the key pickup ----------------------------------------------------------------------
@EACH
def test_the_rocks_close_every_way_to_the_target(k):
    assert [p.kind for p in SECTIONS[k].pickups] == [KEYS[k]]
    assert not check.open_way(_without(k))          # so only the pickup gets a ship there


@EACH
def test_no_answer_tried_arrives_without_the_pickup(k):
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(_without(k), answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 5       # the set does hold answers


@EACH
def test_the_pickup_is_not_on_a_straight_way(k):
    # Every constant push toward the pickup's disc hits a rock first.
    (sx, sy), (px, py) = SECTIONS[k].start, SECTIONS[k].pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        fx, fy = px - sx, py + side - sy
        assert check.fly(SECTIONS[k], str(fx), str(fy)).pickup_events == []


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
    assert check.fly(SECTIONS[0], *FORMULAS[1]).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *FORMULAS[0]).outcome is not Outcome.REACHED


def test_section_two_needs_both_the_swirl_and_the_pulls():
    swirl, *pulls = BLOCKS[1]
    assert check.fly(SECTIONS[1], *check.compose([swirl])).outcome is not Outcome.REACHED
    assert check.fly(SECTIONS[1], *check.compose(pulls)).outcome is not Outcome.REACHED


# --- the game: checkpoint, pan, win ------------------------------------------------------------------
@pytest.mark.usefixtures("pygame_display")
def test_back_door_plays_through_its_checkpoint_to_the_win():
    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 20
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
        assert not flight.unbound and flight.pickup_events == []    # nothing is left of section 1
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
    assert scene.total_time == pytest.approx(3.87 + 3.24, abs=0.15)


# --- rewards --------------------------------------------------------------------------------------------
def test_back_door_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(20) == 500


def test_back_door_flies_the_first_ship_again():
    assert default_ship_id(20) == "ship01"              # there are 15 ships for the first 15 levels


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_back_door_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = ["Back Door"]
    for k in (0, 1):
        texts += [*get_hint(20, k).steps, get_hint(20, k).answer_note]
    assert [text for text in texts if text not in catalog] == []
