"""Regression tests for ``JSONLStore`` robustness.

Covers:
* concurrent ``add`` calls from several threads must keep every record and
  never interleave two writes into one corrupted line,
* ``schema_info`` on a first line that is JSON but not an object returns None,
* ``iter_records`` skips scalar JSON lines instead of raising TypeError.
"""

import json
import tempfile
import threading
from pathlib import Path

import pytest

from vector_drift.solver import JSONLStore, SimulationRecord, StoreConfig


def _record(i: int) -> SimulationRecord:
    return SimulationRecord(
        record_id=f"rec-{i}",
        timestamp=f"2024-01-01T00:00:{i % 60:02d}+00:00",
    )


def _store(tmp: str) -> JSONLStore:
    return JSONLStore(StoreConfig(path=Path(tmp) / "sims.jsonl",
                                  auto_compact=False))


def _add_range(store: JSONLStore, offset: int) -> None:
    for i in range(100):
        store.add(_record(offset + i))


# --------------------------------------------------------------------------- #
# Concurrent writers: the append (header check + write) must be serialized
# --------------------------------------------------------------------------- #
def test_concurrent_adds_keep_every_record():
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp)
        threads = [
            threading.Thread(target=_add_range, args=(store, t * 100))
            for t in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        lines = store.path.read_text(encoding="utf-8").splitlines()
        assert len(lines) == 401  # one header + 4 x 100 records
        # Every line is intact JSON: no two writes were interleaved.
        parsed = [json.loads(line) for line in lines]
        assert sum(1 for obj in parsed if "_header" in obj) == 1
        assert {r.record_id for r in store.all_records()} == {
            f"rec-{i}" for i in range(400)
        }


# --------------------------------------------------------------------------- #
# Damaged first line: schema_info must not assume a JSON object
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("first_line", ["[]", "5", "null"])
def test_schema_info_returns_none_for_non_object_first_line(first_line):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "sims.jsonl"
        path.write_text(first_line + "\n", encoding="utf-8")
        store = JSONLStore(StoreConfig(path=path, auto_compact=False))
        assert store.schema_info() is None


# --------------------------------------------------------------------------- #
# Damaged record lines: iter_records promises to skip malformed lines
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("line", ["5", '"text"', "null", "[1, 2]"])
def test_iter_records_skips_non_object_json_lines(line):
    with tempfile.TemporaryDirectory() as tmp:
        store = _store(tmp)
        store.add(_record(1))
        with store.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

        assert [r.record_id for r in store.iter_records()] == ["rec-1"]
