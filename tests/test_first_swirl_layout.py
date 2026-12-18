"""First Swirl (id 2) must be solved by a swirl, not by First Pull's trick.

The rocks around the centre block "push right at a constant Fx and pull
toward a horizontal line" answers, while both swirl answers still pass
cleanly and only the clockwise one collects the coin.
"""

import itertools
import math

import pytest

from vector_drift.data import SHIPS, get_level
from vector_drift.expr_parser import parse_expression
from vector_drift.physics import Flight, ForceField, Outcome

LEVEL_ID = 2
COUNTER_CLOCKWISE = ("-y", "x + 6")
CLOCKWISE = ("y", "-x - 6")


def fly(fx, fy):
    level = get_level(LEVEL_ID)
    field = ForceField.from_exprs(parse_expression(fx), parse_expression(fy))
    flight = Flight(field, SHIPS[level.ship_id], level)
    while flight.running:
        flight.step()
    return flight


def collected_money(flight):
    return any(event.get("kind") == "money" for event in flight.pickup_events)


@pytest.mark.parametrize("answer", [COUNTER_CLOCKWISE, CLOCKWISE])
def test_both_swirl_answers_reach_the_planet_without_a_bounce(answer):
    flight = fly(*answer)

    assert flight.outcome is Outcome.REACHED
    assert flight.bounces == 0


def test_only_the_clockwise_swirl_collects_the_coin():
    assert collected_money(fly(*CLOCKWISE))
    assert not collected_money(fly(*COUNTER_CLOCKWISE))


def test_first_pull_line_answers_almost_never_pass():
    passed = []
    for c, k, a in itertools.product(
        [1, 2, 3, 4, 5], [0.5, 1, 2], [a for a in range(-6, 7) if a]
    ):
        fx, fy = str(c), f"{a}-{k}*y"
        if fly(fx, fy).outcome is Outcome.REACHED:
            passed.append((fx, fy))

    assert len(passed) <= 2, passed


def test_rocks_keep_a_gap_and_are_mirrored_across_the_x_axis():
    obstacles = get_level(LEVEL_ID).obstacles

    for a, b in itertools.combinations(obstacles, 2):
        gap = math.dist(a.center, b.center) - a.radius - b.radius
        assert gap >= 0.2 - 1e-9, (a, b, gap)

    centers = {(o.center, o.radius) for o in obstacles}
    for (x, y), r in centers:
        if y == 0.0:
            continue
        assert ((x, -y), r) in centers
