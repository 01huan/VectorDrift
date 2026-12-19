"""Version 2 of the daily generator: the template is drawn first, then its answer."""

import random
from datetime import date, timedelta

import pytest

from vector_drift import config, daily_level
from vector_drift.daily_level import (DAILY_SHIP, FIELD_REDRAWS, TEMPLATES_V2,
                                      build_candidate, constant_force_reaches,
                                      generate_daily, pick_route)
from vector_drift.expr_parser import parse_expression
from vector_drift.field_blocks import MAX_BLOCKS, compose
from vector_drift.physics import Flight, ForceField, Outcome

ORDER = ("swing", "side_swing", "two_axis", "parabola", "rotation", "slanted_swing",
         "slanted_side_swing", "switch_turn", "two_pulls")


def test_the_template_order_is_fixed():
    """rng.choice reads the order: only add at the end, never reorder."""
    assert tuple(TEMPLATES_V2) == ORDER


def test_every_template_draws_an_answer_of_its_own_name():
    for name, draw in TEMPLATES_V2.items():
        for seed in range(50):
            field = draw(random.Random(seed))
            assert field.template == name
            assert field == draw(random.Random(seed))


# --- The route ------------------------------------------------------------------------

def test_a_version_2_route_redraws_inside_the_template_drawn_first(monkeypatch):
    drawn = []

    def refuse(rng, field):
        drawn.append(field.template)

    monkeypatch.setattr(daily_level, "_draw_route_with", refuse)
    seen = set()
    for seed in range(30):
        drawn.clear()
        assert pick_route(random.Random(seed), redraws=7, version=2) is None
        assert len(drawn) == 7 and len(set(drawn)) == 1, seed
        assert drawn[0] == random.Random(seed).choice(ORDER), seed
        seen.add(drawn[0])
    assert seen == set(ORDER)


def test_a_version_2_route_is_the_first_one_the_rules_accept():
    for seed in range(10):
        route = pick_route(random.Random(seed), version=2)
        rng = random.Random(seed)
        draw = TEMPLATES_V2[rng.choice(tuple(TEMPLATES_V2))]
        tries = (daily_level._draw_route_with(rng, draw(rng)) for _ in range(FIELD_REDRAWS))
        assert route == next((found for found in tries if found is not None), None), seed


def test_version_1_stays_the_default_route():
    for seed in range(10):
        assert pick_route(random.Random(seed)) == pick_route(random.Random(seed), version=1)


# --- The daily map --------------------------------------------------------------------

DAY = date(2027, 1, 1)


@pytest.fixture
def version_2(monkeypatch):
    """Every day of these tests is a version 2 day."""
    monkeypatch.setattr(config, "DAILY_V2_FROM", "2026-01-01")


def test_the_same_day_gives_the_same_version_2_map(version_2):
    assert generate_daily(DAY) == generate_daily(DAY)


def test_a_day_is_built_by_its_own_version(monkeypatch):
    versions = []

    def build(rng, version):
        versions.append(version)

    monkeypatch.setattr(daily_level, "build_candidate", build)
    monkeypatch.setattr(config, "DAILY_MAX_ATTEMPTS", 1)
    monkeypatch.setattr(config, "DAILY_V2_FROM", DAY.isoformat())
    generate_daily(DAY - timedelta(days=1))
    generate_daily(DAY)
    assert versions == [1, 2]


def test_a_candidate_takes_its_route_from_the_version_asked_for():
    for seed in range(5):
        for version in (1, 2):
            candidate = build_candidate(random.Random(seed), version)
            if candidate is not None:
                assert candidate.route == pick_route(random.Random(seed), version=version)
    assert build_candidate(random.Random(3)) == build_candidate(random.Random(3), version=1)


# --- 120 days in a row ------------------------------------------------------------------

DAYS = [DAY + timedelta(days=n) for n in range(120)]
GRID = [(x, y) for x in (-12.0, -8.0, -2.5, 0.0, 3.0, 11.5) for y in (-7.0, -1.5, 0.0, 4.0)]


def _field(fx, fy):
    return ForceField.from_exprs(parse_expression(fx), parse_expression(fy))


@pytest.mark.parametrize("days", [DAYS[i:i + 10] for i in range(0, len(DAYS), 10)],
                         ids=lambda days: f"{days[0]}..{days[-1]}")
def test_every_version_2_day_is_solved_by_its_answer(days, version_2):
    for day in days:
        daily = generate_daily(day)
        assert not daily.is_fallback, day
        assert len(daily.fx) <= 60 and len(daily.fy) <= 60, day

        flight = Flight(_field(daily.fx, daily.fy), DAILY_SHIP, daily.level)
        while flight.running:
            flight.step()
        assert flight.outcome is Outcome.REACHED and flight.bounces == 0, (day, flight.outcome)
        assert not constant_force_reaches(daily.level), day

        assert 1 <= len(daily.blocks) <= MAX_BLOCKS, day
        answer, blocks = _field(daily.fx, daily.fy), _field(*compose(daily.blocks))
        for x, y in GRID:
            assert blocks.at(x, y) == pytest.approx(answer.at(x, y), abs=1e-9, rel=0), (day, x, y)
