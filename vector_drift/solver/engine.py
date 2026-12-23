"""Candidate evaluation engine.

Turns a (template, parameters) pair into force-field formulas, runs the
formal game physics (``Flight``), and returns a fully documented
:class:`~solver.data.SimulationRecord`.  A candidate is successful *only*
when ``Outcome.REACHED`` under the real rules -- fitness alone never counts
as a solution.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass

from ..config import MONEY_PICKUP_VALUE
from ..data import LevelSpec, SHIPS
from ..expr_parser import parse_expression
from ..physics import Flight, ForceField, Outcome
from ..pickups import extratime_bonus_steps
from .data import (
    SimulationRecord,
    TrajectoryPoint,
    record_from_flight,
)
from .templates import FieldTemplate

WORLD_DIAGONAL = math.hypot(2 * 10.0, 2 * 7.5)  # WORLD_HALF_W/H from config


@dataclass
class EvalConfig:
    """Controls how a candidate is simulated and scored."""

    dt: float | None = None          # None -> config.DT
    max_steps: int | None = None     # None -> level time_limit / dt; else a CAP on it
    record_trajectory: bool = True   # full trace (memory cost)
    ship_id: str | None = None       # None -> the level's own ship


@dataclass
class EvalResult:
    """Outcome of evaluating one candidate."""

    record: SimulationRecord
    field: ForceField
    fx_text: str
    fy_text: str


def _ship_for(level: LevelSpec, cfg: "EvalConfig") -> object:
    """The ship this candidate flies: the level's own unless overridden."""
    ship_id = cfg.ship_id or getattr(level, "ship_id", None)
    return SHIPS.get(ship_id, SHIPS["ship01"])


def _time_budget_steps(level: LevelSpec, base_steps: int, dt: float) -> int:
    """The most steps any flight on ``level`` can get.

    That is the base limit plus every extratime pickup on the level (counted
    with extratime_bonus_steps, the conversion Flight._apply_pickup_events
    uses). It is one fixed number per level, so scoring against it ranks
    successful flights purely by how long they took, whether or not they
    picked up extra time.
    """
    bonus = extratime_bonus_steps(dt)
    count = sum(1 for p in getattr(level, "pickups", ()) or ()
                if getattr(p, "kind", None) == "extratime")
    return base_steps + count * bonus


def _score(outcome: Outcome, steps: int, max_steps: int,
           min_dist: float, money: int = 0) -> float:
    """Score a finished flight.

    Any REACHED outranks any non-REACHED.  Among REACHED, collected money
    (gold coins) is the only ranking: time no longer matters, so any flight
    that reaches within the time limit scores the same for equal money.
    Among non-REACHED, closer to target is better (partial credit).
    """
    if max_steps <= 0:
        max_steps = 1
    if outcome is Outcome.REACHED:
        return 1.5 + float(money)
    # Non-reached: partial credit in [0, 0.5).
    closeness = max(0.0, 1.0 - min(min_dist, WORLD_DIAGONAL) / WORLD_DIAGONAL)
    return 0.5 * closeness


def evaluate_candidate(
    level: LevelSpec,
    template: FieldTemplate,
    params: dict[str, float],
    *,
    iteration: int = 0,
    particle_id: int | None = None,
    swarm_best_score: float = 0.0,
    source: str = "solver",
    config: EvalConfig | None = None,
    run_id: str | None = None,
    record_id: str | None = None,
) -> EvalResult:
    """Simulate one candidate under formal game rules.

    Returns :class:`EvalResult` with a populated :class:`SimulationRecord`.
    Raises on parse/simulation errors; callers should catch and record a
    failed record instead.
    """
    cfg = config or EvalConfig()
    fx_text, fy_text = template.render(level, params)

    fx_expr = parse_expression(fx_text)
    fy_expr = parse_expression(fy_text)
    field = ForceField.from_exprs(fx_expr, fy_expr)

    ship = _ship_for(level, cfg)
    dt = cfg.dt
    if dt is None:
        from .. import config as _cfg
        dt = _cfg.DT
    flight = Flight(
        field=field,
        ship=ship,
        level=level,
        dt=dt,
    )
    # Flight starts at the level's own limit (round(time_limit / dt)).
    # EvalConfig.max_steps is a cap on that limit, never an extension: a
    # validator probe must not "confirm" a solution that times out under the
    # real game rules. Extratime pickups still extend it mid-flight exactly
    # as Flight does.
    level_steps = flight.max_steps
    if cfg.max_steps is not None:
        flight.max_steps = min(level_steps, cfg.max_steps)

    trajectory: list[TrajectoryPoint] = []
    tx, ty = level.target_center

    # Initial state.
    if cfg.record_trajectory:
        trajectory.append(TrajectoryPoint(
            x=flight.x, y=flight.y, vx=flight.vx, vy=flight.vy, step=0))
    min_dist = math.hypot(flight.x - tx, flight.y - ty)

    while flight.running:
        flight.step()               # applies pickup effects (extratime, shield) itself
        if cfg.record_trajectory:
            trajectory.append(TrajectoryPoint(
                x=flight.x, y=flight.y,
                vx=flight.vx, vy=flight.vy, step=flight.steps))
        distance = math.hypot(flight.x - tx, flight.y - ty)
        if distance < min_dist:
            min_dist = distance
        # No step cap is checked here: Flight.step() already sets TIMEOUT
        # once steps >= max_steps, so running is False by then.

    money_collected = sum(
        int(e.get("amount", MONEY_PICKUP_VALUE)) for e in getattr(flight, "pickup_events", ())
        if e.get("kind") == "money"
    )

    # Scoring ranks against the level's real time budget, not the eval cap.
    score = _score(flight.outcome, flight.steps,
                   _time_budget_steps(level, level_steps, dt), min_dist,
                   money_collected)

    record = record_from_flight(
        record_id=record_id or uuid.uuid4().hex,
        run_id=run_id or uuid.uuid4().hex,
        source=source,
        level=level,
        template=template.key,
        fx_text=fx_text,
        fy_text=fy_text,
        params=dict(params),
        outcome=flight.outcome,
        steps=flight.steps,
        dt=dt,
        final_pos=(flight.x, flight.y),
        final_vel=(flight.vx, flight.vy),
        min_dist_to_target=min_dist,
        score=score,
        money=money_collected,
        trajectory=trajectory if cfg.record_trajectory else None,
        iteration=iteration,
        particle_id=particle_id,
        swarm_best_score=swarm_best_score,
    )
    # Override the rough time estimate with the real one.
    record.time = flight.time
    record.ship_mass = float(ship.mass)
    record.ship_hull_radius = float(ship.hull_radius)

    return EvalResult(record=record, field=field, fx_text=fx_text, fy_text=fy_text)
