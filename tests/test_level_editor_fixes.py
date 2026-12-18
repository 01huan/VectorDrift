"""Regressions for the level-editor fixes: clear zones, drag-to-trash,
Save / Save As on existing levels, and non-overlapping UI text."""
import pygame
import pytest

from vector_drift import config, data
from vector_drift.account import local_profile_manager as lpm
from vector_drift.scenes.base import Session
from vector_drift.scenes.level_editor import LevelEditorScene
from vector_drift.scenes.level_editor_menu import LevelEditorMenuScene
from tests.test_level_editor import _Manager, _event

pytestmark = pytest.mark.usefixtures("pygame_display")


class _User:
    id = "user-1"
    email = "user@example.com"


class _Account:
    def __init__(self):
        self.current_user = _User()
        self.is_busy = False

    def is_configured(self):
        return True

    def is_authenticated(self):
        return True


def _level(level_id=12345, name="Original"):
    return data.LevelSpec(
        id=level_id, name=name, start=(-7.0, 0.0), target_center=(7.0, 0.0),
        target_radius=1.0, ship_id="ship01",
    )


def _editor_with_saved_level(monkeypatch, tmp_path, name="Original"):
    monkeypatch.setattr(data, "LEVELS", list(data.LEVELS))
    monkeypatch.setattr(data, "CUSTOM_LEVELS", dict(data.CUSTOM_LEVELS))
    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    manager = _Manager()
    level = _level(name=name)
    manager.session.custom_levels = [level]
    manager.session.custom_level_ids = {level.id}
    manager.session.next_custom_level_id = level.id + 1
    return LevelEditorScene(manager, level=level), manager, level


def test_palette_and_playfield_have_a_visible_divider(monkeypatch):
    editor = LevelEditorScene(_Manager())
    lines = []
    real_line = pygame.draw.line

    def spy(surface, color, start, end, width=1):
        lines.append((color, tuple(start), tuple(end), width))
        return real_line(surface, color, start, end, width)

    monkeypatch.setattr(pygame.draw, "line", spy)
    editor.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    dividers = [line for line in lines
                if line[1][0] == line[2][0] == config.PANEL_W
                and line[1][1] == 0 and line[2][1] == config.WINDOW_H]
    assert dividers, "the palette / playfield boundary must be drawn"
    assert all(line[0] in (config.ACCENT, config.PANEL_EDGE) for line in dividers)


def test_palette_tiles_fit_the_panel_and_select_their_kind():
    editor = LevelEditorScene(_Manager())
    panel = pygame.Rect(0, 0, config.PANEL_W, config.WINDOW_H)
    rects = [editor._palette_rect(i) for i in range(len(editor.palette))]
    assert all(panel.contains(r) for r in rects)
    assert len({tuple(r) for r in rects}) == len(rects)   # no two tiles share a cell
    for i, kind in enumerate(editor.palette):
        editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                                   pos=editor._palette_rect(i).center))
        assert editor.dragging == kind


def test_section_indicator_fits_between_prev_and_next():
    from vector_drift.ui import get_font

    editor = LevelEditorScene(_Manager())
    gap = editor.next_section_button.rect.left - editor.prev_section_button.rect.right
    for label in ("Section 1 / 3", "Section 10 / 10"):
        assert get_font(15, "bold").size(label)[0] <= gap


def test_editor_buttons_stay_inside_the_window_and_clear_of_each_other():
    editor = LevelEditorScene(_Manager())
    screen = pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H)
    buttons = [editor.back_button, editor.save_button, editor.upload_button,
               editor.add_checkpoint_button, editor.delete_checkpoint_button,
               editor.prev_section_button, editor.next_section_button,
               editor.export_button, editor.import_button]
    for button in buttons:
        assert screen.contains(button.rect), button.label
    for i, first in enumerate(buttons):
        for second in buttons[i + 1:]:
            assert not first.rect.colliderect(second.rect), (first.label, second.label)


def test_dropping_a_moved_object_in_the_palette_deletes_it():
    editor = LevelEditorScene(_Manager())
    editor.obstacles.append({"center": (0.0, 0.0), "radius": 0.5})
    editor.selected = ("obstacle", 0)
    editor.moving = ("obstacle", 0)
    editor.move_offset = (0.0, 0.0)
    inside = editor.viewport.to_screen(1.0, 1.0)
    editor.handle_event(_event(pygame.MOUSEMOTION, pos=inside, rel=(0, 0), buttons=(1, 0, 0)))
    assert editor.obstacles[0]["center"] == (1.0, 1.0)

    editor.handle_event(_event(pygame.MOUSEBUTTONUP, button=1,
                               pos=(config.px(10), config.px(120))))
    assert editor.obstacles == []
    assert editor.moving is None
    assert editor.selected is None
    assert editor.message == "Deleted."


def test_dropping_a_new_object_in_the_palette_places_nothing():
    editor = LevelEditorScene(_Manager())
    editor.dragging = "obstacle"
    editor.handle_event(_event(pygame.MOUSEBUTTONUP, button=1,
                               pos=(config.px(10), config.px(120))))
    assert editor.obstacles == []
    assert editor.dragging is None


def test_existing_level_save_offers_choice_and_direct_save_keeps_identity(monkeypatch, tmp_path):
    editor, manager, level = _editor_with_saved_level(monkeypatch, tmp_path)

    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_button.rect.center))
    assert editor.save_choice == {"upload": False}
    assert editor.naming is False

    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_direct_button.rect.center))
    assert editor.save_choice is None
    assert len(manager.session.custom_levels) == 1
    assert manager.session.custom_levels[0].id == level.id
    assert manager.session.custom_levels[0].name == "Original"
    assert isinstance(manager.scene, LevelEditorMenuScene)


def test_save_as_needs_a_unique_new_name_and_creates_a_copy(monkeypatch, tmp_path):
    editor, manager, level = _editor_with_saved_level(monkeypatch, tmp_path)
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_button.rect.center))
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_as_button.rect.center))
    assert editor.naming is True
    assert editor._naming_save_as is True
    assert editor.name_buffer == ""

    editor.handle_event(_event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode=""))
    assert editor.naming is True
    assert editor.message == "Enter a new name for the copy."

    editor.name_buffer = "Original"
    editor.handle_event(_event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode=""))
    assert editor.naming is True
    assert "already exists" in editor.message

    editor.name_buffer = "Copy"
    editor.handle_event(_event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode=""))
    assert editor.naming is False
    assert [lv.name for lv in manager.session.custom_levels] == ["Original", "Copy"]
    assert manager.session.custom_levels[1].id != level.id
    assert manager.session.custom_levels[0].id == level.id


def test_existing_level_upload_choice_uploads_the_original(monkeypatch, tmp_path):
    editor, manager, level = _editor_with_saved_level(monkeypatch, tmp_path)
    manager.account = _Account()
    calls = []

    def fake_upload(account, name, payload, on_success=None, on_error=None):
        calls.append(name)
        if on_success:
            on_success({})

    monkeypatch.setattr("vector_drift.account.community.upload_community_level", fake_upload)

    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.upload_button.rect.center))
    assert editor.save_choice == {"upload": True}
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_direct_button.rect.center))
    assert calls == ["Original"]
    assert manager.session.custom_levels[0].id == level.id


def test_upload_save_as_uploads_a_new_copy(monkeypatch, tmp_path):
    editor, manager, level = _editor_with_saved_level(monkeypatch, tmp_path)
    manager.account = _Account()
    calls = []

    def fake_upload(account, name, payload, on_success=None, on_error=None):
        calls.append(name)
        if on_success:
            on_success({})

    monkeypatch.setattr("vector_drift.account.community.upload_community_level", fake_upload)

    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.upload_button.rect.center))
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_as_button.rect.center))
    editor.name_buffer = "Remote copy"
    editor.handle_event(_event(pygame.KEYDOWN, key=pygame.K_RETURN, unicode=""))

    assert calls == ["Remote copy"]
    assert [lv.name for lv in manager.session.custom_levels] == ["Original", "Remote copy"]
    assert manager.session.custom_levels[0].id == level.id


def test_status_message_is_not_drawn_over_the_bottom_buttons(monkeypatch):
    import vector_drift.scenes.level_editor as module

    editor = LevelEditorScene(_Manager())
    editor.message = 'A level named "VeryLongName" already exists in your library.'
    positions = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        positions.append((str(text), pos))
        return real(surface, text, pos, *args, **kwargs)

    monkeypatch.setattr(module, "draw_text", spy)
    editor.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    message_positions = [pos for text, pos in positions if "already exists" in text]
    assert message_positions
    assert all(y < config.WINDOW_H - config.px(70) for _x, y in message_positions)


def test_menu_message_and_page_label_are_separate(monkeypatch):
    import vector_drift.scenes.level_editor_menu as module

    manager = _Manager()
    manager.session.custom_levels = [_level(i) for i in range(1000, 1013)]
    scene = LevelEditorMenuScene(manager)
    scene.message = "Deleted."
    positions = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        positions.append((str(text), pos))
        return real(surface, text, pos, *args, **kwargs)

    monkeypatch.setattr(module, "draw_text", spy)
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    messages = [pos for text, pos in positions if "Deleted" in text]
    pages = [pos for text, pos in positions if "Page" in text]
    assert messages and pages
    assert messages[0] != pages[0]


def test_uploaded_level_shows_cancel_upload_and_removes_the_upload(monkeypatch, tmp_path):
    from vector_drift.account import community

    editor, manager, level = _editor_with_saved_level(monkeypatch, tmp_path)
    manager.account = _Account()
    monkeypatch.setattr(
        community, "is_own_level_uploaded",
        lambda account, level_id, on_success=None, on_error=None: on_success(True),
    )
    editor.update(0.1)
    assert editor.upload_button.label == "Cancel Upload"

    deleted = []

    def fake_delete(account, local_id, on_success=None, on_error=None):
        deleted.append(local_id)
        if on_success:
            on_success({})

    monkeypatch.setattr(community, "delete_community_level_by_local_id", fake_delete)
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.upload_button.rect.center))
    assert deleted == [level.id]
    assert editor.is_uploaded is False
    assert editor.message == "Removed from the community."
    editor.update(0.1)
    assert editor.upload_button.label == "Upload"


def test_successful_upload_turns_the_button_into_cancel_upload(monkeypatch, tmp_path):
    editor, manager, _level_obj = _editor_with_saved_level(monkeypatch, tmp_path)
    manager.account = _Account()

    def fake_upload(account, name, payload, on_success=None, on_error=None):
        if on_success:
            on_success({})

    monkeypatch.setattr("vector_drift.account.community.upload_community_level", fake_upload)
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.upload_button.rect.center))
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.save_direct_button.rect.center))
    assert editor.is_uploaded is True
    editor.update(0.1)
    assert editor.upload_button.label == "Cancel Upload"


def test_context_menu_stays_above_the_button_row():
    editor = LevelEditorScene(_Manager())
    editor._open_context_menu((config.WINDOW_W, config.WINDOW_H), ("start", None))
    _ref, rect = editor.context_menu
    assert rect.right <= config.WINDOW_W - config.px(10)
    assert rect.bottom <= config.WINDOW_H - config.px(60)


def test_name_field_is_translated(tmp_path, monkeypatch):
    from vector_drift import i18n
    import vector_drift.scenes.level_editor as module

    monkeypatch.setattr(
        i18n, "_preferences",
        i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: "zh-TW"),
    )
    editor = LevelEditorScene(_Manager())
    editor.naming = True
    editor.name_buffer = "MyLevel"
    texts = []
    real = module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        texts.append(str(text))
        return real(surface, text, pos, *args, **kwargs)

    monkeypatch.setattr(module, "draw_text", spy)
    editor.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert any("名稱：" in text for text in texts)


def test_full_page_keeps_the_new_card_on_screen():
    manager = _Manager()
    manager.session.custom_levels = [_level(i) for i in range(1000, 1011)]
    scene = LevelEditorMenuScene(manager)
    new_rect = scene.cards[-1][1]
    assert scene.page_count == 1
    assert new_rect.bottom <= config.WINDOW_H


@pytest.mark.parametrize("delete_from_last", [False, True])
def test_deleting_a_checkpoint_keeps_the_goal_and_the_objects(delete_from_last):
    editor = LevelEditorScene(_Manager())
    editor.start, editor.target, editor.time_limit = (-7.0, 0.0), (7.0, 0.0), 10.0
    editor.add_checkpoint()
    editor.start, editor.target = (0.0, 1.0), (6.0, 1.0)
    editor.target_radius = 2.0
    editor.time_limit = 25.0
    editor.obstacles.append({"center": (2.0, 2.0), "radius": 0.4})
    editor.pickups.append({"center": (3.0, 1.0), "radius": 0.3, "kind": "life"})
    editor.holes.append({"black_center": (1.0, 1.0), "white_center": (2.5, 1.0), "radius": 0.5})
    if not delete_from_last:
        editor.prev_section()

    assert editor.delete_checkpoint() is True

    assert editor.section_count == 1
    assert editor.start == (-7.0, 0.0)
    # Section 2's goal and objects stay where they were on its own screen.
    assert editor.target == (6.0, 1.0)
    assert editor.target_radius == 2.0
    assert editor.time_limit == 35.0
    assert editor.obstacles == [{"center": (2.0, 2.0), "radius": 0.4}]
    assert editor.pickups == [{"center": (3.0, 1.0), "radius": 0.3, "kind": "life"}]
    assert editor.holes == [{"black_center": (1.0, 1.0), "white_center": (2.5, 1.0), "radius": 0.5}]


@pytest.mark.parametrize("ref", [("start", None), ("target", None)])
def test_deleted_start_or_target_stays_deleted_after_a_section_round_trip(ref):
    editor = LevelEditorScene(_Manager())
    editor.add_checkpoint()
    editor.prev_section()
    editor._delete_object(ref)
    placed = "_placed_start" if ref[0] == "start" else "_placed_target"
    assert getattr(editor, placed) is False

    editor.next_section()
    editor.prev_section()

    assert getattr(editor, placed) is False


def test_add_checkpoint_stops_at_three_sections():
    editor = LevelEditorScene(_Manager())
    assert editor.add_checkpoint() is True
    assert editor.add_checkpoint() is True
    assert editor.section_count == 3

    editor.update(0.1)
    assert editor.add_checkpoint_button.enabled is False
    editor.handle_event(_event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=editor.add_checkpoint_button.rect.center))
    assert editor.section_count == 3

    assert editor.add_checkpoint() is False
    assert editor.section_count == 3
    assert editor.message == "A level can have at most 3 sections."


def test_imported_level_with_more_than_three_sections_stays_editable():
    editor = LevelEditorScene(_Manager())
    editor.sections = [editor._current_state() for _ in range(4)]
    editor.section_index = 0
    editor._apply_section(0)

    editor.update(0.1)
    assert editor.add_checkpoint_button.enabled is False
    assert editor.next_section() is True
    assert editor.prev_section() is True
    assert editor.add_checkpoint() is False
    assert editor.delete_checkpoint() is True
    assert editor.section_count == 3


def test_save_and_export_refuse_an_overlap_in_another_section(monkeypatch):
    from vector_drift import level_files

    editor = LevelEditorScene(_Manager())
    editor.add_checkpoint()
    editor.obstacles.append({"center": (1.0, 1.0), "radius": 0.5})
    editor.obstacles.append({"center": (1.0, 1.0), "radius": 0.5})
    editor.prev_section()
    shown = (editor.section_index, editor.start, editor.target,
             list(editor.obstacles), editor.time_limit)
    asked = []
    monkeypatch.setattr(level_files, "ask_save_level_path", lambda name: asked.append(name))

    assert editor._build_spec("Overlap") is None
    assert editor.message == "Objects cannot overlap"

    editor._export_level()
    assert asked == []
    assert editor.message == "Objects cannot overlap"
    assert (editor.section_index, editor.start, editor.target,
            editor.obstacles, editor.time_limit) == shown


def test_deleting_a_checkpoint_keeps_the_goal_and_the_objects_on_the_map():
    # Two ordinary screens (start x = -7, goal x = 7): shifting the second one
    # by section 1's goal minus its start put the goal at x = 21, off the
    # 20 m map, where the ship can never reach it and the editor cannot show it.
    editor = LevelEditorScene(_Manager())
    editor.add_checkpoint()
    editor.obstacles.append({"center": (0.0, -2.0), "radius": 0.5})
    assert editor.delete_checkpoint() is True
    half_w, half_h = config.WORLD_HALF_W, config.WORLD_HALF_H
    for x, y in [editor.target] + [o["center"] for o in editor.obstacles]:
        assert abs(x) <= half_w and abs(y) <= half_h
    assert editor.obstacles == [{"center": (0.0, -2.0), "radius": 0.5}]
