import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.levels import LevelSelectScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None, start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def test_continue_starts_the_first_uncleared_level():
    mgr = _manager()
    scene = LevelSelectScene(mgr)
    mgr.switch(scene)
    assert scene.continue_id == 1
    assert scene.continue_button.label == "Continue: level 1"
    pos = scene.continue_button.rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
    from vector_drift.scenes.game import GameScene
    assert isinstance(mgr.scene, GameScene)
    assert mgr.session.level_id == 1


def test_continue_skips_cleared_levels():
    from vector_drift import data
    first, second, third = (level.id for level in data.LEVELS[:3])
    mgr = _manager()
    mgr.session.records = {first: 12.5, second: 9.0}
    scene = LevelSelectScene(mgr)
    mgr.switch(scene)
    assert scene.continue_id == third
    assert scene.continue_button.label == "Continue: level 3"
    pos = scene.continue_button.rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
    assert mgr.session.level_id == third


def test_continue_follows_the_order_of_levels_not_the_ids(monkeypatch):
    from vector_drift import data
    by_id = {level.id: level for level in data.LEVELS}
    monkeypatch.setattr(data, "LEVELS", [by_id[1], by_id[5], by_id[2]])
    mgr = _manager()
    mgr.session.records = {1: 12.5}
    scene = LevelSelectScene(mgr)
    assert scene.continue_id == 5                         # second in the list, though id 2 is lower
    assert scene.continue_button.label == "Continue: level 2"

    mgr.session.records = {1: 12.5, 5: 3.0, 2: 4.0}       # everything cleared, nothing played
    mgr.session.level_id = None
    assert LevelSelectScene(mgr).continue_id == 2         # the last level in the list


def test_continue_after_everything_is_cleared_stays_in_the_campaign():
    from vector_drift.data import all_levels
    from vector_drift.level_presets import is_dynamic_level

    mgr = _manager()
    mgr.session.records = {lv.id: 1.0 for lv in all_levels() if not is_dynamic_level(lv.id)}
    mgr.session.level_id = 999                       # the random level was played last
    scene = LevelSelectScene(mgr)
    assert scene.continue_id is not None and scene.continue_id != 999
    assert not is_dynamic_level(scene.continue_id)


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_continue_label_is_translated(language, monkeypatch, tmp_path):
    from vector_drift import i18n
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: language)
    monkeypatch.setattr(i18n, "_preferences", prefs)
    label = "Continue: level 3"
    assert i18n.translate(label) != label


def test_levels_rebuild_all_pages():
    mgr = _manager()
    scene = LevelSelectScene(mgr)
    mgr.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for page in (0, 1, 2):
        scene.page = page
        scene._rebuild_cards()
        scene.draw(surface)
    # click a locked/coming soon card? just draw
