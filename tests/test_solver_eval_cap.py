"""Regression tests: ``EvalConfig.max_steps`` caps the level limit, never extends it.

A validator probe with a generous cap (480 steps = 4 s by default) must not
"confirm" a solution on a level whose own time limit is shorter: the game's
rules always win.  Extratime pickups still extend the limit during the flight,
exactly as ``Flight`` does.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from vector_drift import config
from vector_drift.data import LevelSpec, PickupSpec, SHIPS
from vector_drift.expr_parser import parse_expression
from vector_drift.physics import Flight, ForceField, Outcome
from vector_drift.pickups import extratime_bonus_steps
from vector_drift.solver import (
    EvalConfig,
    SimulationOutcome,
    evaluate_candidate,
    get_template,
)


def _level(time_limit=0.5, pickups=(), target=(5.0, 0.0)):
    return LevelSpec(
        id=990, name="Eval cap", start=(0.0, 0.0), target_center=target,
        target_radius=1.0, ship_id="ship01", time_limit=time_limit, lives=3,
        pickups=tuple(pickups),
    )


def _template_and_params(fx=1.0):
    """general_poly with a constant x force: F = (fx, 0)."""
    tpl = get_template("general_poly")
    params = dict(zip(tpl.param_names, tpl.param_defaults))
    params["c0"] = fx
    return tpl, params


def _fly(level, fx=1.0):
    """The real game rules: a plain Flight with the level's own limit."""
    tpl, params = _template_and_params(fx)
    fx_text, fy_text = tpl.render(level, params)
    field = ForceField.from_exprs(parse_expression(fx_text), parse_expression(fy_text))
    flight = Flight(field, SHIPS[level.ship_id], level)
    while flight.running:
        flight.step()
    return flight


def _evaluate(level, *, cap, fx=1.0):
    tpl, params = _template_and_params(fx)
    return evaluate_candidate(level=level, template=tpl, params=params,
                              config=EvalConfig(max_steps=cap,
                                                record_trajectory=False)).record


def test_plain_flight_times_out_on_the_short_level():
    level = _level()
    flight = _fly(level)
    assert flight.outcome is Outcome.TIMEOUT
    assert flight.steps == round(level.time_limit / config.DT)


def test_eval_cap_never_extends_the_levels_time_limit():
    """A 4 s cap on a 0.5 s level must not turn a timeout into a success."""
    level = _level()
    limit_steps = round(level.time_limit / config.DT)
    record = _evaluate(level, cap=480)  # the validator's default probe cap
    assert record.success is False
    assert record.outcome != SimulationOutcome.REACHED
    assert record.steps <= limit_steps
    # Same verdict as the real game rules (plain Flight).
    assert record.outcome == _fly(level).outcome.value


def test_eval_cap_none_flies_the_levels_own_limit():
    level = _level(time_limit=1.0)
    record = _evaluate(level, cap=None)
    assert record.steps <= round(level.time_limit / config.DT)
    assert record.success is False


def test_eval_cap_truncates_a_long_level():
    level = _level(time_limit=10.0)
    record = _evaluate(level, cap=120)
    assert record.steps <= 120
    assert record.success is False


def test_extratime_extends_from_the_capped_level_limit():
    """The flight starts at the level limit; one pickup adds its 3 s.

    The target is reachable in about 443 steps: past the 420 steps that the
    0.5 s level plus one extratime pickup allow, but well within a 480-step
    cap plus the pickup (840).  So this only succeeds when the cap wrongly
    replaces the level limit instead of capping it.
    """
    pickup = PickupSpec(center=(0.4, 0.0), radius=0.45, kind="extratime")
    level = _level(time_limit=0.5, target=(8.0, 0.0), pickups=(pickup,))
    limit_steps = round(level.time_limit / config.DT)
    record = _evaluate(level, cap=480)
    assert record.success is False
    assert record.steps <= limit_steps + extratime_bonus_steps(config.DT)


def test_extratime_still_extends_the_flight():
    """A reachable target past the level limit is reached thanks to a pickup."""
    pickup = PickupSpec(center=(0.4, 0.0), radius=0.45, kind="extratime")
    level = _level(pickups=(pickup,))
    limit_steps = round(level.time_limit / config.DT)

    # Fast ship (F = 20): without the pickup the target is out of reach in time.
    assert _fly(_level(), fx=20.0).outcome is Outcome.TIMEOUT

    record = _evaluate(level, cap=480, fx=20.0)
    assert record.success is True
    assert record.steps > limit_steps  # the pickup extended the flight
