"""Level editor Export/Import: offline .json sharing and backup."""

import json

import pygame
import pytest

from vector_drift import level_files
from vector_drift.data import (
    HoleSpec, LevelSpec, ObstacleSpec, PickupSpec, SectionSpec, multi_section_level,
)
from vector_drift.scenes.level_editor import LevelEditorScene

from tests.test_level_editor import _Manager, _event


pytestmark = pytest.mark.usefixtures("pygame_display")


def _editor():
    return LevelEditorScene(_Manager())


def _editor_with_objects():
    editor = _editor()
    editor.name_buffer = "Shared Level"
    editor.obstacles.append({"center": (0.0, 0.0), "radius": 0.5})
    editor.pickups.append({"center": (-2.0, 2.0), "radius": 0.4, "kind": "shield"})
    editor.holes.append({"black_center": (3.0, 0.0), "white_center": (4.5, 0.0), "radius": 0.6})
    return editor


def _export_file(tmp_path, name="Shared Level"):
    editor = _editor_with_objects()
    spec = editor._build_spec(name, reserve_id=False)
    return level_files.write_level_file(spec, tmp_path / f"{name}.json")


# --------------------------------------------------------------------- export
def test_export_writes_json_without_reserving_a_new_id(tmp_path, monkeypatch):
    editor = _editor_with_objects()
    before = editor.session.next_custom_level_id
    target = tmp_path / "out.json"
    monkeypatch.setattr(level_files, "ask_save_level_path", lambda name: target)

    editor._export_level()

    assert target.exists()
    assert editor.session.next_custom_level_id == before
    assert editor.message == "Exported out.json"
    spec = level_files.read_level_file(target, 0)
    assert spec.name == "Shared Level"
    assert len(spec.obstacles) == 1
    assert spec.pickups[0].kind == "shield"


def test_export_cancel_writes_nothing(monkeypatch):
    editor = _editor_with_objects()
    asked = []
    monkeypatch.setattr(level_files, "ask_save_level_path",
                        lambda name: asked.append(name) or None)

    editor._export_level()

    assert asked == ["Shared Level"]
    assert editor.message == ""


def test_export_of_an_overlapping_layout_does_not_open_the_dialog(monkeypatch):
    editor = _editor()
    editor.obstacles.append({"center": (0.0, 0.0), "radius": 0.5})
    editor.obstacles.append({"center": (0.0, 0.0), "radius": 0.5})
    asked = []
    monkeypatch.setattr(level_files, "ask_save_level_path", lambda name: asked.append(name))

    editor._export_level()

    assert asked == []
    assert editor.message == "Objects cannot overlap"


def test_export_validates_the_document_before_writing(tmp_path, monkeypatch):
    editor = _editor()
    editor.target_radius = 0.0      # the public validator rejects this
    asked = []
    monkeypatch.setattr(level_files, "ask_save_level_path", lambda name: asked.append(name))

    editor._export_level()

    assert asked == []
    assert editor.message.startswith("Cannot export:")
    assert "target_radius" in editor.message


def test_export_reports_a_missing_file_dialog(monkeypatch):
    editor = _editor()

    def unavailable(_name):
        raise level_files.FileDialogUnavailable("no tk")

    monkeypatch.setattr(level_files, "ask_save_level_path", unavailable)
    editor._export_level()
    assert editor.message == "A file dialog is not available on this system."


def test_export_reports_a_write_error(tmp_path, monkeypatch):
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_save_level_path", lambda name: tmp_path / "x.json")

    def fail(_text, _path):
        raise OSError("disk full")

    monkeypatch.setattr(level_files, "write_level_text", fail)
    editor._export_level()
    assert editor.message == "Export failed: disk full"


# --------------------------------------------------------------------- import
def test_import_loads_the_file_as_a_new_unsaved_level(tmp_path, monkeypatch):
    path = _export_file(tmp_path)
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.level is None
    assert editor.name_buffer == "Shared Level"
    assert editor.obstacles == [{"center": (0.0, 0.0), "radius": 0.5}]
    assert editor.pickups[0]["kind"] == "shield"
    assert editor.holes[0]["black_center"] == (3.0, 0.0)
    assert editor.message == 'Imported "Shared Level" - press Save to keep it.'

    saved = editor._save("Shared Level")
    assert saved is not None
    assert saved.id >= 1000


def test_import_ignores_the_id_stored_in_the_file(tmp_path, monkeypatch):
    raw = {"id": 5, "name": "Old Id", "start": [0.0, 0.0],
           "target_center": [5.0, 0.0], "target_radius": 1.0}
    path = tmp_path / "old.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.name_buffer == "Old Id"
    saved = editor._save("Old Id")
    assert saved.id >= 1000


def test_import_of_a_multi_section_level_keeps_every_screen(tmp_path, monkeypatch):
    level = multi_section_level(
        id=77, name="Two Screens", ship_id="ship01",
        sections=(
            SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0), target_radius=1.0,
                        time_limit=9.0,
                        obstacles=(ObstacleSpec(center=(1.0, 1.0), radius=0.5),),
                        pickups=(PickupSpec(center=(0.0, 2.0), radius=0.4, kind="shield"),),
                        holes=(HoleSpec(black_center=(3.0, 0.0),
                                        white_center=(4.5, 0.0), radius=0.6),)),
            SectionSpec(start=(0.0, 1.0), target_center=(6.0, 1.0), target_radius=2.0,
                        time_limit=12.0,
                        obstacles=(ObstacleSpec(center=(2.0, 2.0), radius=0.4),),
                        pickups=(PickupSpec(center=(3.0, 1.0), radius=0.3, kind="life"),),
                        holes=()),
        ),
    )
    path = level_files.write_level_file(level, tmp_path / "two.json")
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.section_count == 2
    assert editor.start == (-7.0, 0.0)
    assert editor.time_limit == 9.0
    assert editor.obstacles == [{"center": (1.0, 1.0), "radius": 0.5}]
    assert editor.pickups[0]["kind"] == "shield"
    assert editor.holes[0]["white_center"] == (4.5, 0.0)
    assert editor.next_section() is True
    assert editor.start == (0.0, 1.0)
    assert editor.target == (6.0, 1.0)
    assert editor.target_radius == 2.0
    assert editor.time_limit == 12.0
    assert editor.obstacles == [{"center": (2.0, 2.0), "radius": 0.4}]
    assert editor.pickups[0]["kind"] == "life"


def test_import_cancel_leaves_the_editor_untouched(monkeypatch):
    editor = _editor_with_objects()
    before = (editor.name_buffer, list(editor.obstacles))
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: None)

    editor._import_level()

    assert (editor.name_buffer, editor.obstacles) == before
    assert editor.message == ""


def test_import_of_bad_json_reports_and_keeps_the_editor(tmp_path, monkeypatch):
    path = tmp_path / "bad.json"
    path.write_text("not json", encoding="utf-8")
    editor = _editor_with_objects()
    before = editor.name_buffer
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.name_buffer == before
    assert editor.message.startswith("Import failed:")
    assert "JSON" in editor.message


def test_import_rejection_comes_from_the_public_validator(tmp_path, monkeypatch):
    raw = {"start": [0.0, 0.0], "target_center": [5.0, 0.0], "target_radius": 99.0}
    path = tmp_path / "bad-level.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    editor = _editor_with_objects()
    before = editor.name_buffer
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.name_buffer == before
    assert editor.message.startswith("Import failed:")
    assert "target_radius" in editor.message


def test_import_reports_a_missing_file_dialog(monkeypatch):
    editor = _editor()

    def unavailable():
        raise level_files.FileDialogUnavailable("no tk")

    monkeypatch.setattr(level_files, "ask_open_level_path", unavailable)
    editor._import_level()
    assert editor.message == "A file dialog is not available on this system."


def test_import_drops_pending_modal_state(tmp_path, monkeypatch):
    path = _export_file(tmp_path)
    editor = _editor()
    editor.naming = True
    editor.save_choice = {"upload": False}
    editor.is_uploaded = True
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.naming is False
    assert editor.save_choice is None
    assert editor.is_uploaded is False


# -------------------------------------------------------------------- buttons
def test_export_and_import_buttons_trigger_their_actions(monkeypatch):
    editor = _editor()
    calls = []
    monkeypatch.setattr(editor, "_export_level", lambda: calls.append("export"))
    monkeypatch.setattr(editor, "_import_level", lambda: calls.append("import"))

    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.export_button.rect.center))
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.import_button.rect.center))

    assert calls == ["export", "import"]


def test_export_of_a_multi_section_level_imports_back(tmp_path, monkeypatch):
    editor = _editor()
    editor.add_checkpoint()
    editor.obstacles.append({"center": (1.0, 0.0), "radius": 0.5})
    editor.pickups.append({"center": (3.0, 2.0), "radius": 0.4, "kind": "life"})
    editor.time_limit = 7.5
    target = tmp_path / "multi.json"
    monkeypatch.setattr(level_files, "ask_save_level_path", lambda name: target)

    editor._export_level()
    assert target.exists()

    fresh = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: target)
    fresh._import_level()
    assert fresh.section_count == 2
    assert fresh.level is None
    assert fresh.next_section() is True
    assert fresh.time_limit == 7.5
    assert fresh.obstacles == [{"center": (1.0, 0.0), "radius": 0.5}]
    assert fresh.pickups[0]["kind"] == "life"


def test_import_while_editing_a_saved_level_creates_a_new_copy(tmp_path, monkeypatch):
    original = LevelSpec(id=91001, name="Original", start=(-7.0, 0.0),
                         target_center=(7.0, 0.0), target_radius=1.0, ship_id="ship01")
    manager = _Manager()
    manager.session.custom_levels = [original]
    manager.session.custom_level_ids = {original.id}
    editor = LevelEditorScene(manager, level=original)
    path = _export_file(tmp_path)
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.level is None
    saved = editor._save("Imported Copy")
    assert saved.id != original.id
    assert original.id in manager.session.custom_level_ids
    assert [lv.id for lv in manager.session.custom_levels] == [original.id, saved.id]


def test_import_warns_about_overlapping_objects(tmp_path, monkeypatch):
    raw = {"name": "Overlap", "start": [0.0, 0.0], "target_center": [5.0, 0.0],
           "target_radius": 1.0,
           "obstacles": [{"center": [0.0, 0.0], "radius": 0.5},
                         {"center": [0.0, 0.0], "radius": 0.5}]}
    path = tmp_path / "overlap.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.name_buffer == "Overlap"
    assert "overlapping" in editor.message


def test_import_is_refused_while_an_upload_is_in_flight(monkeypatch):
    editor = _editor()
    editor.busy = True
    asked = []
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: asked.append(1))

    editor._import_level()

    assert asked == []
    assert editor.message == "Please wait for the upload to finish."


def test_import_of_deeply_nested_json_does_not_crash(tmp_path, monkeypatch):
    path = tmp_path / "nested.json"
    path.write_text("[" * 20000 + "]" * 20000, encoding="utf-8")
    editor = _editor_with_objects()
    before = editor.name_buffer
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.name_buffer == before
    assert editor.message.startswith("Import failed:")


def test_import_of_a_non_utf8_file_reports(tmp_path, monkeypatch):
    path = tmp_path / "latin1.json"
    path.write_bytes(b'{"name": "\xff", "start": [0, 0]}')
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.message.startswith("Import failed:")


def test_import_of_a_bom_file_works(tmp_path, monkeypatch):
    path = _export_file(tmp_path)
    path.write_text(path.read_text(encoding="utf-8"), encoding="utf-8-sig")
    editor = _editor()
    monkeypatch.setattr(level_files, "ask_open_level_path", lambda: path)

    editor._import_level()

    assert editor.name_buffer == "Shared Level"
    assert editor.message == 'Imported "Shared Level" - press Save to keep it.'
