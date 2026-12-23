import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from vector_drift.solver import PSOSolver, PSOConfig, SolverError
from vector_drift.solver.data import SimulationOutcome
from vector_drift.data import (PickupSpec, SectionSpec, get_level,
                               multi_section_level)

LEVEL = get_level(1)


def test_invalid_config_raises_solver_error_instead_of_hanging():
    # n_particles=0 used to spin forever: an empty swarm never runs a
    # simulation, so the max_simulations cap could never be reached.
    with pytest.raises(SolverError):
        PSOSolver(PSOConfig(n_particles=0, max_simulations=5, seed=1)).solve(
            LEVEL, rng_seed=1)
    with pytest.raises(SolverError):
        PSOSolver(PSOConfig(n_particles=4, velocity_scale=-0.5,
                            max_simulations=5, seed=1)).solve(LEVEL, rng_seed=1)


def test_pso_tiny_budget():
    solver = PSOSolver(PSOConfig(n_particles=4, max_simulations=5, seed=1))
    result = solver.solve(LEVEL, simulation_budget=5, rng_seed=1)
    assert result.total_simulations <= 5
    assert result.pso_iterations >= 0


def test_pso_single_template():
    for key in ("trig_poly", "rich_combo", "general_poly"):
        solver = PSOSolver(PSOConfig(template_key=key, n_particles=4, max_simulations=8, seed=2))
        result = solver.solve(LEVEL, simulation_budget=8, rng_seed=2)
        assert isinstance(result.success, bool)


def test_pso_time_budget_zero():
    solver = PSOSolver(PSOConfig(n_particles=4, max_simulations=8, seed=3))
    result = solver.solve(LEVEL, time_budget_s=0.0, simulation_budget=8, rng_seed=3)
    assert result.total_simulations <= 8


def test_zero_budget_result_is_finite_and_serializable():
    solver = PSOSolver(PSOConfig(n_particles=4, seed=1))
    result = solver.solve(LEVEL, simulation_budget=0, rng_seed=1)
    assert result.best is None
    assert result.best_score == 0.0 and math.isfinite(result.best_score)


def test_the_retained_simulations_stay_bounded(monkeypatch):
    from vector_drift.solver import pso as pso_module

    def fake_evaluate(**kwargs):
        record = SimpleNamespace(score=0.1, outcome=SimulationOutcome.TIMEOUT, money=0)
        return SimpleNamespace(record=record)

    monkeypatch.setattr(pso_module, "evaluate_candidate", fake_evaluate)
    solver = PSOSolver(PSOConfig(template_key="target_attract", n_particles=4,
                                 max_simulations=1000, n_workers=1, seed=7))
    result = solver.solve(LEVEL, rng_seed=7)
    assert result.total_simulations == 1000          # the count stays exact
    assert len(result.simulations) <= 400            # the records are trimmed


def test_early_stop_on_success_stops_the_whole_search(monkeypatch):
    from vector_drift.solver import pso as pso_module

    calls = []

    def fake_evaluate(**kwargs):
        calls.append(1)
        record = SimpleNamespace(score=1.5, outcome=SimulationOutcome.REACHED, money=0)
        return SimpleNamespace(record=record)

    monkeypatch.setattr(pso_module, "evaluate_candidate", fake_evaluate)
    # One gold coin keeps a REACHED-with-0-coins candidate from counting as
    # optimal, so only early_stop_on_success can end the search this soon.
    level = replace(LEVEL, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.3, kind="money"),))
    solver = PSOSolver(PSOConfig(template_key="target_attract", n_particles=4,
                                 max_simulations=1000, n_workers=1, seed=5,
                                 early_stop_on_success=True))
    result = solver.solve(level, rng_seed=5)
    assert result.success
    # One initial swarm plus one iteration, then stop (a restart would go on).
    assert result.total_simulations == 8
    assert len(calls) == 8


def test_multi_section_money_counts_only_the_screen_being_flown(monkeypatch):
    from vector_drift.solver import pso as pso_module

    def coin(x):
        return PickupSpec(center=(x, 0.0), radius=0.3, kind="money")

    # A multi-section level mirrors section 1 in its own fields. The flight
    # only ever flies that first screen, so its coins count once and the
    # later section's coins must not raise the "all coins" bar.
    level = multi_section_level(
        998, "Mirrored", "ship01",
        (
            SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0),
                        pickups=(coin(-2.0), coin(-1.0))),
            SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0),
                        pickups=(coin(1.0),)),
        ),
    )
    from vector_drift import config
    first_screen = len(level.pickups) * config.MONEY_PICKUP_VALUE

    def fake_evaluate(**kwargs):
        record = SimpleNamespace(score=1.5, outcome=SimulationOutcome.REACHED,
                                 money=first_screen)
        return SimpleNamespace(record=record)

    monkeypatch.setattr(pso_module, "evaluate_candidate", fake_evaluate)
    solver = PSOSolver(PSOConfig(template_key="target_attract", n_particles=4,
                                 max_simulations=1000, n_workers=1, seed=5))
    result = solver.solve(level, rng_seed=5)
    # One initial swarm plus one iteration, then the optimal stop fires.
    assert result.total_simulations == 8
