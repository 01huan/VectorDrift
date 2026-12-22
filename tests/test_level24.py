"""Rush Hour (id 24, between Change of Course and Back Door): three screens against the clock, each with an Extratime that is a must.

Section 1 gives one kick with a Switch and coasts under a wall and over a column,
section 2 drops through a shaft with a Pull toward a line that slopes down,
section 3 drops through a floor with a Swirl that a Pull holds back. The grids
here are thin; tools/check_level_design.py --level 24 --timed flies the full ones.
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

LEVEL = get_level(24)
SECTIONS = [section_level(LEVEL, k) for k in range(3)]
FORMULAS = [("1.5(-(x + 5) + abs(x + 5))", "5(-2 - y)"), ("1.5", "4(-3 - 0.5x - y)"),
            ("-1.5(y - 2)", "1.5(x - 1) + 5(2 - y)")]
BLOCKS = [[Block("pull", {"axis": "y"}, {"c": -2.0, "m": 0.0, "k": 5.0}),
           Block("switch", {"target": "fx", "var": "x", "side": "below"}, {"c": -5.0, "k": 1.5})],
          [Block("push", {}, {"fx": 1.5, "fy": 0.0}),
           Block("pull", {"axis": "y"}, {"c": -3.0, "m": -0.5, "k": 4.0})],
          [Block("swirl", {"direction": "ccw"}, {"a": 1.0, "b": 2.0, "sx": 1.5, "sy": 1.5}),
           Block("pull", {"axis": "y"}, {"c": 2.0, "m": 0.0, "k": 5.0})]]
EACH = pytest.mark.parametrize("k", range(len(SECTIONS)), ids=lambda k: f"section{k + 1}")


# --- the level ------------------------------------------------------------------------
def test_rush_hour_is_a_fixed_three_section_level_between_change_of_course_and_back_door():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Rush Hour"
    assert not is_dynamic_level(24) and section_count(LEVEL) == 3
    ids = [level.id for level in data.LEVELS]
    place = ids.index(24)
    assert ids[place - 1:place + 2] == [13, 24, 20]
    assert level_number(24) == 22
    assert LEVEL.lives == 5
    assert section_shift(LEVEL, 0) == pytest.approx((17.8, 0.8))
    assert section_shift(LEVEL, 1) == pytest.approx((17.6, 3.8))


@EACH
def test_no_rock_overlaps_the_extratime_the_target_or_the_ship(k):
    section = SECTIONS[k]
    for rock in section.obstacles:
        for center, radius in ((section.pickups[0].center, 0.45), (section.target_center, 1.0),
                               (section.start, SHIPS[LEVEL.ship_id].hull_radius)):
            assert not discs_overlap(rock.center, rock.radius, center, radius)


# --- criterion 1: the reference answers ---------------------------------------------------
@EACH
def test_the_blocks_of_the_reference_answer_write_its_formula(k):
    assert check.compose(BLOCKS[k]) == FORMULAS[k]


@EACH
def test_the_hint_answer_is_the_reference_answer(k):
    (answer,) = get_hint(24, k).answers
    assert (answer.fx, answer.fy) == FORMULAS[k]
    assert list(answer.blocks) == BLOCKS[k]


@EACH
def test_the_reference_answer_takes_the_extratime_and_arrives(k):
    flight = check.fly(SECTIONS[k], *FORMULAS[k])
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [e["kind"] for e in flight.pickup_events] == ["extratime"]
    assert flight.time > SECTIONS[k].time_limit             # it would have been too late


def test_the_reference_answer_of_section_one_coasts_after_the_kick():
    flight = check.fly(SECTIONS[0], *FORMULAS[0])
    path = list(flight.trail)
    steps = {round(b[0] - a[0], 9) for a, b in zip(path, path[1:-1]) if a[0] > -5}
    assert len(steps) == 1                                  # no push to the right any more


def test_the_reference_answer_of_section_two_goes_over_the_wall_then_far_down():
    path = list(check.fly(SECTIONS[1], *FORMULAS[1]).trail)
    assert max(y for _x, y in path) > 5 and min(y for _x, y in path) < -6


def test_the_reference_answer_of_section_three_comes_to_the_planet_from_below():
    path = list(check.fly(SECTIONS[2], *FORMULAS[2]).trail)
    assert max(y for _x, y in path) > 6 and path[-1][1] > path[-30][1]      # over the wall; rising
    assert min(y for x, y in path if x > 1) < -2


# --- criterion 2: constant forces --------------------------------------------------------------
@EACH
def test_no_constant_force_arrives(k):
    assert check.arrivals(SECTIONS[k], check.constant_pushes()) == []


# --- criterion 3: the Extratime -------------------------------------------------------------------
def _without(k):
    return replace(SECTIONS[k], pickups=())


@EACH
def test_the_extratime_fills_the_only_way(k):
    (pickup,) = SECTIONS[k].pickups
    assert pickup.kind == "extratime"
    assert not check.open_way(SECTIONS[k])          # no flight gets home without touching it
    assert check.open_way(_without(k))              # it is a gap, not a wall: only the clock needs it


@EACH
def test_no_answer_tried_arrives_without_the_extratime(k):
    bare = _without(k)
    answers = check.random_answers(1000, sizes=(2, 2)) + check.same_kind_answers(BLOCKS[k], 300)
    assert check.answers_that_arrive(bare, answers) == []
    assert len(check.answers_that_arrive(SECTIONS[k], answers)) > 5       # the set does hold answers
    _size, found = check.single_blocks(bare, every=32)
    assert found == []


@EACH
def test_the_limit_is_too_short_for_the_same_path_at_full_strength(k):
    # A field n times as strong flies the same path sqrt(n) times as fast; n is set by the
    # first slider that reaches its end.
    ends = {"k": 10.0, "sx": 10.0, "sy": 10.0, "fx": 10.0, "fy": 10.0}
    n = min(ends[name] / abs(value) for block in BLOCKS[k] for name, value in block.params.items()
            if name in ends and value)
    assert check.fly(SECTIONS[k], *FORMULAS[k]).time / n ** 0.5 > SECTIONS[k].time_limit


@EACH
def test_the_extratime_is_not_on_a_straight_way(k):
    (sx, sy), (px, py) = SECTIONS[k].start, SECTIONS[k].pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        for dx, dy in ((side, 0.0), (0.0, side)):
            fx, fy = px + dx - sx, py + dy - sy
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
    flight = check.fly(SECTIONS[k], *FORMULAS[k])
    limit = flight.max_steps * config.DT                    # with the 3 s of the Extratime
    assert limit == pytest.approx(SECTIONS[k].time_limit + 3.0, abs=0.01)
    assert flight.time <= limit - check.SPARE_SECONDS


# --- the sections apart from each other ---------------------------------------------------------------------------
def test_each_section_needs_its_own_answer():
    for k, section in enumerate(SECTIONS):
        for j, formula in enumerate(FORMULAS):
            assert (check.fly(section, *formula).outcome is Outcome.REACHED) == (j == k)


@EACH
def test_no_block_of_the_reference_answer_is_enough_alone(k):
    for block in BLOCKS[k]:
        assert not check.arrives(SECTIONS[k], [block])


# --- the game: checkpoints, pans, win ------------------------------------------------------------------
@pytest.mark.usefixtures("pygame_display")
def test_rush_hour_plays_through_its_checkpoints_to_the_win():
    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 24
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
        assert flight.pickup_events == []                       # nothing is left of the section before
        assert flight.max_steps * config.DT == pytest.approx(SECTIONS[k].time_limit, abs=0.01)  # no old bonus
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
    assert scene.total_time == pytest.approx(3.43 + 4.72 + 3.30, abs=0.2)


# --- rewards --------------------------------------------------------------------------------------------
def test_rush_hour_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(24) == 520


def test_rush_hour_flies_the_first_ship_again():
    assert default_ship_id(24) == "ship01"              # there are 15 ships for the first 15 levels


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_rush_hour_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = ["Rush Hour"]
    for k in range(3):
        texts += [*get_hint(24, k).steps, get_hint(24, k).answer_note]
    assert [text for text in texts if text not in catalog] == []
