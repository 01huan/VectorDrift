"""Regression tests: ``SimulationRecord.to_dict`` must keep trajectories.

Covers B2-NEW-01.  ``to_dict(include_trajectory=True)`` used to pop the
trajectory key and never put it back, so the public helpers and
``JSONLStore.add`` silently persisted records without their flight paths.
"""

import json
import tempfile
from pathlib import Path

from vector_drift.solver import (
    JSONLStore,
    SimulationRecord,
    StoreConfig,
    dict_to_record,
    record_to_dict,
)
from vector_drift.solver.data import TrajectoryPoint


def _points() -> list[TrajectoryPoint]:
    return [
        TrajectoryPoint(x=1.0, y=2.0, vx=0.5, vy=-0.5, step=0),
        TrajectoryPoint(x=1.5, y=1.5, vx=0.25, vy=0.0, step=1),
    ]


def _point_dicts() -> list[dict]:
    return [
        {"x": 1.0, "y": 2.0, "vx": 0.5, "vy": -0.5, "step": 0},
        {"x": 1.5, "y": 1.5, "vx": 0.25, "vy": 0.0, "step": 1},
    ]


def _record(**kwargs) -> SimulationRecord:
    return SimulationRecord(record_id="rec-1", level_id=3, score=12.5, **kwargs)


# --------------------------------------------------------------------------- #
# to_dict
# --------------------------------------------------------------------------- #
def test_to_dict_keeps_trajectory_as_plain_dicts():
    d = _record(trajectory=_points()).to_dict()
    assert d["trajectory"] == _point_dicts()


def test_to_dict_keeps_empty_trajectory_as_empty_list():
    assert _record(trajectory=[]).to_dict()["trajectory"] == []


def test_to_dict_sets_trajectory_none_when_not_requested():
    d = _record(trajectory=_points()).to_dict(include_trajectory=False)
    assert d["trajectory"] is None


def test_to_dict_without_trajectory_is_none_either_way():
    rec = _record(trajectory=None)
    assert rec.to_dict()["trajectory"] is None
    assert rec.to_dict(include_trajectory=False)["trajectory"] is None


def test_to_dict_only_trajectory_differs_between_modes():
    rec = _record(trajectory=_points(), start=(1.0, 2.0), final_pos=(3.0, 4.0))
    full = rec.to_dict(include_trajectory=True)
    summary = rec.to_dict(include_trajectory=False)
    assert full["trajectory"] == _point_dicts()
    assert summary["trajectory"] is None
    assert {k: v for k, v in full.items() if k != "trajectory"} == {
        k: v for k, v in summary.items() if k != "trajectory"
    }
    # Other fields keep their existing JSON-ready conversion.
    assert full["start"] == [1.0, 2.0]
    assert full["final_pos"] == [3.0, 4.0]
    assert full["record_id"] == "rec-1"
    assert full["level_id"] == 3
    assert full["score"] == 12.5


# --------------------------------------------------------------------------- #
# from_dict / JSON round-trip
# --------------------------------------------------------------------------- #
def test_from_dict_roundtrips_trajectory_points():
    rec = _record(trajectory=_points(), start=(1.0, 2.0), final_pos=(3.0, 4.0))
    back = SimulationRecord.from_dict(rec.to_dict(include_trajectory=True))
    assert back.trajectory == _points()
    assert back.start == (1.0, 2.0)
    assert back.final_pos == (3.0, 4.0)


def test_from_dict_keeps_empty_trajectory_as_empty_list():
    rec = _record(trajectory=[])
    back = SimulationRecord.from_dict(rec.to_dict(include_trajectory=True))
    assert back.trajectory == []
    assert back.trajectory is not None


def test_json_roundtrip_preserves_trajectory():
    rec = _record(trajectory=_points())
    payload = json.loads(json.dumps(rec.to_dict(include_trajectory=True)))
    assert SimulationRecord.from_dict(payload).trajectory == _points()


def test_public_record_helpers_keep_trajectory():
    rec = _record(trajectory=_points())
    d = record_to_dict(rec)
    assert d["trajectory"] == _point_dicts()
    assert dict_to_record(d).trajectory == _points()
    assert record_to_dict(rec, include_trajectory=False)["trajectory"] is None


# --------------------------------------------------------------------------- #
# JSONLStore
# --------------------------------------------------------------------------- #
def test_jsonl_store_persists_trajectory_by_default():
    with tempfile.TemporaryDirectory() as tmp:
        store = JSONLStore(StoreConfig(path=Path(tmp) / "sims.jsonl"))
        store.add(_record(trajectory=_points()))

        full = store.all_records(include_trajectory=True)
        assert len(full) == 1
        assert full[0].trajectory == _points()

        summary = store.all_records(include_trajectory=False)
        assert len(summary) == 1
        assert summary[0].trajectory is None


def test_jsonl_store_honours_include_trajectory_false():
    with tempfile.TemporaryDirectory() as tmp:
        store = JSONLStore(StoreConfig(path=Path(tmp) / "sims.jsonl"))
        store.add(_record(trajectory=_points()), include_trajectory=False)

        full = store.all_records(include_trajectory=True)
        assert len(full) == 1
        assert full[0].trajectory is None
