"""Reproducible offline benchmark for solvers.

Generates never-before-seen random levels with independent seeds, runs a
solver on each, and reports:

* success rate
* mean solve time
* mean simulation count
* formula complexity (number of free parameters)
* stability (spread of success across seeds)

Random levels are chains of 1..3 screens and one solver call solves one
screen, so the benchmark works per screen: a multi-screen case counts as a
success only when every one of its screens was solved.

Pure PSO is the baseline; later models are compared against these numbers.
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass, field
from pathlib import Path

from ..data import LevelSpec, section_count, section_level
from ..level_presets import RANDOM_LEVEL_ID, get_preset, is_dynamic_level
from ..random_level import generate_random_level
from .interface import Solver


@dataclass
class BenchmarkCase:
    """One level instance used in the benchmark."""

    level_id: int
    seed: int
    level: LevelSpec


@dataclass
class BenchmarkResult:
    """Aggregated statistics across benchmark cases."""

    solver_name: str
    solver_version: str
    n_cases: int
    successes: int
    success_rate: float
    mean_solve_time_s: float
    mean_simulations: int
    mean_params: float
    success_times_s: list[float] = field(default_factory=list)
    per_case: list[dict] = field(default_factory=list)
    # Wall-clock budget handed to the solver, if any.  A time budget makes
    # the run depend on machine speed, so such results are not comparable
    # with (or reproducible as) an unbudgeted run.
    time_budget_s: float | None = None

    def to_dict(self) -> dict:
        return {
            "solver_name": self.solver_name,
            "solver_version": self.solver_version,
            "n_cases": self.n_cases,
            "successes": self.successes,
            "success_rate": self.success_rate,
            "mean_solve_time_s": self.mean_solve_time_s,
            "mean_simulations": self.mean_simulations,
            "mean_params": self.mean_params,
            "time_budget_s": self.time_budget_s,
            "comparable": self.time_budget_s is None,
            "stability_success_rate_std": (
                statistics.pstdev(
                    [1.0 if c["success"] else 0.0 for c in self.per_case]
                )
                if self.per_case else 0.0
            ),
            "per_case": self.per_case,
        }

    def save_json(self, dest: Path | str) -> None:
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")


def generate_benchmark_levels(n: int = 12, level_id: int = RANDOM_LEVEL_ID,
                              base_seed: int = 20240101) -> list[BenchmarkCase]:
    """Generate ``n`` unseen random-level screens with independent seeds.

    A random level is a merged chain of 1..3 screens and one solver call
    solves one screen (see :func:`run_benchmark`), so a benchmark case is a
    screen: merged levels are generated in order and their screens become
    the cases until ``n`` are collected.
    """
    if not is_dynamic_level(level_id):
        raise ValueError(f"Level {level_id} is not a dynamic/random level")
    get_preset(level_id)  # validate preset exists
    cases = []
    level_seed = base_seed + 1000
    while len(cases) < n:
        level = generate_random_level(level_id=level_id, seed=level_seed)
        for index in range(section_count(level)):
            # Spaced seeds to avoid correlated solver runs.
            seed = base_seed + 1000 + len(cases)
            cases.append(BenchmarkCase(level_id=level_id, seed=seed,
                                       level=section_level(level, index)))
            if len(cases) == n:
                break
        level_seed += 1
    return cases


def _solve_case(solver: Solver, case: BenchmarkCase,
                time_budget_s: float | None,
                simulation_budget: int | None) -> list:
    """Solve every screen of ``case``: one solver call per screen.

    A merged level is a chain of screens and the solver only sees one screen
    at a time (see ``data.section_level``), so the benchmark does the same.
    Each screen gets its own deterministic seed (``case.seed + index``).
    """
    results = []
    for index in range(section_count(case.level)):
        results.append(solver.solve(
            section_level(case.level, index),
            time_budget_s=time_budget_s,
            simulation_budget=simulation_budget,
            rng_seed=case.seed + index,
        ))
    return results


def _case_message(results, section_successes):
    """One message per case: the solver's own for a single screen."""
    if len(results) == 1:
        return results[0].message
    failed = [str(index) for index, ok in enumerate(section_successes, start=1)
              if not ok]
    if not failed:
        return f"all {len(results)} screens solved"
    return f"{len(results)} screens; unsolved screen(s): {', '.join(failed)}"


def run_benchmark(solver: Solver, cases: list[BenchmarkCase],
                  time_budget_s: float | None = None,
                  simulation_budget: int | None = None,
                  ) -> BenchmarkResult:
    """Run ``solver`` on every case and aggregate results.

    A case is a whole level, which may be several screens: the solver is run
    on each screen on its own and the case counts as a success only when
    every screen was solved (a solved first screen is not enough).  The
    per-case entry keeps ``section_successes`` next to the aggregate.

    Without a ``time_budget_s`` the run is reproducible (same seed -> same
    per-case results).  Passing one makes the outcome depend on machine
    speed; the budget is kept in the result and flagged as not comparable.
    The ``mean_*`` fields are per solver call (one call per screen), so a
    multi-screen case cannot skew them by needing more calls.
    """
    per_case = []
    successes = 0
    total_time = 0.0
    total_sims = 0
    total_params = 0
    total_calls = 0

    for case in cases:
        results = _solve_case(solver, case, time_budget_s, simulation_budget)
        section_successes = [bool(result.success) for result in results]
        ok = all(section_successes)
        successes += 1 if ok else 0
        case_time = sum(result.solve_time_s for result in results)
        case_sims = sum(result.total_simulations for result in results)
        case_params = sum(
            len(result.best.params) if result.best is not None else 0
            for result in results
        )
        total_time += case_time
        total_sims += case_sims
        total_params += case_params
        total_calls += len(results)
        templates = {result.best.template if result.best else None
                     for result in results}
        per_case.append({
            "level_id": case.level_id,
            "seed": case.seed,
            "success": ok,
            "sections": len(results),
            "section_successes": section_successes,
            "solve_time_s": case_time,
            "simulations": case_sims,
            # The worst screen's score: a case is only as good as its
            # hardest screen.
            "best_score": min(result.best_score for result in results),
            "n_params": case_params,
            "template": templates.pop() if len(templates) == 1 else None,
            "message": _case_message(results, section_successes),
        })

    n = len(cases)
    return BenchmarkResult(
        solver_name=solver.name,
        solver_version=solver.version,
        n_cases=n,
        successes=successes,
        success_rate=(successes / n) if n else 0.0,
        mean_solve_time_s=(total_time / total_calls) if total_calls else 0.0,
        mean_simulations=(int(round(total_sims / total_calls))
                          if total_calls else 0),
        mean_params=(total_params / total_calls) if total_calls else 0.0,
        success_times_s=[c["solve_time_s"] for c in per_case if c["success"]],
        per_case=per_case,
        time_budget_s=time_budget_s,
    )
