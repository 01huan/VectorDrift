"""Persistent storage for simulation records.

Design goals:
* Append-only JSONL so crashes never corrupt earlier records.
* Summary records (no trajectory) live alongside full records; callers choose
  which to read.  This avoids unbounded growth from full trajectories.
* Configurable record cap with FIFO eviction and score-based retention.
* Schema version recorded per file; readers can detect old schemas.
* Fully offline: standard library only.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

from .data import (
    SCHEMA_NAME,
    SCHEMA_VERSION,
    SimulationRecord,
    dict_to_record,
)


@dataclass
class StoreConfig:
    """Configuration for :class:`JSONLStore`."""

    path: Path | str = Path("solver_data") / "simulations.jsonl"
    max_records: int = 50_000
    keep_best_n: int = 500
    keep_success_n: int = 200
    summary_only_after: int = 10_000
    auto_compact: bool = True


class JSONLStore:
    """Append-only JSONL store of :class:`SimulationRecord` objects.

    Writes are serialized by a per-instance lock, so ``add`` and ``compact``
    are safe to call from several threads of one process.  Multiple processes
    writing the same file are out of scope.
    """

    def __init__(self, config: StoreConfig | None = None):
        self.config = config or StoreConfig()
        self.path = Path(self.config.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._written_this_session: int = 0
        # A non-empty file already carries its header: a new session appends
        # records only, never a second header line mid-file.
        self._header_written = self.path.exists() and self.path.stat().st_size > 0

    def add(self, record: SimulationRecord, include_trajectory: bool = True) -> None:
        line = json.dumps(record.to_dict(include_trajectory=include_trajectory),
                          ensure_ascii=False)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                if not self._header_written:
                    # Re-check the actual file: another store instance may have
                    # created content since __init__. Only an empty file gets a
                    # header.
                    if fh.tell() == 0:
                        fh.write(json.dumps({
                            "_header": {
                                "schema_name": SCHEMA_NAME,
                                "schema_version": SCHEMA_VERSION,
                            }
                        }, ensure_ascii=False) + "\n")
                    self._header_written = True
                fh.write(line + "\n")
            self._written_this_session += 1

    def add_many(self, records: list[SimulationRecord],
                 include_trajectory: bool = True) -> None:
        for r in records:
            self.add(r, include_trajectory=include_trajectory)

    def iter_records(self, include_trajectory: bool = False) -> Iterator[SimulationRecord]:
        """Yield records from disk.  Skips the header line and malformed lines.

        When ``include_trajectory`` is False the trajectory is stripped from
        each line before decoding, so summary reads do not pay the memory
        cost of full flight paths.
        """
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                if "_header" in obj:
                    continue
                if not include_trajectory:
                    obj.pop("trajectory", None)
                try:
                    yield dict_to_record(obj)
                except Exception:
                    continue

    def all_records(self, include_trajectory: bool = False) -> list[SimulationRecord]:
        return list(self.iter_records(include_trajectory=include_trajectory))

    def successful(self, include_trajectory: bool = False) -> list[SimulationRecord]:
        return [r for r in self.iter_records(include_trajectory=include_trajectory)
                if r.success]

    def failures(self, include_trajectory: bool = False) -> list[SimulationRecord]:
        return [r for r in self.iter_records(include_trajectory=include_trajectory)
                if not r.success and r.outcome != "running"]

    def near_success(self, threshold: float = 0.5,
                     include_trajectory: bool = False) -> list[SimulationRecord]:
        return [r for r in self.iter_records(include_trajectory=include_trajectory)
                if not r.success and 0 < r.min_dist_to_target <= threshold]

    def count(self) -> int:
        return sum(1 for _ in self.iter_records())

    def success_count(self) -> int:
        return sum(1 for r in self.iter_records() if r.success)

    def schema_info(self) -> dict | None:
        if not self.path.exists():
            return None
        with self.path.open("r", encoding="utf-8") as fh:
            first = fh.readline().strip()
        if not first:
            return None
        try:
            obj = json.loads(first)
        except json.JSONDecodeError:
            return None
        if not isinstance(obj, dict):
            return None
        return obj.get("_header")

    def compact(self) -> int:
        """Enforce record caps and trajectory pruning.  Returns records removed.

        Holds the store lock for the whole read-modify-write so records added
        concurrently are not dropped by the rewrite.
        """
        with self._lock:
            records = self.all_records(include_trajectory=True)
            if not records:
                return 0

            ordered = sorted(records, key=lambda r: r.timestamp)
            cutoff_idx = max(0, len(ordered) - self.config.summary_only_after)
            for i, r in enumerate(ordered):
                if i < cutoff_idx and r.trajectory is not None:
                    r.trajectory = None

            cap = max(0, self.config.max_records)
            if len(ordered) <= cap:
                self._rewrite(ordered)
                return 0

            # Protection is score-based: the best `keep_best_n` records overall,
            # plus the best `keep_success_n` successful records.  Protecting every
            # success unconditionally made the cap unenforceable.
            by_score = sorted(
                ordered,
                key=lambda r: (r.score, r.timestamp, r.record_id),
                reverse=True,
            )
            keep_ids = {r.record_id
                        for r in by_score[: max(0, self.config.keep_best_n)]}
            successes = [r for r in by_score if r.success]
            keep_ids.update(r.record_id
                            for r in successes[: max(0, self.config.keep_success_n)])

            # Single pass eviction: unprotected records first, oldest first (FIFO),
            # then - only when protected records alone exceed the cap - the
            # lowest-score protected records, so the highest scores survive.
            evict_count = len(ordered) - cap
            evict_object_ids: set[int] = set()
            unprotected = [r for r in ordered if r.record_id not in keep_ids]
            for r in unprotected[:evict_count]:
                evict_object_ids.add(id(r))
            remaining = evict_count - len(evict_object_ids)
            if remaining > 0:
                protected = sorted(
                    (r for r in ordered if r.record_id in keep_ids),
                    key=lambda r: (r.score, not r.success, r.timestamp, r.record_id),
                )
                for r in protected[:remaining]:
                    evict_object_ids.add(id(r))

            kept = [r for r in ordered if id(r) not in evict_object_ids]
            self._rewrite(kept)
            return len(ordered) - len(kept)

    def _rewrite(self, records: list[SimulationRecord]) -> None:
        with self._lock:
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            with tmp.open("w", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "_header": {
                        "schema_name": SCHEMA_NAME,
                        "schema_version": SCHEMA_VERSION,
                    }
                }, ensure_ascii=False) + "\n")
                for r in records:
                    fh.write(json.dumps(r.to_dict(include_trajectory=r.trajectory is not None),
                                        ensure_ascii=False) + "\n")
            os.replace(tmp, self.path)
            self._header_written = True

    def export_json(self, dest: Path | str, include_trajectory: bool = False) -> int:
        records = self.all_records(include_trajectory=include_trajectory)
        out = [r.to_dict(include_trajectory=include_trajectory) for r in records]
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
        return len(out)

    def close(self) -> int:
        if self.config.auto_compact:
            return self.compact()
        return 0
