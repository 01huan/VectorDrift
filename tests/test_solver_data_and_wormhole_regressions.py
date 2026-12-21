"""Regression tests for two public-API robustness fixes.

B2-NEW-05: ``solver.data.record_from_flight`` must never fabricate a
dimensionally wrong ``time`` from unrelated level fields.  It uses
``steps * dt`` when the caller supplies the timestep and the neutral ``0.0``
otherwise; ``evaluate_candidate`` passes its real ``dt`` and still overwrites
``record.time`` with the Flight's exact time.

B2-NEW-06: ``validation_checks._wormhole_checks`` must accept the 3-tuples
``random_level_rules.place_holes`` emits -- ``(black, white, radius)`` -- and
report malformed entries instead of raising on unpacking.
"""

import os
import random

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from vector_drift import config
from vector_drift.data import SHIPS, LevelSpec, ObstacleSpec, get_level
from vector_drift.expr_parser import parse_expression
from vector_drift.level_validator import validate_level
from vector_drift.physics import Flight, ForceField, Outcome
from vector_drift.random_level_rules import place_holes
from vector_drift.solver import EvalConfig, evaluate_candidate, get_template
from vector_drift.solver.data import record_from_flight
from vector_drift.validation_checks import _wormhole_checks


# --------------------------------------------------------------------------- #
# B2-NEW-05: record_from_flight time is steps * dt, or the neutral 0.0
# --------------------------------------------------------------------------- #
def _time_level(target_radius=1.0):
    return LevelSpec(
        id=993, name="Timing", start=(-5.0, 0.0), target_center=(5.0, 0.0),
        target_radius=target_radius, ship_id="ship01", time_limit=10.0,
        lives=3,
    )


def _record(**overrides):
    kwargs = dict(
        record_id="record", run_id="run", source="test",
        level=_time_level(), template="target_attract",
        fx_text="0", fy_text="0", params={},
        outcome=Outcome.TIMEOUT, steps=120,
        final_pos=(0.0, 0.0), final_vel=(0.0, 0.0),
        min_dist_to_target=1.0, score=0.0, trajectory=None,
    )
    kwargs.update(overrides)
    return record_from_flight(**kwargs)


def test_record_from_flight_time_is_steps_times_dt():
    assert _record(steps=120, dt=1 / 120).time == pytest.approx(1.0)


def test_record_from_flight_time_default_is_neutral_zero():
    # The old code derived time from time_limit / target_radius: with a tiny
    # target radius that was a huge, dimensionally meaningless number.
    record = _record(steps=120, level=_time_level(target_radius=1e-9))
    assert record.time == 0.0


def test_record_from_flight_time_zero_steps_stays_zero():
    assert _record(steps=0, dt=1 / 120).time == 0.0


def test_evaluate_candidate_record_time_is_the_flights_exact_time():
    level = get_level(1)
    template = get_template("attract_damp")
    params = dict(zip(template.param_names, template.param_defaults))
    result = evaluate_candidate(level=level, template=template, params=params,
                                config=EvalConfig(record_trajectory=False))

    fx_text, fy_text = template.render(level, params)
    field = ForceField.from_exprs(parse_expression(fx_text),
                                  parse_expression(fy_text))
    flight = Flight(field=field, ship=SHIPS[level.ship_id], level=level,
                    dt=config.DT)
    while flight.running:
        flight.step()

    assert result.record.time == flight.time


# --------------------------------------------------------------------------- #
# B2-NEW-06: _wormhole_checks accepts 2- and 3-element teleport entries
# --------------------------------------------------------------------------- #
BLACK = (-2.0, 0.0)
WHITE = (2.0, 0.0)


def _hole_level(obstacles=()):
    return LevelSpec(
        id=994, name="Wormholes", start=(-7.0, 0.0), target_center=(7.0, 0.0),
        target_radius=1.0, ship_id="ship01", time_limit=10.0, lives=3,
        obstacles=tuple(obstacles),
    )


def _holes_check(teleports, level=None):
    checks = []
    _wormhole_checks(level if level is not None else _hole_level(),
                     (), teleports, checks)
    matching = [c for c in checks if c.name == "holes_valid"]
    assert len(matching) == 1
    return matching[0]


def test_wormhole_checks_three_tuples_match_two_tuples():
    pair = ((BLACK, WHITE),)
    with_radius = ((BLACK, WHITE, 0.5),)
    assert _holes_check(pair) == _holes_check(with_radius)
    assert _holes_check(pair).passed


def test_wormhole_checks_reject_short_or_malformed_entries():
    garbage = (((),), ((BLACK,),), (None,), (BLACK,), ("ab",))
    check = _holes_check(garbage)
    assert not check.passed
    assert len(check.details["holes"]) == len(garbage)


def test_wormhole_checks_accept_hole_spec_entries():
    from vector_drift.data import HoleSpec

    pair = _holes_check(((BLACK, WHITE),))
    spec = _holes_check((HoleSpec(black_center=BLACK, white_center=WHITE),))
    assert spec == pair
    assert spec.passed


def test_wormhole_checks_report_a_hole_spec_buried_in_rock():
    from vector_drift.data import HoleSpec

    obstacle = (ObstacleSpec(center=BLACK, radius=1.0),)
    check = _holes_check((HoleSpec(black_center=BLACK, white_center=WHITE),),
                         level=_hole_level(obstacles=obstacle))
    assert not check.passed
    assert any(h["issue"] == "buried in rock" for h in check.details["holes"])


@pytest.mark.parametrize("entry", [
    ((float("nan"), 0.0), (1.0, 0.0)),
    ((float("inf"), 0.0), (1.0, 0.0)),
    ((10**400, 0.0), (1.0, 0.0)),
])
def test_wormhole_checks_reject_non_finite_or_overflowing_holes(entry):
    check = _holes_check((entry,))
    assert not check.passed
    assert check.details["holes"]


def test_wormhole_checks_three_tuple_details_match_two_tuple_for_bad_hole():
    # A buried hole produces details; the radius element must not change them.
    obstacle = (ObstacleSpec(center=BLACK, radius=1.0),)
    pair = ((BLACK, WHITE),)
    with_radius = ((BLACK, WHITE, 0.5),)
    check_pair = _holes_check(pair, level=_hole_level(obstacles=obstacle))
    check_radius = _holes_check(with_radius, level=_hole_level(obstacles=obstacle))
    assert check_pair == check_radius
    assert not check_pair.passed
    assert check_pair.details["holes"]


def test_validate_level_accepts_place_holes_three_tuples():
    from vector_drift.level_presets import RANDOM_HARD_PRESET
    preset = next(t for t in RANDOM_HARD_PRESET.templates
                  if t.generator == "wormhole_network")
    rng = random.Random(7)
    segments = [((-7.0, 0.0), (7.0, 0.0))]
    holes = place_holes(rng, segments, (-7.0, 0.0), (7.0, 0.0), preset=preset)
    assert holes and all(len(hole) == 3 for hole in holes)
    pairs = tuple((hole[0], hole[1]) for hole in holes)

    level = _hole_level()
    report_3 = validate_level(level, teleports=holes, walls=(),
                              generator="wormhole_network", run_solver=False)
    report_2 = validate_level(level, teleports=pairs, walls=(),
                              generator="wormhole_network", run_solver=False)

    check_3 = next(c for c in report_3.checks if c.name == "holes_valid")
    check_2 = next(c for c in report_2.checks if c.name == "holes_valid")
    assert check_3 == check_2
