"""A daily map carries its answer's blocks, and the maps themselves never change.

The pinned days were read from the generator before DailyMap had blocks:
adding them must not move a rock, a coin or the target, nor change the
answer of any day already played.
"""

from datetime import date, timedelta

import pytest

from vector_drift.daily_level import (daily_generator_version, daily_map, fallback_map,
                                      generate_daily)
from vector_drift.expr_parser import parse_expression
from vector_drift.field_blocks import Block, compose
from vector_drift.physics import ForceField

PLACE = 1e-9

PINNED = {
    date(2026, 11, 19): {
        "fx": "-3x - 3", "fy": "-0.5y - 0.5", "template": "two_axis",
        "start": (-8.0, 4.0), "target": (4.356305674926391, -5.5645202416351855),
        "rocks": [((-1.0773428557239573, -0.4471663840729123), 0.6),
                  ((7.318285824497892, 3.584915777826061), 0.8),
                  ((6.73549903710987, -6.121169144393307), 0.6),
                  ((-6.375278115969946, 0.038495027649417146), 0.6),
                  ((0.6444278793666758, 5.988204373285493), 0.6)],
        "coins": [(-6.854909169339476, -5.71433049329202)],
    },
    date(2026, 12, 1): {
        "fx": "1", "fy": "-y - 2", "template": "swing",
        "start": (-8.0, 0.0), "target": (1.1556249999999786, -2.8395800236793223),
        "rocks": [((-5.262592776273124, 0.11836368519509011), 0.8),
                  ((-2.4428079247546783, 5.779392782705893), 1.0),
                  ((0.32531128719868363, 6.41486167421387), 0.8)],
        "coins": [(-5.625625000000005, -3.143082175542358),
                  (-7.213541666666668, -1.3772704233426278)],
    },
    date(2026, 12, 18): {
        "fx": "0.5", "fy": "-2y + 2", "template": "swing",
        "start": (-8.0, 4.0), "target": (2.2266666666667145, -1.786430051924447),
        "rocks": [((-2.052770423807917, 0.39353461383565935), 0.6),
                  ((-6.980023471120473, -4.287854551368622), 1.0),
                  ((4.302278363580328, 0.6839044334981565), 0.8),
                  ((-2.1924066214320463, -6.613649675590766), 0.8),
                  ((3.265270874892085, 4.852841202340237), 0.6)],
        "coins": [(-4.091145833333343, 3.3116440480148213),
                  (-1.966840277777782, 3.362310346340518)],
    },
}

POINTS = ((0.0, 0.0), (-8.0, 4.0), (5.5, -3.25), (-11.0, -6.5), (12.0, 7.0),
          (3.3, 1.1), (-2.7, 6.2), (9.4, -0.6))


def _close(point, expected):
    return point == pytest.approx(expected, abs=PLACE, rel=0)


@pytest.mark.parametrize("day", sorted(PINNED), ids=str)
def test_pinned_days_build_the_same_map(day):
    expected = PINNED[day]
    daily = generate_daily(day)
    level = daily.level
    assert not daily.is_fallback
    assert daily_generator_version(day) == 1
    assert (daily.fx, daily.fy, daily.template) == (expected["fx"], expected["fy"],
                                                    expected["template"])
    assert _close(level.start, expected["start"])
    assert _close(level.target_center, expected["target"])
    assert len(level.obstacles) == len(expected["rocks"])
    for rock, (center, radius) in zip(level.obstacles, expected["rocks"]):
        assert _close(rock.center, center) and rock.radius == radius
    assert len(level.pickups) == len(expected["coins"])
    for coin, center in zip(level.pickups, expected["coins"]):
        assert _close(coin.center, center)


def _same_force(blocks, fx, fy):
    bx, by = compose(blocks)
    composed = ForceField.from_exprs(parse_expression(bx), parse_expression(by))
    answer = ForceField.from_exprs(parse_expression(fx), parse_expression(fy))
    for x, y in POINTS:
        (ax, ay), (cx, cy) = composed.at(x, y), answer.at(x, y)
        if abs(ax - cx) >= 1e-9 or abs(ay - cy) >= 1e-9:
            return False
    return True


DAYS = [date(2026, 11, 19) + timedelta(days=n) for n in range(60)]


@pytest.mark.parametrize("chunk", [DAYS[i:i + 10] for i in range(0, 60, 10)],
                         ids=lambda days: f"{days[0]}..{days[-1]}")
def test_a_daily_map_carries_blocks_that_fly_its_answer(chunk):
    for day in chunk:
        daily = daily_map(day)
        assert daily.blocks, day
        assert all(isinstance(block, Block) for block in daily.blocks)
        assert _same_force(daily.blocks, daily.fx, daily.fy), (day, daily.fx, daily.fy)


def test_the_fallback_map_carries_its_answers_blocks():
    daily = fallback_map(date(2026, 12, 18))
    assert [block.kind for block in daily.blocks] == ["push", "pull"]
    assert _same_force(daily.blocks, daily.fx, daily.fy)
