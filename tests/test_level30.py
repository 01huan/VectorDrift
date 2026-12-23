"""Homecoming (id 30, after Grand Tour): three screens that review the field blocks and the key elements in new pairs.

The sections live in module constants until all of them are done. The grids here
are thin; tools/check_level_design.py flies the full ones (see docs/level-design-notes.md).
"""

from dataclasses import replace

from tools import check_level_design as check
from tools import difficulty_index
from vector_drift.data import LevelSpec
from vector_drift.data_levels import _LEVEL_30_SECTION_1 as S1
from vector_drift.data_levels import _LEVEL_30_SECTION_2 as S2
from vector_drift.data_levels import _LEVEL_30_SECTION_3 as S3
from vector_drift.field_blocks import Block
from vector_drift.hints import HintAnswer
from vector_drift.physics import Outcome
from vector_drift.pickups import SHOCKWAVE_BLAST_RADIUS, obstacles_hit_by_blast


def screen(section):
    return LevelSpec(id=30, name="Homecoming", ship_id="ship01", start=section.start,
                     target_center=section.target_center, target_radius=section.target_radius,
                     time_limit=section.time_limit, obstacles=section.obstacles,
                     pickups=section.pickups, holes=section.holes)


SECTION_1 = screen(S1)
FORMULA_1 = ("1.5(y + 5)", "4(x + 3)")
BLOCKS_1 = [Block("ramp", {"target": "fx", "var": "y"}, {"c": -5.0, "k": 1.5}),
            Block("ramp", {"target": "fy", "var": "x"}, {"c": -3.0, "k": 4.0})]

SECTION_2 = screen(S2)
FORMULA_2 = ("-(y + 2)", "2(x + 8) - 4((x - 1) + abs(x - 1))")
BLOCKS_2 = [Block("swirl", {"direction": "ccw"}, {"a": -8.0, "b": -2.0, "sx": 1.0, "sy": 2.0}),
            Block("switch", {"target": "fy", "var": "x", "side": "above"}, {"c": 1.0, "k": -4.0})]

SECTION_3 = screen(S3)
FORMULA_3 = ("-(y + 2) + (-6 - x)", "x + 8 - 3((y + 1) + abs(y + 1))")
BLOCKS_3 = [Block("swirl", {"direction": "ccw"}, {"a": -8.0, "b": -2.0, "sx": 1.0, "sy": 1.0}),
            Block("pull", {"axis": "x"}, {"c": -6.0, "m": 0.0, "k": 1.0}),
            Block("switch", {"target": "fy", "var": "y", "side": "above"}, {"c": -1.0, "k": -3.0})]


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
