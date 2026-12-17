"""The local play log: one JSON line per event, never a crash, never uploaded."""

import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from vector_drift import play_log
from vector_drift.play_log import PlayLog
from vector_drift.preferences import GamePreferences
from vector_drift.scenes.base import SceneManager


def _lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- the record --------------------------------------------------------------------------

def test_a_record_is_one_json_line_with_version_time_and_event(tmp_path):
    path = tmp_path / "play_log.jsonl"
    log = PlayLog(path)
    log.record("launch", fx="x + 1", fy="0", level=3)
    log.record("app_start")
    first, second = _lines(path)
    assert list(first)[:3] == ["v", "t", "event"]
    assert first["v"] == 1 and first["event"] == "launch"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", first["t"])
    assert (first["fx"], first["fy"], first["level"]) == ("x + 1", "0", 3)
    assert second["event"] == "app_start" and set(second) == {"v", "t", "event"}


def test_the_file_is_utf8_and_keeps_non_ascii_text(tmp_path):
    path = tmp_path / "play_log.jsonl"
    PlayLog(path).record("lesson_page", lesson="向量場")
    assert "向量場" in path.read_text(encoding="utf-8")


def test_fields_never_replace_the_fixed_keys(tmp_path):
    path = tmp_path / "play_log.jsonl"
    PlayLog(path).record("launch", v=7, event="other")
    (entry,) = _lines(path)
    assert entry["v"] == 1 and entry["event"] == "launch"


def test_long_strings_are_cut_to_500_characters(tmp_path):
    path = tmp_path / "play_log.jsonl"
    PlayLog(path).record("launch_blocked", fx="x" * 900, errors=["e" * 700, None], short="ok")
    (entry,) = _lines(path)
    assert entry["fx"] == "x" * 500
    assert entry["errors"] == ["e" * 500, None]
    assert entry["short"] == "ok"


def test_the_directory_is_made_when_missing(tmp_path):
    path = tmp_path / "a" / "b" / "play_log.jsonl"
    PlayLog(path).record("app_start")
    assert len(_lines(path)) == 1


def test_disabled_writes_nothing_and_follows_the_switch(tmp_path):
    path = tmp_path / "play_log.jsonl"
    on = {"value": False}
    log = PlayLog(path, enabled=lambda: on["value"])
    log.record("launch")
    assert not path.exists()
    on["value"] = True
    log.record("launch")
    assert len(_lines(path)) == 1


# --- errors never reach the game ---------------------------------------------------------

def test_an_unwritable_path_warns_once_and_never_raises(tmp_path, caplog):
    folder = tmp_path / "play_log.jsonl"
    folder.mkdir()                              # a folder where the file should be
    log = PlayLog(folder)
    with caplog.at_level(logging.WARNING, logger=play_log.__name__):
        log.record("launch")
        log.record("launch")
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


def test_a_value_that_cannot_be_serialized_is_not_fatal(tmp_path, caplog):
    path = tmp_path / "play_log.jsonl"
    log = PlayLog(path)
    with caplog.at_level(logging.WARNING, logger=play_log.__name__):
        log.record("launch", thing=object())
        log.record("launch", time=float("nan"))
    log.record("launch", fx="1")
    assert [entry.get("fx") for entry in _lines(path)] == ["1"]     # no half or invalid lines
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


def test_a_full_disk_is_not_fatal(tmp_path, monkeypatch):
    path = tmp_path / "play_log.jsonl"

    def full(*_a, **_k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(play_log, "open", full, raising=False)
    PlayLog(path).record("launch")              # no exception


def test_a_broken_switch_is_not_fatal(tmp_path):
    def broken():
        raise RuntimeError("no preferences")

    PlayLog(tmp_path / "play_log.jsonl", enabled=broken).record("launch")


# --- rotation ----------------------------------------------------------------------------

def test_a_file_over_10_mb_becomes_play_log_1(tmp_path):
    path = tmp_path / "play_log.jsonl"
    old = tmp_path / "play_log.1.jsonl"
    old.write_text("older\n", encoding="utf-8")
    with open(path, "wb") as handle:
        handle.truncate(10 * 1024 * 1024 + 1)
    PlayLog(path).record("launch")
    assert old.stat().st_size == 10 * 1024 * 1024 + 1      # the old one is replaced
    assert [entry["event"] for entry in _lines(path)] == ["launch"]


def test_a_file_of_exactly_10_mb_is_kept(tmp_path):
    path = tmp_path / "play_log.jsonl"
    with open(path, "wb") as handle:
        handle.truncate(10 * 1024 * 1024)
    PlayLog(path).record("launch")
    assert not (tmp_path / "play_log.1.jsonl").exists()
    assert path.stat().st_size > 10 * 1024 * 1024


WRITER = """
import sys
from vector_drift.play_log import PlayLog

log = PlayLog(sys.argv[1])
for index in range(int(sys.argv[2])):
    if not log.record("worker", n=index):
        raise SystemExit(f"event {index} was dropped")
"""


def _run_writers(path, count, writers):
    """Run ``writers`` processes appending ``count`` events each; fail on any error."""
    script = path.parent / "play_log_writer.py"
    script.write_text(WRITER, encoding="utf-8")
    env = dict(os.environ)
    root = str(Path(__file__).resolve().parent.parent)
    env["PYTHONPATH"] = root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    processes = [subprocess.Popen([sys.executable, str(script), str(path), str(count)],
                                  cwd=script.parent, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(writers)]
    for process in processes:
        out, err = process.communicate(timeout=120)
        assert process.returncode == 0, out + err


def test_concurrent_processes_keep_every_event_whole(tmp_path):
    path = tmp_path / "play_log.jsonl"
    _run_writers(path, 800, 4)
    entries = _lines(path)                     # a garbled line would raise here
    assert len(entries) == 3200
    assert sorted(entry["n"] for entry in entries) == sorted(list(range(800)) * 4)


def test_a_failed_rotation_still_appends_the_event(tmp_path, monkeypatch):
    path = tmp_path / "play_log.jsonl"
    log = PlayLog(path)
    log.record("old")
    log.max_bytes = 0

    def busy(*_args, **_kwargs):
        raise PermissionError("the log is briefly locked")

    monkeypatch.setattr(play_log.os, "replace", busy)
    assert log.record("launch") is True
    assert [entry["event"] for entry in _lines(path)] == ["old", "launch"]


# --- the preference ----------------------------------------------------------------------

def test_the_play_log_preference_is_on_by_default(tmp_path):
    assert GamePreferences(tmp_path / "missing.json").play_log is True
    assert GamePreferences().play_log is True


@pytest.mark.parametrize("saved", [{}, {"play_log": None}, {"play_log": 0}, {"play_log": "no"}])
def test_only_a_saved_false_turns_it_off(tmp_path, saved):
    path = tmp_path / "game_settings.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    assert GamePreferences(path).play_log is True


def test_the_preference_is_saved_and_read_back(tmp_path):
    path = tmp_path / "game_settings.json"
    preferences = GamePreferences(path)
    preferences.play_log = False
    assert preferences.save()
    assert json.loads(path.read_text(encoding="utf-8"))["play_log"] is False
    assert GamePreferences(path).play_log is False


# --- the scene manager -------------------------------------------------------------------

def _audio():
    return SimpleNamespace(play=lambda *a, **k: None)


def test_a_manager_without_a_play_log_logs_nothing():
    manager = SceneManager(_audio())
    assert manager.play_log is None
    manager.log("launch", fx="1")               # no error, nothing to write to


def test_the_manager_passes_events_to_its_play_log(tmp_path):
    path = tmp_path / "play_log.jsonl"
    manager = SceneManager(_audio(), play_log=PlayLog(path))
    manager.log("launch", fx="1")
    (entry,) = _lines(path)
    assert (entry["event"], entry["fx"]) == ("launch", "1")


def test_a_failing_play_log_never_reaches_the_scene():
    class Broken:
        def record(self, *_a, **_k):
            raise RuntimeError("broken")

    SceneManager(_audio(), play_log=Broken()).log("launch")


# --- main.py -----------------------------------------------------------------------------

def test_main_logs_to_the_home_folder_and_follows_the_preference(tmp_path, monkeypatch):
    import main
    from vector_drift.account import persistence

    monkeypatch.setattr(persistence.Path, "home", classmethod(lambda cls: tmp_path))
    preferences = GamePreferences(tmp_path / "game_settings.json")
    log = main.make_play_log(preferences)
    assert log.path == tmp_path / ".vector_drift" / "play_log.jsonl"
    log.record("app_start")
    preferences.play_log = False
    log.record("launch")
    assert [entry["event"] for entry in _lines(log.path)] == ["app_start"]
