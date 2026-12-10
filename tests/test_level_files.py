"""Level export/import files: JSON serialization and public-data validation."""

import json

import pytest

from vector_drift import level_files
from vector_drift.data import (
    HoleSpec, LevelSpec, ObstacleSpec, PickupSpec, SectionSpec,
)
from vector_drift.data_models import multi_section_level


def _level(level_id=1234, **extra):
    base = dict(
        id=level_id,
        name="Test Level",
        start=(-7.0, 0.0),
        target_center=(7.0, 1.0),
        target_radius=1.0,
        ship_id="ship01",
        time_limit=12.5,
        lives=3,
        obstacles=(ObstacleSpec(center=(0.0, 0.0), radius=0.5),),
        pickups=(PickupSpec(center=(2.0, 1.0), radius=0.4, kind="shield"),),
        holes=(HoleSpec(black_center=(3.0, 0.0), white_center=(4.5, 0.0), radius=0.6),),
    )
    base.update(extra)
    return LevelSpec(**base)


def _section(start_x, target_x):
    return SectionSpec(
        start=(start_x, 0.0),
        target_center=(target_x, 0.0),
        target_radius=1.0,
        time_limit=8.0,
        obstacles=(ObstacleSpec(center=(start_x + 1.0, 0.5), radius=0.4),),
        pickups=(PickupSpec(center=(start_x + 2.0, 0.0), radius=0.3, kind="life"),),
        holes=(),
    )


def test_an_exported_level_round_trips_through_the_validator():
    level = _level()
    spec = level_files.parse_level_file(level_files.level_file_text(level), 4321)
    assert spec.id == 4321            # the local id, never the one stored in the file
    assert spec.name == "Test Level"
    assert spec.start == (-7.0, 0.0)
    assert spec.target_center == (7.0, 1.0)
    assert spec.time_limit == 12.5
    assert spec.lives == 3
    assert spec.obstacles[0].center == (0.0, 0.0)
    assert spec.pickups[0].kind == "shield"
    assert spec.holes[0].white_center == (4.5, 0.0)
    assert spec.sections == ()


def test_a_multi_section_level_round_trips():
    level = multi_section_level(
        id=55, name="Two Screens", ship_id="ship01",
        sections=(_section(-7.0, 7.0), _section(0.0, 6.0)),
    )
    spec = level_files.parse_level_file(level_files.level_file_text(level), 1000)
    assert len(spec.sections) == 2
    assert spec.sections[0].target_center == (7.0, 0.0)
    assert spec.sections[1].start == (0.0, 0.0)
    assert spec.sections[1].pickups[0].kind == "life"


def test_the_file_id_is_ignored_like_a_community_upload():
    raw = {"id": 1, "start": [0.0, 0.0], "target_center": [5.0, 0.0], "target_radius": 1.0}
    spec = level_files.parse_level_file(json.dumps(raw), 1000)
    assert spec.id == 1000


@pytest.mark.parametrize("text, message", [
    (None, "text"),
    ("not json", "JSON"),
    ("[1, 2]", "object"),
    # Nested too deeply: older json raises RecursionError (reported as JSON),
    # Python 3.14's parser reads it and the shape check rejects the list.
    ("[" * 20000 + "]" * 20000, "JSON|object"),
], ids=["not-text", "not-json", "not-object", "too-deep"])
def test_malformed_documents_are_rejected(text, message):
    with pytest.raises(ValueError, match=message):
        level_files.parse_level_file(text, 1000)


def test_a_huge_integer_is_reported_as_invalid_level_data():
    raw = ('{"start": [0, 0], "target_center": [5, 0], "target_radius": '
           + "9" * 400 + "}")
    with pytest.raises(ValueError, match="invalid level data"):
        level_files.parse_level_file(raw, 1000)


@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_numbers_are_rejected(value):
    raw = ('{"start": [0, 0], "target_center": [5, 0], "target_radius": '
           + value + "}")
    with pytest.raises(ValueError, match="finite"):
        level_files.parse_level_file(raw, 1000)


def test_a_name_with_a_lone_surrogate_is_rejected():
    raw = json.dumps({"name": "bad\ud800name", "start": [0.0, 0.0],
                      "target_center": [5.0, 0.0], "target_radius": 1.0})
    with pytest.raises(ValueError, match="cannot be displayed"):
        level_files.parse_level_file(raw, 1000)


def test_invalid_level_data_is_rejected_by_the_public_validator():
    raw = {"start": [0.0, 0.0], "target_center": [5.0, 0.0], "target_radius": 99.0}
    with pytest.raises(ValueError, match="target_radius"):
        level_files.parse_level_file(json.dumps(raw), 1000)


def test_an_oversized_document_is_rejected():
    with pytest.raises(ValueError, match="too large"):
        level_files.parse_level_file(" " * (level_files.LEVEL_FILE_MAX_BYTES + 1), 1000)


def test_write_adds_the_json_suffix_and_reads_back(tmp_path):
    path = level_files.write_level_file(_level(), tmp_path / "My Level")
    assert path.name == "My Level.json"
    assert path.exists()
    spec = level_files.read_level_file(path, 1000)
    assert spec.name == "Test Level"


def test_write_keeps_an_existing_json_suffix(tmp_path):
    path = level_files.write_level_file(_level(), tmp_path / "level.JSON")
    assert path.name == "level.JSON"


def test_write_appends_the_suffix_instead_of_replacing_another_one(tmp_path):
    path = level_files.write_level_file(_level(), tmp_path / "level.v2")
    assert path.name == "level.v2.json"


def test_read_accepts_a_utf8_bom(tmp_path):
    path = tmp_path / "bom.json"
    path.write_text(level_files.level_file_text(_level()), encoding="utf-8-sig")
    assert level_files.read_level_file(path, 1000).name == "Test Level"


def test_read_rejects_non_utf8_bytes(tmp_path):
    path = tmp_path / "latin1.json"
    path.write_bytes(b'{"name": "\xff", "start": [0, 0]}')
    with pytest.raises(UnicodeDecodeError):
        level_files.read_level_file(path, 1000)


def test_read_rejects_a_file_over_the_size_limit(tmp_path):
    path = tmp_path / "huge.json"
    path.write_text(" " * (level_files.LEVEL_FILE_MAX_BYTES + 1), encoding="utf-8")
    with pytest.raises(ValueError, match="too large"):
        level_files.read_level_file(path, 1000)


def test_read_propagates_a_missing_file(tmp_path):
    with pytest.raises(OSError):
        level_files.read_level_file(tmp_path / "missing.json", 1000)


def test_write_reports_an_unwritable_path(tmp_path):
    with pytest.raises(OSError):
        level_files.write_level_file(_level(), tmp_path / "no-such-dir" / "level.json")


@pytest.mark.parametrize("name, expected", [
    ("Level 1", "Level 1"),
    ("   ", "level"),
    ("", "level"),
    ("a/b:c*?\"<>|", "a_b_c______"),
])
def test_safe_file_stem(name, expected):
    assert level_files.safe_file_stem(name) == expected


def test_safe_file_stem_is_capped():
    assert len(level_files.safe_file_stem("x" * 500)) == 60


def test_dialogs_report_when_tkinter_is_unavailable(monkeypatch):
    def boom():
        raise RuntimeError("no tkinter")

    monkeypatch.setattr(level_files, "_dialog_root", boom)
    with pytest.raises(level_files.FileDialogUnavailable):
        level_files.ask_open_level_path()
    with pytest.raises(level_files.FileDialogUnavailable):
        level_files.ask_save_level_path("level")
