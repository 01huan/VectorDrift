"""Second Wind (id 28, Level 25, between Change of Course and Rush Hour): a Switch's kick without a clock, then an Extratime that the clock needs.

The grids here are thin; tools/check_level_design.py --level 28 --timed flies
the full ones (see docs/level-design-notes.md).
"""

import math
from dataclasses import replace

import pytest

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift import config
from vector_drift import data
from vector_drift.data import (LevelSpec, default_ship_id, get_level, level_number, section_count,
                               section_level)
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer, get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Outcome

LEVEL = get_level(28)
S1, S2 = LEVEL.sections
SECTION_1 = section_level(LEVEL, 0)
FORMULA_1 = ("-(x + 6) + abs(x + 6)", "-3y")
BLOCKS_1 = [Block("switch", {"target": "fx", "var": "x", "side": "below"}, {"c": -6.0, "k": 1.0}),
            Block("pull", {"axis": "y"}, {"c": 0.0, "m": 0.0, "k": 3.0})]

SECTION_2 = section_level(LEVEL, 1)
FORMULA_2 = ("1.5", "8(-3.5 - y)")
BLOCKS_2 = [Block("push", {}, {"fx": 1.5, "fy": 0.0}),
            Block("pull", {"axis": "y"}, {"c": -3.5, "m": 0.0, "k": 8.0})]


def pickup_time(level, formula):
    """When the flight first touches the level's Extratime, and the flight."""
    flight = check.fly(level, *formula)
    path = list(flight.trail)
    step = flight.time / (len(path) - 1)
    (px, py), reach = level.pickups[0].center, level.pickups[0].radius + 0.2
    return next(i * step for i, (x, y) in enumerate(path) if math.hypot(x - px, y - py) <= reach), flight


# --- the level ------------------------------------------------------------------------------
def test_second_wind_is_a_fixed_two_section_level_between_change_of_course_and_rush_hour():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "Second Wind"
    assert not is_dynamic_level(28) and section_count(LEVEL) == 2
    ids = [level.id for level in data.LEVELS]
    place = ids.index(28)
    assert ids[place - 1:place + 2] == [13, 28, 24]
    assert level_number(28) == 25
    assert LEVEL.lives == 5


def test_second_wind_uses_no_operator():
    for k in range(2):
        for answer in get_hint(28, k).answers:
            assert all(block.op == "+" for block in answer.blocks)


def test_the_hint_answers_are_the_reference_answers():
    for k, (formula, blocks) in enumerate(((FORMULA_1, BLOCKS_1), (FORMULA_2, BLOCKS_2))):
        (answer,) = get_hint(28, k).answers
        assert (answer.fx, answer.fy) == formula
        assert list(answer.blocks) == blocks


# --- section 1, criterion 1: the reference answer ----------------------------------------------
def test_the_blocks_of_section_one_write_its_formula():
    assert check.compose(BLOCKS_1) == FORMULA_1


def test_the_reference_answer_of_section_one_arrives_without_a_bounce():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0 and flight.pickup_events == []


def test_section_one_coasts_after_the_kick_over_the_pillar_and_under_the_column():
    flight = check.fly(SECTION_1, *FORMULA_1)
    path = list(flight.trail)
    step = flight.time / (len(path) - 1)
    after = [i for i, (x, _) in enumerate(path) if x > -5.9]
    speeds = [(path[i + 1][0] - path[i][0]) / step for i in after[:-1]]
    assert max(speeds) - min(speeds) < 0.01                      # one kick, then a steady speed
    top = max(range(len(path)), key=lambda i: path[i][1])
    bottom = min(range(top, len(path)), key=lambda i: path[i][1])
    assert path[top][1] > 3.5 and -4.5 < path[top][0] < -2.5      # over the pillar
    assert path[bottom][1] < -3.5 and 2 < path[bottom][0] < 4     # under the column


# --- section 1, criteria 2 and 3: constant forces, two blocks without a Switch --------------------
def test_no_constant_force_arrives_in_section_one():
    assert check.arrivals(SECTION_1, check.constant_pushes()) == []


def test_section_one_has_no_pickup_or_wormhole_to_take_away():
    assert check.without_key_element(SECTION_1) is None


def test_hardly_any_two_blocks_without_a_switch_arrive_in_section_one():
    # The full 20,000 of --without switch: two, F = (1.75(4y - x), 8.4(1 + 0.15x - y))
    # after 3 bounces and F = (4.1, -5.65(y + 0.6) + 9.4) after 2.
    answers = check.answers_without("switch", 2000)
    assert all(block.kind != "switch" for answer in answers for block in answer)
    assert check.answers_that_arrive(SECTION_1, answers) == []


# --- section 1, criteria 4 to 8 ------------------------------------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_one():
    # The full grid (13,267,701): none.
    size, found = check.single_blocks(SECTION_1, every=32)
    assert size > 3000 and found == []


def test_random_answers_hardly_ever_arrive_in_section_one():
    found = check.answers_that_arrive(SECTION_1, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


def test_half_of_the_neighbours_of_section_one_arrive():
    near = [check.arrives(SECTION_1, blocks) for blocks in check.neighbours(BLOCKS_1)]
    assert len(near) == 10 and 2 * sum(near) >= len(near)


def test_the_reference_answer_of_section_one_has_no_clock_to_beat():
    flight = check.fly(SECTION_1, *FORMULA_1)
    assert SECTION_1.time_limit >= 8 and flight.time <= SECTION_1.time_limit - check.SPARE_SECONDS


def test_section_one_scores_its_part_of_the_index():
    score = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    assert (score.blocks, score.nz, score.frac, score.key, score.timed) == (2, 3, 0, 0, 0)
    assert score.total < 6.9                  # 5.20; section 2 carries the level's index


# --- section 2, criterion 1: the reference answer, against the clock ---------------------------
def test_the_blocks_of_section_two_write_its_formula():
    assert check.compose(BLOCKS_2) == FORMULA_2


def test_the_reference_answer_of_section_two_takes_the_extratime_and_arrives():
    flight = check.fly(SECTION_2, *FORMULA_2)
    assert flight.outcome is Outcome.REACHED and flight.bounces == 0
    assert [event["kind"] for event in flight.pickup_events] == ["extratime"]


def test_the_extratime_of_section_two_is_taken_well_before_the_clock_runs_out():
    taken, _ = pickup_time(SECTION_2, FORMULA_2)
    assert SECTION_2.time_limit >= 3.5 and taken <= SECTION_2.time_limit - 0.8


def test_the_limit_of_section_two_is_too_short_for_the_same_path_at_full_strength():
    # Every force times 1.25 puts k at 10, the end of its slider: the same path, faster.
    flight = check.fly(replace(SECTION_2, pickups=(), time_limit=9.0), "1.875", "10(-3.5 - y)")
    assert flight.outcome is Outcome.REACHED and flight.time > SECTION_2.time_limit


# --- section 2, criterion 2: constant forces -----------------------------------------------------
def test_no_constant_force_arrives_in_section_two():
    assert check.arrivals(SECTION_2, check.constant_pushes()) == []


# --- section 2, criterion 3: the Extratime ---------------------------------------------------------------
BARE_2 = replace(SECTION_2, pickups=())


def test_the_extratime_of_section_two_fills_the_only_way():
    (pickup,) = SECTION_2.pickups
    assert pickup.kind == "extratime"
    assert not check.open_way(SECTION_2)            # no flight gets home without touching it
    assert check.open_way(BARE_2)                   # it is a gap, not a wall: only the clock needs it


def test_no_answer_tried_arrives_in_section_two_without_the_extratime():
    # --level 28 --timed: 0 of 7,000 answers like the reference one, 0 of the 13,267,701
    # single blocks and 0 of 20,000 answers of two blocks.
    answers = check.random_answers(1000, sizes=(2, 2)) + check.same_kind_answers(BLOCKS_2, 300)
    assert check.answers_that_arrive(BARE_2, answers) == []
    assert len(check.answers_that_arrive(SECTION_2, answers)) > 5       # the set does hold answers
    _size, found = check.single_blocks(BARE_2, every=32)
    assert found == []


def test_the_extratime_of_section_two_is_not_on_a_straight_way():
    # A rock on the bottom edge stands between the start and the gap.
    (sx, sy), (px, py) = SECTION_2.start, SECTION_2.pickups[0].center
    for side in (-0.65, -0.4, -0.2, 0.0, 0.2, 0.4, 0.65):
        for dx, dy in ((side, 0.0), (0.0, side)):
            fx, fy = px + dx - sx, py + dy - sy
            assert check.fly(SECTION_2, str(fx), str(fy)).pickup_events == []


# --- section 2, criteria 4 and 6: simpler answers and random ones ------------------------------------
def test_one_block_of_a_thin_grid_does_not_arrive_in_section_two():
    # The full grid (13,267,701): none.
    size, found = check.single_blocks(SECTION_2, every=32)
    assert size > 3000 and found == []


def test_the_rocks_of_rounds_7_and_8_turn_back_the_last_single_blocks():
    # The three single blocks of round 6, each after 9 bounces; the first one was
    # still left in round 7.
    for blocks in ([Block("pull", {"axis": "x"}, {"c": 1.6, "m": -5.0, "k": 8.85})],
                   [Block("swirl", {"direction": "ccw"}, {"a": -2.0, "b": -2.4, "sx": 4.85, "sy": 0.25})],
                   [Block("pull", {"axis": "x"}, {"c": -2.0, "m": -1.4, "k": 4.45})]):
        assert not check.arrives(SECTION_2, blocks)


def test_random_answers_hardly_ever_arrive_in_section_two():
    found = check.answers_that_arrive(SECTION_2, check.random_answers(200))
    assert len(found) < check.RANDOM_LIMIT * 200


# --- section 2, criteria 5 and 7: small changes, spare time ------------------------------------------
def test_half_of_the_neighbours_of_section_two_arrive():
    near = [check.arrives(SECTION_2, blocks) for blocks in check.neighbours(BLOCKS_2)]
    assert len(near) == 10 and 2 * sum(near) >= len(near)          # 8 of 10


def test_the_reference_answer_of_section_two_has_a_second_to_spare():
    flight = check.fly(SECTION_2, *FORMULA_2)
    limit = flight.max_steps * config.DT              # with the 3 s of the Extratime
    assert limit == pytest.approx(SECTION_2.time_limit + 3.0, abs=0.01)
    assert flight.time <= limit - check.SPARE_SECONDS


# --- criterion 8: the difficulty index ----------------------------------------------------------------
def test_the_index_of_second_wind_lies_between_change_of_course_and_rush_hour():
    one = difficulty_index.section_score(SECTION_1, HintAnswer(*FORMULA_1, blocks=tuple(BLOCKS_1)))
    two = difficulty_index.section_score(SECTION_2, HintAnswer(*FORMULA_2, blocks=tuple(BLOCKS_2)))
    assert (two.blocks, two.nz, two.frac, two.key, two.timed) == (2, 3, 2, 1, 1)
    assert one.total < two.total                                       # 5.20 and 7.60
    assert 7.3 <= difficulty_index.level_index([one.total, two.total]) <= 8.7     # 8.00


# --- the whole level: checkpoint, pan, win ----------------------------------------------------------------------
def test_each_section_of_second_wind_needs_its_own_answer():
    sections, formulas = (SECTION_1, SECTION_2), (FORMULA_1, FORMULA_2)
    for k, section in enumerate(sections):
        for j, formula in enumerate(formulas):
            assert (check.fly(section, *formula).outcome is Outcome.REACHED) == (j == k)


def test_the_strip_both_screens_of_second_wind_show_holds_only_the_checkpoint():
    from vector_drift.data import section_shift
    dx, dy = section_shift(LEVEL, 0)
    assert (dx, dy) == pytest.approx((16.9, 10.3))
    # Section 2's corner that section 1 also shows, in section 2's coordinates.
    left, bottom = -config.WORLD_HALF_W, -config.WORLD_HALF_H
    right, top = config.WORLD_HALF_W - dx, config.WORLD_HALF_H - dy
    for thing in (*S2.obstacles, *S2.pickups):
        (x, y), r = thing.center, thing.radius
        assert x - r > right or y - r > top or x + r < left or y + r < bottom
    for rock in S1.obstacles:                       # the same corner in section 1's coordinates
        (x, y), r = rock.center, rock.radius
        assert x + r < left + dx or y + r < bottom + dy


@pytest.mark.usefixtures("pygame_display")
def test_second_wind_plays_through_its_checkpoint_to_the_win():
    from types import SimpleNamespace

    import pygame

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import ARRIVED, FLIGHT, PANNING, GameScene

    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 28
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
        assert flight.max_steps * config.DT == pytest.approx(sections[k].time_limit, abs=0.01)  # no old bonus
        for _ in range(400):
            if scene.state != FLIGHT:
                break
            scene.update(0.05)
            assert all(math.isfinite(v) for v in (flight.x, flight.y, flight.vx, flight.vy))
        assert scene.state == expected                          # it never got stuck
        # A second to spare on each screen, the Extratime's 3 s included on the second.
        assert flight.time <= flight.max_steps * config.DT - 1
        for _ in range(400):
            if scene.state != PANNING:
                break
            scene.update(0.05)
            scene.draw(surface)
    assert scene.section_index == 1 and scene.lives == LEVEL.lives
    assert scene.total_time == pytest.approx(4.94 + 4.21, abs=0.2)


# --- translations -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_second_wind_has_a_name_in_every_language(language):
    from vector_drift import i18n
    assert "Second Wind" in i18n._CATALOGS[language]


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_hints_of_second_wind_are_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    texts = []
    for k in range(2):
        texts += [*get_hint(28, k).steps, get_hint(28, k).answer_note]
    assert [text for text in texts if text not in catalog] == []


# --- rewards and ship -----------------------------------------------------------------------------------
def test_second_wind_gives_the_xp_of_its_number():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(28) == 580


def test_second_wind_flies_the_first_ship_again():
    assert default_ship_id(28) == "ship01"              # there are 15 ships for the first 15 levels
