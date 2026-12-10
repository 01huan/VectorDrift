"""Regression tests: multi-section levels are validated and benchmarked per screen.

A multi-section ``LevelSpec`` mirrors section 1 in its top-level fields, so
anything that reads the level object directly only ever sees screen 1.  Both
the validator and the solver benchmark must handle every screen instead.
"""

import os
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pytest

from vector_drift.data import SectionSpec, multi_section_level
from vector_drift.level_validator import validate_level
from vector_drift.solver.benchmark import BenchmarkCase, run_benchmark
from vector_drift.solver.interface import SimulationSpec, SolveResult


def _two_screen_level(second_time_limit=0.05, second_target=(9.0, 0.0)):
    """Screen 1 is an easy open level; screen 2 is tuned by the arguments."""
    return multi_section_level(
        id=996,
        name="Two screens",
        ship_id="ship01",
        sections=(
            SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0),
                        target_radius=1.0, time_limit=10.0),
            SectionSpec(start=(-7.0, 0.0), target_center=second_target,
                        target_radius=1.0, time_limit=second_time_limit),
        ),
        lives=3,
    )


class _StubSolver:
    """A PSOSolver stand-in: no search, always the same best candidate."""

    def __init__(self, config):
        self.config = config

    def solve(self, level, simulation_budget=None, rng_seed=None):
        best = SimpleNamespace(fx_text="1", fy_text="0")  # flies right
        return SimpleNamespace(best=best, total_simulations=1)


# --- validate_level ---------------------------------------------------------

def test_a_two_screen_level_is_rejected_when_the_second_screen_is_unsolvable(monkeypatch):
    """Only checking screen 1 used to report ok=True / solver_confirmed=True."""
    monkeypatch.setattr("vector_drift.solver.PSOSolver", _StubSolver)
    report = validate_level(_two_screen_level(), run_solver=True,
                            require_solver=True)
    assert not report.ok
    assert report.solver_confirmed is False
    solver_checks = [c for c in report.checks if c.name == "solver_confirms"]
    assert [c.details.get("section") for c in solver_checks] == [1, 2]
    assert solver_checks[0].passed
    assert not solver_checks[1].passed
    assert solver_checks[1].severity == "error"


def test_a_two_screen_level_is_confirmed_only_when_every_screen_is(monkeypatch):
    monkeypatch.setattr("vector_drift.solver.PSOSolver", _StubSolver)
    level = _two_screen_level(second_time_limit=10.0)
    report = validate_level(level, run_solver=True, require_solver=True)
    assert report.ok
    assert report.solver_confirmed is True
    assert report.metrics["sections"] == 2
    solver_checks = [c for c in report.checks if c.name == "solver_confirms"]
    assert [c.details.get("section") for c in solver_checks] == [1, 2]
    assert all(c.passed for c in solver_checks)


@pytest.mark.parametrize("per_screen", [
    {"route": [(-7.0, 0.0), (7.0, 0.0)]},
    {"segments": [((-7.0, 0.0), (7.0, 0.0))]},
    {"teleports": [((0.0, 0.0), (1.0, 0.0))]},
    {"walls": [(0.0, ())]},
])
def test_per_screen_data_with_a_multi_section_level_is_rejected(per_screen):
    report = validate_level(_two_screen_level(), run_solver=False, **per_screen)
    assert not report.ok
    assert "per_screen_data" in [c.name for c in report.errors]


def test_a_single_screen_report_is_unchanged():
    """Single-screen levels keep the flat report: no section annotation."""
    from vector_drift.data import get_level

    report = validate_level(get_level(1), run_solver=False)
    assert report.ok
    assert all("section" not in check.details for check in report.checks)


# --- solver benchmark -------------------------------------------------------

class _ScreenOneOnlySolver:
    """Solves screen 1 only (unless ``solves_second``), like a real solver
    that was handed the merged level and never saw the other screens."""

    name = "screen-one"
    version = "0"

    def __init__(self, solves_second=False):
        self.solves_second = solves_second
        self.calls = []

    def solve(self, level, *, time_budget_s=None, simulation_budget=None,
              rng_seed=None):
        self.calls.append((level.start, level.target_center, rng_seed))
        ok = level.target_center == (7.0, 0.0) or self.solves_second
        best = (SimulationSpec(template="t", fx_text="1", fy_text="0",
                               params={"a": 1.0}) if ok else None)
        return SolveResult(
            solver_name=self.name,
            solver_version=self.version,
            level_id=level.id,
            level_seed=rng_seed,
            success=ok,
            best=best,
            best_score=1.0 if ok else 0.0,
            total_simulations=2 if ok else 1,
            solve_time_s=0.1,
        )


def test_benchmark_does_not_credit_a_case_when_only_screen_one_solves():
    level = _two_screen_level(second_time_limit=10.0)
    case = BenchmarkCase(level_id=level.id, seed=42, level=level)
    solver = _ScreenOneOnlySolver()
    result = run_benchmark(solver, [case], simulation_budget=5)
    assert result.successes == 0
    assert result.success_rate == 0.0
    case_entry = result.per_case[0]
    assert case_entry["success"] is False
    assert case_entry["sections"] == 2
    assert case_entry["section_successes"] == [True, False]
    # Every screen really was handed to the solver, not just screen 1.
    assert len(solver.calls) == 2


def test_benchmark_credits_a_case_when_every_screen_solves():
    level = _two_screen_level(second_time_limit=10.0)
    case = BenchmarkCase(level_id=level.id, seed=42, level=level)
    result = run_benchmark(_ScreenOneOnlySolver(solves_second=True), [case],
                           simulation_budget=5)
    assert result.successes == 1
    assert result.success_rate == 1.0
    assert result.per_case[0]["success"] is True
    assert result.per_case[0]["section_successes"] == [True, True]
