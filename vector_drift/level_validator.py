"""Procedural Level Validator.

Every generated level is checked *before it is handed to the player*. The
checks come in two flavours:

* **Fast path analysis** -- pure geometry, always runs. A coarse occupancy
  grid plus A* decides whether a route exists at all, whether the intended
  route legs are clear, whether required pickups (e.g. the bomb module's
  shockwave) are reachable, and whether the wormhole walls are really sealed.
  This is what catches "everything is blocked" and "the required pickup is
  unreachable".
* **AI Solver probe** -- a short, deterministic PSO run (small budget) asks
  whether a non-trivial force field can actually fly the level under the
  formal game physics. Passing confirms solvability; failing only marks the
  report as *unconfirmed* because the geometric checks already guarantee a
  path (the generator builds one), so a failed probe never rejects a level
  by itself -- unless ``require_solver_confirmed`` is set in the preset (see
  ``ValidationProfile``) or forced with ``require_solver=True``.

Difficulty heuristics (route length vs time limit, obstacle density) are
warnings: they flag levels that are likely too easy or too hard, but they are
never a hard error because players -- and the AI Solver -- still get to try.

The implementation is split into ``validation_report`` (result objects),
``validation_grid`` (A* reachability), ``validation_checks`` (geometry and
heuristics) and ``validation_probe`` (AI Solver). This module keeps the
public ``validate_level`` entry point and re-exports the old names.
"""

from __future__ import annotations

import dataclasses
import math

from .validation_checks import (
    _bomb_checks,
    _difficulty_checks,
    _direct_blocker_checks,
    _endpoint_checks,
    _grid_checks,
    _required_pickup_checks,
    _route_checks,
    _trivial_field_checks,
    _wormhole_checks,
)
from .validation_grid import (
    _RESOLUTION,
    _as_discs,
    _astar,
    _build_grid,
    _cell,
    _finite_point,
    _inflated,
    _nearest_free,
    _reachable,
)
from .validation_probe import _solver_probe
from .validation_report import ValidationCheck, ValidationReport, _check


def validate_level(level, *, preset=None, route=None, segments=None,
                   teleports=None, walls=None, generator=None, seed=None,
                   run_solver=None, require_solver=None):
    """Validate one generated (or fixed) level.

    Pass the intended ``route``/``segments``/``teleports``/``walls`` from the
    generator whenever available; the geometric checks use them.  ``preset``
    supplies the difficulty knobs and the AI Solver probe settings.

    A multi-section level is validated screen by screen: every screen is
    turned into an ordinary one-screen level with ``section_level`` and
    checked on its own, then the reports are combined (see
    ``level_merge.combine_reports``).  The combined report is ok only when
    every screen is ok, and solver-confirmed only when every screen is.
    ``route``/``segments``/``teleports``/``walls`` describe a single screen,
    so passing them together with a multi-section level returns an error
    report (check ``per_screen_data``) instead of guessing their screen.
    """
    from .level_presets import PRESETS, ValidationProfile

    if preset is None:
        preset = PRESETS.get(getattr(level, "id", None))
    profile = getattr(preset, "validation", ValidationProfile())
    if run_solver is not None:
        profile = dataclasses.replace(profile, run_solver=bool(run_solver))
    if require_solver is not None:
        profile = dataclasses.replace(profile,
                                      require_solver_confirmed=bool(require_solver))

    module = generator or getattr(preset, "generator", "corridor")
    if getattr(level, "sections", ()):
        return _validate_sections(level, preset, module, seed, run_solver,
                                  require_solver, route, segments, teleports,
                                  walls)
    checks = []
    metrics = {"module": module, "time_limit": level.time_limit,
               "lives": level.lives, "target_radius": level.target_radius}
    teleports = teleports or ()
    walls = walls or ()

    # Sanitise the endpoints once: every check below may do math on them.
    start = _finite_point(level.start)
    target = _finite_point(level.target_center)
    if start is None or target is None:
        _check(checks, "endpoints_in_bounds", False, "error",
               "start/target are not finite (x, y) coordinates")
        return ValidationReport(
            level_id=getattr(level, "id", 0),
            seed=seed,
            generator=module,
            checks=checks,
            metrics=metrics,
        )
    level = dataclasses.replace(level, start=start, target_center=target)

    # The physics and the solver assume real numbers: a damaged level must get
    # an error report, not an exception from deep inside them (round(NaN) in
    # Flight, an infinite target in a template...).
    for name in ("time_limit", "target_radius"):
        raw = getattr(level, name, None)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            value = None                    # a numeric string would still break Flight
        else:
            try:
                value = float(raw)
            except OverflowError:
                value = None
        if value is None or not math.isfinite(value) or value <= 0.0:
            _check(checks, f"{name}_valid", False, "error",
                   f"{name} must be a positive, finite number")
            return ValidationReport(
                level_id=getattr(level, "id", 0),
                seed=seed,
                generator=module,
                checks=checks,
                metrics=metrics,
            )

    _endpoint_checks(level, preset, checks)
    if module == "wormhole_network":
        _wormhole_checks(level, walls, teleports, checks)
        _grid_checks(level, level.obstacles, checks, metrics, expect_blocked=True)
    elif module == "bomb":
        _grid_checks(level, level.obstacles, checks, metrics, expect_blocked=True)
    else:
        _grid_checks(level, level.obstacles, checks, metrics)
    if segments:
        _route_checks(level, route, segments, checks, metrics, module)
    _difficulty_checks(level, metrics.get("route_length"), preset, checks,
                       metrics, a_star=metrics.get("a_star_length_m"),
                       module=module)
    _direct_blocker_checks(level, preset, checks)
    _required_pickup_checks(level, preset, checks)
    if module == "bomb":
        _bomb_checks(level, checks)
    _trivial_field_checks(level, checks,
                          getattr(profile, "trivial_field_max_steps", 600))
    try:
        solver_confirmed, solver_result = _solver_probe(level, preset, checks,
                                                        profile, seed)
    except Exception:               # noqa: BLE001 - a garbage level gets a report, not a crash
        solver_confirmed, solver_result = False, None

    return ValidationReport(
        level_id=getattr(level, "id", 0),
        seed=seed,
        generator=module,
        checks=checks,
        metrics=metrics,
        solver_confirmed=solver_confirmed,
        solver_result=solver_result,
        route=tuple(route) if route else None,
        segments=tuple(segments) if segments else None,
    )


def _validate_sections(level, preset, module, seed, run_solver, require_solver,
                       route, segments, teleports, walls):
    """Validate every screen of a multi-section level and combine the reports."""
    from .data import section_count, section_level
    from .level_merge import combine_reports

    level_id = getattr(level, "id", 0)
    per_screen = (("route", route), ("segments", segments),
                  ("teleports", teleports), ("walls", walls))
    given = [name for name, value in per_screen if value]
    if given:
        checks = []
        _check(checks, "per_screen_data", False, "error",
               f"{', '.join(given)} describe one screen; validate each screen "
               "with section_level(level, k) instead of the multi-section level")
        return ValidationReport(
            level_id=level_id,
            seed=seed,
            generator=module,
            checks=checks,
            metrics={"module": module, "sections": section_count(level)},
        )
    reports = [
        validate_level(section_level(level, index), preset=preset,
                       generator=module, seed=seed,
                       run_solver=run_solver, require_solver=require_solver)
        for index in range(section_count(level))
    ]
    return combine_reports(reports, level_id, seed)


__all__ = [
    "ValidationCheck", "ValidationReport", "validate_level",
    "_RESOLUTION", "_as_discs", "_inflated", "_build_grid", "_cell",
    "_nearest_free", "_astar", "_reachable",
    "_check", "_endpoint_checks", "_grid_checks", "_route_checks",
    "_difficulty_checks", "_direct_blocker_checks", "_required_pickup_checks",
    "_bomb_checks", "_wormhole_checks", "_trivial_field_checks",
    "_solver_probe",
]
