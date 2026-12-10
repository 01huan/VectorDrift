"""Regression tests for ``JSONLStore`` compaction and header handling.

Covers:
* B-07     -- eviction must be single pass, not O(n^2) ``list.remove``.
* B2-NEW-02 -- ``max_records`` must hold even when many records are
  successful, and ``keep_success_n`` must actually limit success protection.
* B2-NEW-04 -- appending from a new session must not add a second header.
"""

import json
import tempfile
from pathlib import Path

import pytest

from vector_drift.solver import (
    JSONLStore,
    SimulationOutcome,
    SimulationRecord,
    StoreConfig,
)
from vector_drift.solver.data import TrajectoryPoint


def _record(i: int, *, score: float, success: bool = False,
            trajectory: list[TrajectoryPoint] | None = None,
            **kwargs) -> SimulationRecord:
    return SimulationRecord(
        record_id=f"rec-{i}",
        timestamp=f"2024-01-01T00:00:{i:02d}+00:00",
        score=float(score),
        success=success,
        outcome=(SimulationOutcome.REACHED if success
                 else SimulationOutcome.TIMEOUT),
        trajectory=trajectory,
        **kwargs,
    )


def _store(tmp: str, **config) -> JSONLStore:
    config.setdefault("auto_compact", False)
    return JSONLStore(StoreConfig(path=Path(tmp) / "sims.jsonl", **config))


def _header_count(path: Path) -> int:
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and "_header" in json.loads(line):
            count += 1
    return count


# --------------------------------------------------------------------------- #
# B-07: eviction must not compare records (no list.remove / pop(0) per victim)
# --------------------------------------------------------------------------- #
def test_compact_never_compares_records(monkeypatch):
    def _boom(self, other):
        raise AssertionError("compact() compared records with __eq__")

    monkeypatch.setattr(SimulationRecord, "__eq__", _boom)
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, max_records=3, keep_best_n=1, keep_success_n=1,
                       summary_only_after=100)
        store.add_many([_record(i, score=i, success=(i % 3 == 0))
                        for i in range(10)])
        assert store.compact() == 7
        assert store.count() == 3


# --------------------------------------------------------------------------- #
# B2-NEW-02: cap enforced even when successes alone exceed it
# --------------------------------------------------------------------------- #
def test_compact_enforces_cap_when_successes_exceed_it():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, max_records=10, keep_best_n=0, keep_success_n=1000,
                       summary_only_after=1000)
        store.add_many([_record(i, score=i + 1, success=True) for i in range(30)])
        assert store.compact() == 20
        survivors = store.successful()
        assert len(survivors) == 10
        # The highest-score successes survive.
        assert sorted(r.score for r in survivors) == list(range(21, 31))


@pytest.mark.parametrize("cap", [0, 1, 5, 12])
def test_cap_is_enforced_for_mixed_records(cap):
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, max_records=cap, keep_best_n=100,
                       keep_success_n=100, summary_only_after=1000)
        store.add_many([_record(i, score=i, success=(i % 2 == 0))
                        for i in range(20)])
        store.compact()
        assert store.count() == min(cap, 20)


def test_keep_best_n_still_protects_the_top_scores():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, max_records=2, keep_best_n=2, keep_success_n=0,
                       summary_only_after=100)
        store.add_many([
            _record(0, score=1, success=True),
            _record(1, score=50),
            _record(2, score=60),
            _record(3, score=70),
        ])
        store.compact()
        assert sorted(r.score for r in store.all_records()) == [60.0, 70.0]


# --------------------------------------------------------------------------- #
# B2-NEW-02: keep_success_n limits how many successes are protected
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("keep_n, expected", [
    (0, [1.0, 2.0, 3.0]),      # nothing protected: plain FIFO
    (1, [1.0, 2.0, 10.0]),     # only the best success is protected
    (3, [8.0, 9.0, 10.0]),     # the three best successes are protected
])
def test_keep_success_n_limits_protected_successes(keep_n, expected):
    # Oldest record has the highest score, so FIFO and score retention differ.
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, max_records=3, keep_best_n=0,
                       keep_success_n=keep_n, summary_only_after=1000)
        store.add_many([_record(i, score=10 - i, success=True)
                        for i in range(10)])
        store.compact()
        assert sorted(r.score for r in store.successful()) == expected


# --------------------------------------------------------------------------- #
# B2-NEW-04: at most one header line, also after reopening an existing store
# --------------------------------------------------------------------------- #
def test_reopened_store_keeps_a_single_header():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sims.jsonl"
        first = JSONLStore(StoreConfig(path=path, auto_compact=False))
        first.add(_record(1, score=1))
        second = JSONLStore(StoreConfig(path=path, auto_compact=False))
        second.add(_record(2, score=2))

        assert _header_count(path) == 1
        assert len(path.read_text(encoding="utf-8").splitlines()) == 3
        assert second.count() == 2


def test_compact_then_add_keeps_a_single_header():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sims.jsonl"
        first = JSONLStore(StoreConfig(path=path, max_records=1, keep_best_n=1,
                                       keep_success_n=1, auto_compact=False))
        first.add(_record(1, score=1))
        first.add(_record(2, score=2))
        first.compact()
        first.add(_record(3, score=3))

        assert _header_count(path) == 1
        assert first.count() == 2


# --------------------------------------------------------------------------- #
# summary_only_after: old trajectories pruned, summary fields untouched
# --------------------------------------------------------------------------- #
def test_compact_prunes_old_trajectories_only():
    def _traj() -> list[TrajectoryPoint]:
        return [TrajectoryPoint(x=1.0, y=2.0, vx=0.5, vy=-0.5, step=0)]

    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp, max_records=100, keep_best_n=100,
                       keep_success_n=100, summary_only_after=2)
        store.add_many([
            _record(i, score=i, trajectory=_traj(), money=i,
                    min_dist_to_target=float(i))
            for i in range(5)
        ])
        store.compact()
        after = sorted(store.all_records(include_trajectory=True),
                       key=lambda r: r.timestamp)
        assert [r.trajectory is not None for r in after] == [
            False, False, False, True, True,
        ]
        assert [r.score for r in after] == [0.0, 1.0, 2.0, 3.0, 4.0]
        assert [r.money for r in after] == [0, 1, 2, 3, 4]
        assert [r.min_dist_to_target for r in after] == [0.0, 1.0, 2.0, 3.0, 4.0]
