"""Replay records keep the level section of each launch (old saves read as section 0)."""

import math

import pytest

from vector_drift import replay
from vector_drift.replay import ReplayRecord, cap_frames, normalize_records

FRAMES = [{"t": 0.0, "x": -7.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "fx": 5.0, "fy": 0.0}]


def _record(**extra):
    rec = {"level_id": 9, "ship_id": "ship02", "fx_text": "5", "fy_text": "0",
           "outcome": "Outcome.REACHED", "frames": FRAMES, "created_at": 100.0, "seed": None,
           "consumed_pickups": [[1.0, 2.0]], "obstacle_centers": [[0.0, 3.0]]}
    rec.update(extra)
    return rec


def test_section_index_survives_normalize_records():
    (out,) = normalize_records([_record(section_index=1)])
    assert out["section_index"] == 1


def test_section_index_survives_a_round_trip():
    rec = ReplayRecord.from_dict(_record(section_index=2))
    assert rec.section_index == 2
    assert ReplayRecord.from_dict(rec.to_dict()).section_index == 2


def test_an_old_record_without_the_field_is_section_zero_and_otherwise_unchanged():
    old = _record()
    (out,) = normalize_records([old])
    assert out["section_index"] == 0
    for key, value in old.items():
        assert out[key] == value, key


@pytest.mark.parametrize("value", [None, "1", "abc", -1, -7, 1.5, True, [1]])
def test_a_bad_section_index_reads_as_zero(value):
    (out,) = normalize_records([_record(section_index=value)])
    assert out["section_index"] == 0
    assert out["level_id"] == 9 and out["frames"] == FRAMES       # the record is kept


def test_the_default_record_is_section_zero():
    assert ReplayRecord().section_index == 0
    assert ReplayRecord().to_dict()["section_index"] == 0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_a_non_finite_created_at_is_replaced(value):
    # It is the sort key of normalize_records, so it must be a real number.
    assert math.isfinite(ReplayRecord.from_dict(_record(created_at=value)).created_at)


def test_text_fields_are_always_read_as_strings():
    rec = ReplayRecord.from_dict(_record(fx_text=None, fy_text=12, outcome=None, ship_id=7))
    assert (rec.fx_text, rec.fy_text, rec.outcome, rec.ship_id) == ("", "12", "", "7")


# --- the per-replay frame cap ----------------------------------------------------------

def _many(n, warp_at=()):
    return [{"t": i / 120, "x": float(i), "y": 0.0, "vx": 1.0, "vy": 0.0,
             "fx": 0.0, "fy": 0.0, **({"warp": True} if i in warp_at else {})}
            for i in range(n)]


def test_a_short_frame_list_is_untouched():
    frames = _many(5)
    assert cap_frames(frames, limit=5) == frames


def test_the_frame_cap_keeps_the_first_and_last_frames_in_order():
    frames = _many(100)
    kept = cap_frames(frames, limit=10)

    assert len(kept) == 10
    assert kept[0] is frames[0] and kept[-1] is frames[-1]
    positions = [frames.index(f) for f in kept]        # a subsequence, in order
    assert positions == sorted(set(positions))
    times = [f["t"] for f in kept]
    assert times == sorted(times)


def test_the_frame_cap_never_moves_a_warp_marker():
    frames = _many(1000, warp_at={317})
    kept = cap_frames(frames, limit=10)

    (warped,) = [f for f in kept if f.get("warp")]
    assert warped is frames[317]                       # the marker stayed on its own frame
    assert sum(1 for f in frames if f.get("warp")) == 1


def test_the_frame_cap_still_works_when_every_sample_is_a_warp():
    frames = _many(100, warp_at=set(range(100)))
    kept = cap_frames(frames, limit=10)

    assert len(kept) == 10
    assert kept[0] is frames[0] and kept[-1] is frames[-1]
    assert all(f.get("warp") for f in kept)


def test_an_old_record_with_too_many_frames_loads_capped(monkeypatch):
    monkeypatch.setattr(replay, "MAX_REPLAY_FRAMES", 5)
    old = _record(frames=_many(50))

    rec = ReplayRecord.from_dict(old)

    assert len(rec.frames) == 5
    assert rec.frames[0].x == 0.0 and rec.frames[-1].x == 49.0
    assert len(rec.to_dict()["frames"]) == 5


def test_a_capped_record_round_trips(monkeypatch):
    monkeypatch.setattr(replay, "MAX_REPLAY_FRAMES", 7)
    rec = ReplayRecord.from_dict(_record(frames=_many(40, warp_at={20})))

    once = rec.to_dict()
    twice = ReplayRecord.from_dict(once).to_dict()

    assert once == twice
    assert len(once["frames"]) == 7
    assert once["frames"][-1]["x"] == 39.0
    assert [f for f in once["frames"] if f.get("warp")] == [{"t": 20 / 120, "x": 20.0, "y": 0.0,
                                                             "vx": 1.0, "vy": 0.0, "fx": 0.0,
                                                             "fy": 0.0, "warp": True}]


# --- how many replays are kept ----------------------------------------------------------

def test_newest_records_keeps_the_newest_by_time_not_position():
    oldest_first = [_record(created_at=float(i)) for i in range(1, 6)]
    kept = replay.newest_records(oldest_first, capacity=3)
    assert [r["created_at"] for r in kept] == [3.0, 4.0, 5.0]

    newest_first = list(reversed(oldest_first))
    kept = replay.newest_records(newest_first, capacity=3)
    assert [r["created_at"] for r in kept] == [5.0, 4.0, 3.0]      # order kept


def test_newest_records_keeps_a_short_list_untouched():
    records = [_record(created_at=1.0), _record(created_at=2.0)]
    assert replay.newest_records(records, capacity=10) == records


def test_a_record_without_a_time_counts_as_the_oldest():
    records = [{"level_id": 1}, _record(created_at=5.0)]
    assert replay.newest_records(records, capacity=1) == [_record(created_at=5.0)]


def test_newest_records_reads_record_objects_too():
    records = [ReplayRecord(created_at=float(i)) for i in range(5)]
    kept = replay.newest_records(records, capacity=2)
    assert [r.created_at for r in kept] == [3.0, 4.0]


def test_normalize_records_keeps_max_replays():
    many = [_record(created_at=float(i)) for i in range(replay.MAX_REPLAYS + 5)]
    out = normalize_records(many)
    assert len(out) == replay.MAX_REPLAYS
    assert out[0]["created_at"] == float(replay.MAX_REPLAYS + 4)   # newest first
    assert out[-1]["created_at"] == 5.0
