"""Both the main Enter and the numpad Enter must confirm a focused text field.

Several scenes used to check only pygame.K_RETURN when a text box had the
keyboard, so the numpad's Enter was silently swallowed.  These regressions
send a real KEYDOWN for each key through the scene's event dispatcher.
"""

import pygame
import pytest
from types import SimpleNamespace

from vector_drift import data
from vector_drift.account import local_profile_manager as lpm
from vector_drift.scenes.account import AccountScene
from vector_drift.scenes.auth import LoginScene, RegisterScene
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.level_editor import LevelEditorScene
from tests.test_level_editor import _Manager

pytestmark = pytest.mark.usefixtures("pygame_display")

ENTER_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)


def _audio():
    return SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                           start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)


def _manager(account=None):
    return SceneManager(_audio(), account_manager=account)


def _key(key):
    """An Enter KEYDOWN.  SDL reports '\\r' for both physical keys."""
    return pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="\r", scancode=0)


@pytest.mark.parametrize("key", ENTER_KEYS)
def test_account_name_saves_with_both_enter_keys(monkeypatch, key):
    mgr = _manager(SimpleNamespace(is_authenticated=lambda: True))
    scene = AccountScene(mgr)
    mgr.switch(scene)
    scene.edit_name = True
    scene.name_input.text = "Architect"
    saved = []
    monkeypatch.setattr(scene, "_save_name", lambda: saved.append(scene.name_input.text))

    scene.handle_event(_key(key))

    assert saved == ["Architect"]


@pytest.mark.parametrize("key", ENTER_KEYS)
def test_login_submits_with_both_enter_keys(monkeypatch, key):
    mgr = _manager()
    scene = LoginScene(mgr)
    mgr.switch(scene)
    submitted = []
    monkeypatch.setattr(scene, "_try_login", lambda: submitted.append(True))

    scene.handle_event(_key(key))

    assert submitted == [True]


@pytest.mark.parametrize("key", ENTER_KEYS)
def test_register_submits_with_both_enter_keys(monkeypatch, key):
    mgr = _manager()
    scene = RegisterScene(mgr)
    mgr.switch(scene)
    submitted = []
    monkeypatch.setattr(scene, "_try_register", lambda: submitted.append(True))

    scene.handle_event(_key(key))

    assert submitted == [True]


def _editor_with_level(monkeypatch, tmp_path):
    monkeypatch.setattr(data, "LEVELS", list(data.LEVELS))
    monkeypatch.setattr(data, "CUSTOM_LEVELS", dict(data.CUSTOM_LEVELS))
    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    manager = _Manager()
    level = data.LevelSpec(
        id=12345, name="Original", start=(-7.0, 0.0), target_center=(7.0, 0.0),
        target_radius=1.0, ship_id="ship01",
    )
    manager.session.custom_levels = [level]
    manager.session.custom_level_ids = {level.id}
    manager.session.next_custom_level_id = level.id + 1
    return LevelEditorScene(manager, level=level), manager


@pytest.mark.parametrize("key", ENTER_KEYS)
def test_level_name_save_as_with_both_enter_keys(monkeypatch, tmp_path, key):
    editor, manager = _editor_with_level(monkeypatch, tmp_path)
    editor.naming = True
    editor._naming_save_as = True
    editor.name_buffer = "Copy"

    editor.handle_event(_key(key))

    assert editor.naming is False
    assert [lv.name for lv in manager.session.custom_levels] == ["Original", "Copy"]


@pytest.mark.parametrize("key", ENTER_KEYS)
def test_level_name_upload_with_both_enter_keys(monkeypatch, tmp_path, key):
    editor, _manager_ = _editor_with_level(monkeypatch, tmp_path)
    editor.naming = True
    editor._naming_upload = True
    editor.name_buffer = "Remote copy"
    uploaded = []
    monkeypatch.setattr(editor, "_try_upload",
                        lambda name, save_as=False: uploaded.append(name))

    editor.handle_event(_key(key))

    assert uploaded == ["Remote copy"]
    assert editor.naming is False
