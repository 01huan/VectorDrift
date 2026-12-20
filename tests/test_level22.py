"""First Switch (id 22): a force that comes on only after a line.

The reference answer F = (2, 2 - 4(x + |x|)) flies straight over a wall, then
drops behind it. The grids here are thin; tools/check_level_design.py flies the
full ones.
"""

from tools import check_level_design as check
from vector_drift.data_levels import _LEVEL_22 as LEVEL
from vector_drift.field_blocks import Block
from vector_drift.physics import Outcome

FORMULA = ("2", "2 - 4(x + abs(x))")
ANSWER = [Block("push", {}, {"fx": 2.0, "fy": 2.0}),
          Block("switch", {"target": "fy", "var": "x", "side": "above"}, {"c": 0.0, "k": -4.0})]


# --- criterion 1: the reference answer ---------------------------------------------------
def test_the_reference_answer_is_a_push_with_a_switch():
    assert check.compose(ANSWER) == FORMULA


def test_the_reference_answer_flies_straight_over_the_wall_then_drops():
    flight = check.fly(LEVEL, *FORMULA)
    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0
    start_x, start_y = LEVEL.start
    before = [(x - start_x, y - start_y) for x, y in flight.trail if x < 0]
    assert len(before) > 200 and all(abs(dx - dy) < 1e-9 for dx, dy in before)     # a straight line
    assert max(y for _x, y in flight.trail) > 5 > 0 > flight.y                     # up, then far down


# --- criterion 2: constant forces --------------------------------------------------------------
def test_no_constant_force_arrives():
    assert check.arrivals(LEVEL, check.constant_pushes()) == []


# --- criterion 3: the Switch is needed ---------------------------------------------------------------
def test_two_blocks_without_a_switch_hardly_ever_arrive():
    # 4 of the full 20,000 do, all of them by bouncing; 5 are allowed.
    found = check.answers_that_arrive(LEVEL, check.answers_without("switch", 2000))
    assert len(found) <= 1


def test_the_push_alone_flies_over_the_wall_and_off_the_map():
    flight = check.fly(LEVEL, "2", "2")
    assert flight.outcome is Outcome.OUT_OF_BOUNDS and flight.x > 0 and flight.bounces == 0


def test_the_switch_line_stands_where_the_wall_is():
    wall = [o.center for o in LEVEL.obstacles if o.center[0] == 0.0]
    assert len(wall) == 6 and ANSWER[1].params["c"] == 0.0
