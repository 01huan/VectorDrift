"""Tests for the Procedural Level Validator (level_validator)."""

import json
import math
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from dataclasses import replace

import pytest

from vector_drift.data import LevelSpec, ObstacleSpec, PickupSpec, get_level
from vector_drift.level_presets import RANDOM_PRESET, RandomPreset
from vector_drift.level_presets import RANDOM_LEVEL_ID
from vector_drift.level_validator import (
    ValidationCheck,
    ValidationReport,
    validate_level,
)

# The bomb theme is not part of the random level rotation any more; this
# preset keeps the bomb-only checks covered.
BOMB = RandomPreset(
    level_id=RANDOM_LEVEL_ID,
    name="Random Drift Bomb",
    generator="bomb",
    time_limit=10.0,
    lives=4,
    target_radius=0.8,
    min_start_target_dist=10.0,
    num_hidden_points=0,
    num_obstacles_min=3,
    num_obstacles_max=6,
    num_direct_blockers=0,
    required_pickup_kinds=("shockwave",),
    pickup_groups=(("money", (1, 2), 0.5), ("life", (1, 1), 0.5)),
)


def _fixed_level():
    return get_level(1)


# --- difficulty heuristics ---------------------------------------------------
def _difficulty(level, preset, a_star=14.0):
    from vector_drift.validation_checks import _difficulty_checks

    checks, metrics = [], {}
    _difficulty_checks(level, None, preset, checks, metrics, a_star=a_star)
    return next(c for c in checks if c.name == "route_time_fraction"), metrics


def test_difficulty_checks_flag_too_hard_trivial_and_in_band():
    from types import SimpleNamespace

    from vector_drift.level_presets import ValidationProfile

    preset = SimpleNamespace(validation=ValidationProfile())
    for limit, expected in ((2.0, "too hard"), (10.0, None), (200.0, "trivial")):
        check, metrics = _difficulty(replace(_fixed_level(), time_limit=limit), preset)
        assert check.passed is (expected is None), check.message
        if expected is not None:
            assert expected in check.message
        assert metrics["route_time_fraction"] == pytest.approx(14.0 / 6.0 / limit)
        assert metrics["route_time_estimate_s"] == pytest.approx(14.0 / 6.0)


def test_difficulty_checks_prefer_the_a_star_length_over_the_route():
    from types import SimpleNamespace

    from vector_drift.level_presets import ValidationProfile

    preset = SimpleNamespace(validation=ValidationProfile())
    _check, metrics = _difficulty(_fixed_level(), preset, a_star=7.0)
    assert metrics["route_time_estimate_s"] == pytest.approx(7.0 / 6.0)
    # A route length is the fallback when the grid cannot reach the target.
    from vector_drift.validation_checks import _difficulty_checks

    checks, metrics = [], {}
    _difficulty_checks(_fixed_level(), 21.0, preset, checks, metrics, a_star=None)
    assert metrics["route_time_estimate_s"] == pytest.approx(21.0 / 6.0)


def test_difficulty_checks_do_nothing_without_a_validation_profile():
    from vector_drift.validation_checks import _difficulty_checks

    checks, metrics = [], {}
    _difficulty_checks(_fixed_level(), 14.0, None, checks, metrics, a_star=14.0)
    assert checks == [] and metrics == {}


def _sealed_level():
    """Start and target split by a sealed wall of rocks (level-4 style)."""
    return LevelSpec(
        id=991,
        name="Sealed",
        start=(-7.0, 0.0),
        target_center=(7.0, 0.0),
        target_radius=1.0,
        ship_id="ship01",
        time_limit=10.0,
        lives=3,
        obstacles=tuple(ObstacleSpec(center=(0.0, y), radius=0.9)
                        for y in range(-8, 9)),
    )


def _validate(level, **kwargs):
    kwargs.setdefault("run_solver", False)
    return validate_level(level, **kwargs)


def test_an_extreme_target_coordinate_is_reported_not_crashing():
    """The trivial-field probe cannot render 1e300: the level is still checked."""
    level = replace(_fixed_level(), target_center=(1e300, 0.0))
    report = _validate(level)
    assert not report.ok                       # out of bounds is an error
    assert any(c.name == "endpoints_in_bounds" for c in report.errors)
    assert any(c.name == "trivial_field" for c in report.checks)


def test_valid_fixed_level_has_no_errors():
    report = _validate(_fixed_level())
    assert report.ok
    assert not report.errors
    assert not report.warnings or all(c.severity == "warning" for c in report.warnings)


def test_sealed_level_is_rejected():
    report = _validate(_sealed_level())
    assert not report.ok
    assert "path_exists" in [c.name for c in report.errors]


def test_endpoint_too_close_is_rejected():
    level = LevelSpec(
        id=992, name="Cramped", start=(-1.0, 0.0), target_center=(1.0, 0.0),
        target_radius=1.0, ship_id="ship01", time_limit=10.0, lives=3,
        obstacles=(),
    )
    report = _validate(level)
    assert not report.ok
    assert "endpoint_distance" in [c.name for c in report.errors]


def test_required_pickup_missing_is_rejected():
    preset = replace(BOMB, templates=(), required_pickup_kinds=("shockwave",))
    level = LevelSpec(
        id=993, name="NoShockwave", start=(-7.0, 0.0), target_center=(7.0, 0.0),
        target_radius=0.8, ship_id="ship01", time_limit=10.0, lives=3,
        obstacles=(),
    )
    report = _validate(level, preset=preset, generator="bomb")
    assert not report.ok
    assert "required_pickup_present" in [c.name for c in report.errors]


def test_required_pickup_unreachable_is_rejected():
    """A shockwave sealed inside an isolated rock pocket can never be reached."""
    preset = replace(BOMB, templates=(), required_pickup_kinds=("shockwave",))
    shock = PickupSpec(center=(0.0, 0.0), radius=0.5, kind="shockwave")
    pocket = tuple(ObstacleSpec(center=(0.0, y), radius=0.75)
                   for y in (-3.0, -1.6, -0.75, 0.0, 0.75, 1.6, 3.0))
    ring = tuple(ObstacleSpec(center=(x, y), radius=0.75)
                 for x in (-2.6, -1.3, 1.3, 2.6) for y in (-2.6, 2.6))
    level = LevelSpec(
        id=994, name="UnreachableShock", start=(-7.0, 0.0), target_center=(7.0, 0.0),
        target_radius=0.8, ship_id="ship01", time_limit=10.0, lives=3,
        obstacles=pocket + ring, pickups=(shock,),
    )
    report = _validate(level, preset=preset, generator="corridor")
    assert not report.ok
    assert "required_pickup_reachable" in [c.name for c in report.errors]


def test_report_serialises_to_json():
    report = _validate(_fixed_level())
    payload = json.dumps(report.to_dict())
    assert "checks" in payload
    assert '"ok": true' in payload


@pytest.mark.parametrize("target", [(0.00001, -0.00002), (1e-7, 3.5), (250000.0, -6.0)])
def test_trivial_candidates_aim_at_the_real_target(target):
    from types import SimpleNamespace

    from vector_drift.expr_parser import parse_expression
    from vector_drift.validation_checks import _trivial_candidates

    fx, fy = _trivial_candidates(SimpleNamespace(target_center=target))[0]
    assert "e" not in fx + fy                  # str() would write 1e-05: e - 5
    assert parse_expression(fx).evaluate(0, 0) == pytest.approx(target[0])
    assert parse_expression(fy).evaluate(0, 0) == pytest.approx(target[1])


def test_trivial_field_is_flagged_on_level1():
    report = _validate(_fixed_level())
    warnings = [c for c in report.warnings if c.name == "trivial_field"]
    assert warnings, "Level 1 is solvable by a trivial field; it should be flagged"


def test_validator_works_without_preset():
    report = _validate(_fixed_level(), preset=None)
    assert report.ok


def test_solver_probe_check_is_present_when_enabled():
    report = _validate(_fixed_level(), preset=None, run_solver=True)
    names = [c.name for c in report.checks]
    assert "solver_confirms" in names


def test_errors_raise_the_report_flag():
    report = _validate(_sealed_level())
    assert report.errors
    assert not report.ok
    summary = report.summary()
    assert "REJECTED" in summary


def test_validation_report_ranking_helpers():
    level = _fixed_level()
    report = _validate(level)
    assert isinstance(report, ValidationReport)
    check = ValidationCheck(name="x", passed=False, severity="error", message="m")
    assert check.severity == "error"


def test_generator_retries_after_validation_failure(monkeypatch):
    """A hard validation error on the first candidate regenerates the map.

    The shipped cards use one attempt (to keep an opening under a second), so
    the retry mechanism is tested with a preset that asks for two.
    """
    import vector_drift.level_validator as lv
    from vector_drift.random_level import generate_random_level

    real_validate = lv.validate_level
    state = {"n": 0}

    def flaky(level, **kwargs):
        state["n"] += 1
        kwargs.pop("run_solver", None)
        report = real_validate(level, run_solver=False, **kwargs)
        if state["n"] == 1:
            report.checks.append(ValidationCheck(
                name="forced_fail", passed=False, severity="error",
                message="rigged by the test"))
        return report

    monkeypatch.setattr(lv, "validate_level", flaky)
    preset = replace(RANDOM_PRESET,
                     validation=replace(RANDOM_PRESET.validation, max_attempts=2))
    level, report = generate_random_level(RANDOM_LEVEL_ID, seed=123, preset=preset,
                                          run_solver=False, return_report=True)
    assert state["n"] >= 2
    assert report.ok


def test_generator_returns_best_candidate_when_validation_never_passes(monkeypatch):
    """require_solver=True keeps retrying, then falls back instead of hanging."""
    import vector_drift.level_validator as lv
    from vector_drift.random_level import generate_random_level

    real_validate = lv.validate_level

    def never(level, **kwargs):
        kwargs.pop("run_solver", None)
        report = real_validate(level, run_solver=False, **kwargs)
        report.checks.append(ValidationCheck(
            name="forced_fail", passed=False, severity="error",
            message="rigged by the test"))
        return report

    monkeypatch.setattr(lv, "validate_level", never)
    level, report = generate_random_level(RANDOM_LEVEL_ID, seed=123,
                                          require_solver=True,
                                          return_report=True)
    assert level is not None
    assert report is not None
    assert not report.ok


def test_broken_wormhole_wall_gap_is_rejected():
    from vector_drift.level_modules import generate_layout
    from vector_drift.level_presets import RANDOM_HARD_PRESET

    template = [t for t in RANDOM_HARD_PRESET.templates
                if t.generator == "wormhole_network"][0]
    preset = replace(template, templates=(), name=RANDOM_HARD_PRESET.name)
    layout = generate_layout(5, preset)
    level = layout.level
    # Blow a gap in the first wall: drop every other wall rock.
    walls = layout.walls
    fixed = walls[0][1]
    thinned = tuple(
        ob for i, ob in enumerate(level.obstacles)
        if abs(ob.center[0] - fixed) >= 1e-6 or i % 3 != 1
    )
    level = replace(level, obstacles=thinned)
    report = _validate(level, preset=preset, route=layout.route,
                       segments=layout.segments, teleports=layout.teleports,
                       walls=layout.walls, generator="wormhole_network",
                       seed=5)
    assert "walls_sealed" in [c.name for c in report.errors]


def test_bomb_level_needs_blastable_ring():
    preset = replace(BOMB, templates=(), name=RANDOM_PRESET.name)
    from vector_drift.level_modules import generate_layout
    layout = generate_layout(5, preset)
    report = _validate(layout.level, preset=preset, route=layout.route,
                       segments=layout.segments,
                       generator="bomb", seed=5)
    assert report.ok
    assert "path_opens_after_blast" not in [c.name for c in report.errors]


# --- require_solver really requires a confirmed solution --------------------

def _open_level():
    return LevelSpec(
        id=995, name="Open", start=(-7.0, 0.0), target_center=(7.0, 0.0),
        target_radius=1.0, ship_id="ship01", time_limit=10.0, lives=3,
        obstacles=(),
    )


def _stub_solver(best):
    """A PSOSolver stand-in: no search, just the given best candidate."""
    from types import SimpleNamespace

    class StubSolver:
        def __init__(self, config):
            self.config = config

        def solve(self, level, simulation_budget=None, rng_seed=None):
            return SimpleNamespace(best=best, total_simulations=1)

    return StubSolver


def _solver_check(report):
    return next(c for c in report.checks if c.name == "solver_confirms")


@pytest.mark.parametrize("require", [True, False])
def test_an_unconfirmed_solver_probe_only_rejects_when_required(monkeypatch, require):
    monkeypatch.setattr("vector_drift.solver.PSOSolver", _stub_solver(None))
    report = validate_level(_open_level(), run_solver=True, require_solver=require)
    check = _solver_check(report)
    assert check.passed is (not require)
    assert check.severity == ("error" if require else "info")
    assert report.ok is (not require)


def test_a_confirmed_solution_satisfies_require_solver(monkeypatch):
    from types import SimpleNamespace

    best = SimpleNamespace(fx_text="1", fy_text="0")   # flies straight at the target
    monkeypatch.setattr("vector_drift.solver.PSOSolver", _stub_solver(best))
    report = validate_level(_open_level(), run_solver=True, require_solver=True)
    check = _solver_check(report)
    assert check.passed
    assert check.severity == "info"
    assert report.solver_confirmed is True
    assert report.ok


def test_require_solver_with_the_probe_disabled_is_an_error():
    report = validate_level(_open_level(), run_solver=False, require_solver=True)
    check = _solver_check(report)
    assert not check.passed
    assert check.severity == "error"
    assert not report.ok


# --- garbage coordinates are reported, never raised -------------------------

@pytest.mark.parametrize("bad", [(float("nan"), 0.0), (float("inf"), 0.0),
                                (10**400, 0.0)])
def test_garbage_endpoint_coordinates_are_reported_not_raised(bad):
    level = LevelSpec(
        id=997, name="Garbage", start=bad, target_center=(7.0, 0.0),
        target_radius=1.0, ship_id="ship01", time_limit=10.0, lives=3,
        obstacles=(),
    )
    report = _validate(level)
    assert not report.ok
    assert "endpoints_in_bounds" in [c.name for c in report.errors]


def test_a_garbage_section_coordinate_is_reported_for_that_screen():
    from vector_drift.data import SectionSpec, multi_section_level

    level = multi_section_level(
        id=998, name="Two screens", ship_id="ship01",
        sections=(
            SectionSpec(start=(float("nan"), 0.0), target_center=(7.0, 0.0)),
            SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0)),
        ), lives=3)
    report = _validate(level)
    assert not report.ok
    errors = [c for c in report.errors if c.name == "endpoints_in_bounds"]
    assert [c.details.get("section") for c in errors] == [1]


def test_grid_helpers_fail_safely_on_garbage_coordinates():
    from vector_drift.validation_grid import _build_grid, _cell, _reachable

    assert _cell((float("nan"), 0.0)) is None
    assert _cell((10**400, 0.0)) is None
    blocked, _w, _h = _build_grid((((float("nan"), 0.0), 1.0),
                                   ((1.0, 2.0), float("inf"))))
    assert not any(blocked)
    assert _reachable(_fixed_level(), (), (float("nan"), 0.0),
                      (0.0, 0.0)) == (False, math.inf)
