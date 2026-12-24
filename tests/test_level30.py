"""Homecoming (id 30, the last level, after Grand Tour): the field blocks and the key elements in three new pairs.

The grids here are thin; tools/check_level_design.py --level 30 flies the full
ones (see docs/level-design-notes.md).
"""

import math
from dataclasses import replace

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift import config, data
from vector_drift.data import (LevelSpec, default_ship_id, get_level, level_number, section_count,
                               section_level)
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer, get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome
from vector_drift.pickups import SHOCKWAVE_BLAST_RADIUS, obstacles_hit_by_blast


LEVEL = get_level(30)
SECTION_1 = section_level(LEVEL, 0)
FORMULA_1 = ("1.5(y + 5)", "4(x + 3)")
BLOCKS_1 = [Block("ramp", {"target": "fx", "var": "y"}, {"c": -5.0, "k": 1.5}),
            Block("ramp", {"target": "fy", "var": "x"}, {"c": -3.0, "k": 4.0})]

SECTION_2 = section_level(LEVEL, 1)
FORMULA_2 = ("-(y + 2)", "2(x + 8) - 4((x - 1) + abs(x - 1))")
BLOCKS_2 = [Block("swirl", {"direction": "ccw"}, {"a": -8.0, "b": -2.0, "sx": 1.0, "sy": 2.0}),
            Block("switch", {"target": "fy", "var": "x", "side": "above"}, {"c": 1.0, "k": -4.0})]

SECTION_3 = section_level(LEVEL, 2)
FORMULA_3 = ("-(y + 2) + (-6 - x)", "x + 8 - 3((y + 1) + abs(y + 1))")
BLOCKS_3 = [Block("swirl", {"direction": "ccw"}, {"a": -8.0, "b": -2.0, "sx": 1.0, "sy": 1.0}),
            Block("pull", {"axis": "x"}, {"c": -6.0, "m": 0.0, "k": 1.0}),
            Block("switch", {"target": "fy", "var": "y", "side": "above"}, {"c": -1.0, "k": -3.0})]


# --- the level ------------------------------------------------------------------------------
def test_homecoming_is_a_fixed_three_section_level_at_the_end_of_the_campaign():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Homecoming"
    assert not is_dynamic_level(30) and section_count(LEVEL) == 3
    assert [level.id for level in data.LEVELS][-2:] == [21, 30]
    assert level_number(30) == len(data.LEVELS) == 30
    assert LEVEL.lives == 5
    assert {section.time_limit for section in LEVEL.sections} == {8.0}


def test_the_hint_answers_are_the_reference_answers():
    for k, (_level, formula, blocks) in enumerate(SCREENS):
        (answer,) = get_hint(30, k).answers
        assert (answer.fx, answer.fy) == formula
        assert list(answer.blocks) == blocks
        assert all(block.op == "+" for block in blocks)
        # Whole numbers and halves only.
        assert all(2 * value == int(2 * value) for block in blocks for value in block.params.values())


# --- section 1, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_one_write_its_formula():
    assert check.compose(BLOCKS_1) == FORMULA_1


def test_the_reference_answer_of_section_one_takes_the_unbound_and_arrives():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [event["kind"] for event in flight.pickup_events] == ["unbound"]


def test_section_one_turns_outside_the_map_below_the_wall():
    path = list(check.fly(SECTION_1, *FORMULA_1).trail)
    x, y = min(path, key=lambda p: p[1])
    assert y < -9 and 0 < x < 5                   # 7.5 m is the bottom edge, 3.2 the wall


# --- section 1, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_one():
    assert check.arrivals(SECTION_1, check.constant_pushes()) == []


# --- section 1, criterion 3: the Unbound -----------------------------------------------------------
BARE_1 = replace(SECTION_1, pickups=())


def test_the_wall_of_section_one_closes_every_way_inside_the_map():
    assert check.without_key_element(SECTION_1) == ("Unbound", BARE_1)
    assert not check.open_way(BARE_1)               # so the ship has to leave the map


def test_no_answer_tried_arrives_in_section_one_without_the_unbound():
    # The full check: 0 of 7,000 answers, 483 of them with the Unbound.
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS_1, 300)
    assert check.answers_that_arrive(BARE_1, answers) == []
    assert len(check.answers_that_arrive(SECTION_1, answers)) > 5       # the set does hold answers


# --- section 1, criteria 4 and 6: simpler answers and random ones ------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_one():
    # The full grid (13,267,701): none.
    size, found = check.single_blocks(SECTION_1, every=32)
    assert size > 3000 and found == []


def test_random_answers_hardly_ever_arrive_in_section_one():
    found = check.answers_that_arrive(SECTION_1, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 1, criteria 5 and 7: small changes, spare time ------------------------------------------
def test_half_of_the_neighbours_of_section_one_arrive():
    near = [check.arrives(SECTION_1, blocks) for blocks in check.neighbours(BLOCKS_1)]
    assert len(near) == 8 and 2 * sum(near) >= len(near)          # 6 of 8


def test_the_reference_answer_of_section_one_has_no_clock_to_beat():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.time <= SECTION_1.time_limit - 3               # 2.63 s of 8 s


# --- section 1, criterion 8: its part of the index -----------------------------------------------------
def test_section_one_scores_its_part_of_the_index():
    score = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 4, 1, 1, 0)
    assert 6 <= score.total <= 8                                   # 6.74


# --- section 2, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_two_write_its_formula():
    assert check.compose(BLOCKS_2) == FORMULA_2


def test_the_reference_answer_of_section_two_takes_the_wormhole_and_arrives():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0 and flight.teleports == 1


def test_section_two_needs_its_switch_behind_the_wormhole():
    # The Swirl alone gets through the wormhole too, and then leaves the map over the top edge.
    flight = check.fly(SECTION_2, *check.compose(BLOCKS_2[:1]))
    assert flight.outcome is Outcome.OUT_OF_BOUNDS and flight.teleports == 1
    assert flight.y > 7.5


# --- section 2, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_two():
    assert check.arrivals(SECTION_2, check.constant_pushes()) == []


# --- section 2, criterion 3: the wormhole ----------------------------------------------------------
BARE_2 = replace(SECTION_2, holes=())


def test_the_wall_of_section_two_closes_every_way_but_the_wormhole():
    assert check.without_key_element(SECTION_2) == ("wormhole", BARE_2)
    assert not check.open_way(BARE_2)


def test_no_answer_tried_arrives_in_section_two_without_the_wormhole():
    # The full check: 0 of 7,000 answers, 333 of them with the wormhole.
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS_2, 300)
    assert check.answers_that_arrive(BARE_2, answers) == []
    assert len(check.answers_that_arrive(SECTION_2, answers)) > 5       # the set does hold answers


# --- section 2, criteria 4 and 6: simpler answers and random ones ------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_two():
    # The full grid (13,267,701): none.
    size, found = check.single_blocks(SECTION_2, every=32)
    assert size > 3000 and found == []


def test_the_last_single_blocks_of_section_two_do_not_come_back():
    # The two Swirls of round 7 and one of the 15 of round 3.
    for direction, a, b, sx, sy in (("cw", -6.4, -8.8, 7.05, 6.65), ("cw", -4.8, -10.0, 1.45, 1.65),
                                    ("ccw", -3.2, -2.4, 8.65, 0.85)):
        assert not check.arrives(SECTION_2, [Block("swirl", {"direction": direction},
                                                   {"a": a, "b": b, "sx": sx, "sy": sy})])


def test_random_answers_hardly_ever_arrive_in_section_two():
    found = check.answers_that_arrive(SECTION_2, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 2, criteria 5 and 7: small changes, spare time ------------------------------------------
def test_every_neighbour_of_section_two_arrives():
    near = [check.arrives(SECTION_2, blocks) for blocks in check.neighbours(BLOCKS_2)]
    assert len(near) == 12 and all(near)


def test_the_reference_answer_of_section_two_has_no_clock_to_beat():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.time <= SECTION_2.time_limit - 3               # 3.12 s of 8 s


# --- section 2, criterion 8: its part of the index -----------------------------------------------------
def test_section_two_scores_more_than_section_one():
    one = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    two = difficulty_index.section_score(SECTION_2, HintAnswer(*FORMULA_2, blocks=tuple(BLOCKS_2)))
    assert (two.blocks, two.nz, two.frac, two.key, two.timed) == (2, 6, 0, 1, 0)
    assert two.total > one.total                                   # 6.90 and 6.74


# --- section 3, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_three_write_its_formula():
    assert check.compose(BLOCKS_3) == FORMULA_3
    assert all(len(line) <= 40 for line in FORMULA_3)


def test_the_reference_answer_of_section_three_takes_both_pickups_and_arrives():
    flight = check.fly(SECTION_3, *FORMULA_3)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [event["kind"] for event in flight.pickup_events] == ["shockwave", "shield", "shield_used"]


def test_section_three_flies_one_loop_to_the_ring():
    flight = check.fly(SECTION_3, *FORMULA_3)
    assert [event["kind"] for event in flight.pickup_events][:2] == ["shockwave", "shield"]
    path = list(flight.trail)
    assert min(y for _x, y in path) < -5 and max(x for x, _y in path) > 0.9     # round the big rock


# --- section 3, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_three():
    assert check.arrivals(SECTION_3, check.constant_pushes()) == []


# --- section 3, criterion 3: the Shockwave and the Shield -----------------------------------------------
def test_without_the_shockwave_section_three_is_closed_at_the_wall():
    # Neither the planet nor the Shield, which could pass one rock, can be reached.
    assert not check.open_way(replace(SECTION_3, pickups=()))
    (shield,) = [p for p in SECTION_3.pickups if p.kind == "shield"]
    assert not check.open_way(replace(SECTION_3, pickups=(), target_center=shield.center,
                                      target_radius=shield.radius))


def test_without_the_shield_section_three_is_closed_at_the_ring():
    # The Shockwave opens the wall, and not one rock of the ring or the big one.
    (wave,) = [p for p in SECTION_3.pickups if p.kind == "shockwave"]
    left, _hit = obstacles_hit_by_blast(wave.center, SHOCKWAVE_BLAST_RADIUS, SECTION_3.obstacles)
    assert len(SECTION_3.obstacles) - len(left) == 4
    assert all(rock.center[0] == -5.0 for rock in SECTION_3.obstacles if rock not in left)
    blasted = replace(SECTION_3, obstacles=tuple(left), pickups=())
    assert not check.open_way(blasted)
    (shield,) = [p for p in SECTION_3.pickups if p.kind == "shield"]
    assert check.open_way(replace(blasted, target_center=shield.center, target_radius=shield.radius))


def test_no_answer_tried_arrives_in_section_three_without_both_pickups():
    # The full check: 0 of 7,000 answers without either of them, 114 with both.
    answers = check.random_answers(200) + check.same_kind_answers(BLOCKS_3, 800)
    keys = check.without_key_elements(SECTION_3)
    assert [name for name, _bare in keys] == ["Shield", "Shockwave"]
    for _name, bare in keys:
        assert check.answers_that_arrive(bare, answers) == []
    assert len(check.answers_that_arrive(SECTION_3, answers)) > 5       # the set does hold answers


# --- section 3, criteria 4 and 6: simpler answers and random ones ------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_three():
    # The full grid (13,267,701): none.
    size, found = check.single_blocks(SECTION_3, every=32)
    assert size > 3000 and found == []


def test_random_answers_hardly_ever_arrive_in_section_three():
    found = check.answers_that_arrive(SECTION_3, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


def test_section_three_needs_each_of_its_blocks():
    for i in range(3):
        assert not check.arrives(SECTION_3, BLOCKS_3[:i] + BLOCKS_3[i + 1:])


# --- section 3, criteria 5 and 7: small changes, spare time ------------------------------------------
def test_most_neighbours_of_section_three_arrive():
    near = [check.arrives(SECTION_3, blocks) for blocks in check.neighbours(BLOCKS_3)]
    assert len(near) == 18 and sum(near) >= 0.6 * len(near)          # 17 of 18


def test_the_reference_answer_of_section_three_has_no_clock_to_beat():
    flight = check.fly(SECTION_3, *FORMULA_3)
    assert flight.time <= SECTION_3.time_limit - 3               # 4.46 s of 8 s


# --- criterion 8: the difficulty index -----------------------------------------------------------------
SCREENS = ((SECTION_1, FORMULA_1, BLOCKS_1), (SECTION_2, FORMULA_2, BLOCKS_2), (SECTION_3, FORMULA_3, BLOCKS_3))


def test_the_index_of_homecoming_rises_to_the_highest_of_the_campaign():
    scores = [difficulty_index.section_score(level, HintAnswer(*formula, blocks=tuple(blocks)))
              for level, formula, blocks in SCREENS]
    assert (scores[2].blocks, scores[2].nz, scores[2].frac, scores[2].key, scores[2].timed) == (3, 8, 0, 1, 0)
    one, two, three = (score.total for score in scores)
    assert 6 <= one <= two <= three                                  # 6.74, 6.90 and 8.81
    assert 8.8 <= three <= 10
    index = difficulty_index.level_index([one, two, three])
    assert 9.6 <= index <= 10.8                                      # 9.61; Rush Hour's 9.49 is next


# --- criterion 9: every screen has its own answer ----------------------------------------------------------
def test_each_section_of_homecoming_needs_its_own_answer():
    for k, (level, _formula, _blocks) in enumerate(SCREENS):
        for j, (_level, formula, _blocks) in enumerate(SCREENS):
            assert (check.fly(level, *formula).outcome is Outcome.REACHED) == (j == k)


def test_homecoming_reviews_the_blocks_and_the_key_elements():
    kinds = {block.kind for _level, _formula, blocks in SCREENS for block in blocks}
    assert kinds == {"ramp", "swirl", "switch", "pull"}               # four of the five
    elements = [name for level, _formula, _blocks in SCREENS for name, _bare in check.without_key_elements(level)]
    assert sorted(elements) == ["Shield", "Shockwave", "Unbound", "wormhole"]      # four of the five, each once


# --- the whole level: checkpoints, pans, win ----------------------------------------------------------------
def _discs(section):
    return ([(rock.center, rock.radius) for rock in section.obstacles]
            + [(pickup.center, pickup.radius) for pickup in section.pickups]
            + [(center, hole.radius) for hole in section.holes for center in (hole.black_center, hole.white_center)])


@pytest.mark.parametrize("k, pan", [(0, (16.1, 10.3)), (1, (17.0, -1.8))], ids=["pan1", "pan2"])
def test_the_strips_two_screens_of_homecoming_show_hold_only_the_checkpoint(k, pan):
    from vector_drift.data import section_shift
    dx, dy = section_shift(LEVEL, k)
    assert (dx, dy) == pytest.approx(pan)
    for section, sx, sy in ((LEVEL.sections[k], dx, dy), (LEVEL.sections[k + 1], -dx, -dy)):
        # The other screen's map, in this section's coordinates, touches nothing of it.
        for (x, y), r in _discs(section):
            assert abs(x - sx) - r > config.WORLD_HALF_W or abs(y - sy) - r > config.WORLD_HALF_H


@pytest.mark.usefixtures("pygame_display")
def test_homecoming_plays_through_both_checkpoints_to_the_win():
    from types import SimpleNamespace

    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 30
    scene = GameScene(manager)
    manager.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for k, expected in enumerate((PANNING, PANNING, ARRIVED)):
        section, formula, _blocks = SCREENS[k]
        assert scene.section_index == k and scene.level.start == section.start
        scene.editor.set_lines(list(formula))
        scene._on_text_change(scene.editor)
        scene._try_launch()
        flight = scene.flight
        assert (flight.x, flight.y) == section.start            # its own coordinates
        assert (flight.vx, flight.vy) == (0.0, 0.0)
        assert flight.max_steps * config.DT == pytest.approx(section.time_limit, abs=0.01)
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
    assert scene.section_index == 2 and scene.lives == LEVEL.lives
    assert scene.total_time == pytest.approx(2.63 + 3.12 + 4.46, abs=0.2)


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_homecoming_has_a_name_in_every_language(language):
    from vector_drift import i18n
    assert "Homecoming" in i18n._CATALOGS[language]


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_hints_of_homecoming_are_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = []
    for k in range(3):
        texts += [*get_hint(30, k).steps, get_hint(30, k).answer_note]
    assert [text for text in texts if text not in catalog] == []


# --- rewards and ship -----------------------------------------------------------------------------------
def test_homecoming_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(30) == 680


def test_homecoming_flies_the_first_ship_again():
    assert default_ship_id(30) == "ship01"               # there are 15 ships for the first 15 levels
