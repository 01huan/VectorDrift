from vector_drift.solver.benchmark import (
    BenchmarkCase,
    BenchmarkResult,
    generate_benchmark_levels,
    run_benchmark,
)
from vector_drift.solver.interface import SolveResult, SimulationSpec
from vector_drift.level_presets import RANDOM_LEVEL_ID


class FakeSolver:
    name = "fake"
    version = "0.1"

    def solve(self, level, *, time_budget_s=None, simulation_budget=None, rng_seed=None):
        best = SimulationSpec(template="t", fx_text="x", fy_text="y", params={"a": 1.0})
        return SolveResult(
            solver_name=self.name,
            solver_version=self.version,
            level_id=level.id,
            level_seed=rng_seed,
            success=True,
            best=best,
            best_score=1.0,
            total_simulations=3,
            solve_time_s=0.1,
        )


def test_generate_benchmark_levels():
    cases = generate_benchmark_levels(n=2, level_id=RANDOM_LEVEL_ID)
    assert len(cases) == 2
    assert all(c.level_id == RANDOM_LEVEL_ID for c in cases)
    assert cases[0].seed != cases[1].seed


def test_generate_benchmark_levels_invalid():
    try:
        generate_benchmark_levels(n=1, level_id=1)
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_generate_benchmark_levels_defaults_to_the_random_level():
    # The old default (level_id=8) was not a dynamic level, so a plain
    # generate_benchmark_levels() call always raised ValueError.
    cases = generate_benchmark_levels(n=1)
    assert len(cases) == 1
    assert cases[0].level_id == RANDOM_LEVEL_ID


class RecordingFakeSolver(FakeSolver):
    def __init__(self):
        self.calls = []

    def solve(self, level, *, time_budget_s=None, simulation_budget=None, rng_seed=None):
        self.calls.append(time_budget_s)
        return super().solve(level, time_budget_s=time_budget_s,
                             simulation_budget=simulation_budget, rng_seed=rng_seed)


def test_benchmark_is_reproducible_without_a_time_budget():
    cases = generate_benchmark_levels(n=2, level_id=RANDOM_LEVEL_ID)
    solver_a = RecordingFakeSolver()
    first = run_benchmark(solver_a, cases, simulation_budget=5)
    second = run_benchmark(RecordingFakeSolver(), cases, simulation_budget=5)
    # No wall-clock budget reaches the solver by default...
    assert solver_a.calls == [None, None]
    # ...so the same seeds produce identical per-case results.
    assert first.per_case == second.per_case
    assert first.to_dict()["time_budget_s"] is None
    assert first.to_dict()["comparable"] is True


def test_benchmark_marks_a_time_budget_as_not_comparable():
    cases = generate_benchmark_levels(n=1, level_id=RANDOM_LEVEL_ID)
    res = run_benchmark(FakeSolver(), cases, time_budget_s=1.0, simulation_budget=5)
    d = res.to_dict()
    assert d["time_budget_s"] == 1.0
    assert d["comparable"] is False


def test_run_benchmark_and_result(tmp_path):
    cases = generate_benchmark_levels(n=2, level_id=RANDOM_LEVEL_ID)
    res = run_benchmark(FakeSolver(), cases, time_budget_s=1.0, simulation_budget=5)
    assert res.n_cases == 2
    assert res.successes == 2
    assert res.success_rate == 1.0
    assert res.mean_simulations == 3
    assert res.mean_params == 1.0
    d = res.to_dict()
    assert d["solver_name"] == "fake"
    assert "stability_success_rate_std" in d
    # save_json
    dest = tmp_path / "bench.json"
    res.save_json(dest)
    assert dest.exists()


def test_benchmark_result_empty_cases():
    res = BenchmarkResult(
        solver_name="x", solver_version="1", n_cases=0, successes=0,
        success_rate=0.0, mean_solve_time_s=0.0, mean_simulations=0, mean_params=0.0,
    )
    assert res.to_dict()["stability_success_rate_std"] == 0.0
