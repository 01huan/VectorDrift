"""One-time contextual tips: shown once, merged across saves, never a conflict."""

import json
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, tips
from vector_drift.account.integration import (
    TIPS_SEEN_KEY,
    apply_guest_profile_to_session,
    apply_profile_to_session,
    load_guest_profile_into_session,
    profiles_equal,
    reset_session_to_guest,
    save_guest_profile,
    session_to_profile,
)
from vector_drift.account.models import PlayerProfile
from vector_drift.scenes.achievement_ui import TipToast, ToastStack
from vector_drift.scenes.base import SceneManager, Session

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(session=None):
    return SimpleNamespace(session=session or Session(), toasts=ToastStack())


def _scene_manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _shown(manager):
    return [item for item, _tier, _t in manager.toasts.shown]


# --- showing once -------------------------------------------------------------------
def test_a_tip_shows_once_and_stays_seen():
    manager = _manager()
    assert tips.show(manager, tips.LIFE_LOST)
    assert tips.LIFE_LOST in manager.session.tips_seen
    assert isinstance(_shown(manager)[0], TipToast)
    assert not tips.show(manager, tips.LIFE_LOST)
    assert len(_shown(manager)) == 1


def test_a_session_without_the_field_gets_it():
    session = Session()
    del session.tips_seen                      # an old in-memory session
    assert tips.mark_seen(session, tips.SHOP)
    assert session.tips_seen == {tips.SHOP}
    assert not tips.mark_seen(session, tips.SHOP)


def test_no_session_or_no_toast_stack_means_no_tip():
    assert tips.show(SimpleNamespace(), tips.SHOP) is False
    session = Session()
    assert tips.show(SimpleNamespace(session=session), tips.SHOP) is False
    assert session.tips_seen == set()           # not marked either
    assert tips.show(_manager(), "no such tip") is False


@pytest.mark.parametrize("language", ["en", "zh-TW", "ja", "ko"])
def test_every_tip_draws_in_every_language(language, monkeypatch, tmp_path):
    from vector_drift import i18n
    from vector_drift.config import px
    from vector_drift.scenes.achievement_ui import _tip_lines

    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: language)
    monkeypatch.setattr(i18n, "_preferences", prefs)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    room = px(252)                 # the toast's text room at the default scale
    for text in tips.TEXTS.values():
        stack = ToastStack()
        stack.push_tip(text)
        stack.draw(surface)
        _size, lines = _tip_lines(i18n.translate(text), room)
        assert len(lines) <= 2
        assert not lines[-1].endswith("…")        # the shipped texts are not cut


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5])
def test_every_tip_fits_at_every_ui_scale(scale, monkeypatch, tmp_path):
    """The toast's room shrinks (in font terms) as the UI scale rounds sizes."""
    from vector_drift import i18n, ui_fonts
    from vector_drift.config import px
    from vector_drift.scenes.achievement_ui import _tip_lines

    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: "ja")
    prefs.set_language("ja")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    monkeypatch.setattr(config, "UI_SCALE", scale)
    saved_fonts = dict(ui_fonts._font_cache)
    ui_fonts._font_cache.clear()
    try:
        room = px(252)
        for text in tips.TEXTS.values():
            _size, lines = _tip_lines(i18n.translate(text), room)
            assert len(lines) <= 2
            assert not lines[-1].endswith("…")
    finally:
        ui_fonts._font_cache.clear()
        ui_fonts._font_cache.update(saved_fonts)


def test_a_very_long_tip_is_cut_with_an_ellipsis():
    from vector_drift.scenes.achievement_ui import _tip_lines

    _size, lines = _tip_lines("word " * 200, 252)
    assert len(lines) == 2 and lines[-1].endswith("…")


# --- triggers -----------------------------------------------------------------------
def test_a_missed_launch_pushes_the_life_tip_once():
    from vector_drift.scenes.game import GameScene

    manager = _scene_manager()
    manager.session.level_id = 1
    scene = GameScene(manager)
    manager.switch(scene)
    lives = scene.lives
    scene._spend_life()
    assert scene.lives == lives - 1
    assert tips.LIFE_LOST in manager.session.tips_seen
    assert sum(isinstance(item, TipToast) for item in _shown(manager)) == 1
    scene._spend_life()
    assert sum(isinstance(item, TipToast) for item in _shown(manager)) == 1


def test_clicking_an_ability_slot_shows_the_use_tip():
    from vector_drift.scenes.game import GameScene

    manager = _scene_manager()
    manager.session.level_id = 1
    manager.session.ability_charges = {"ability_magnet": 1}
    scene = GameScene(manager)
    manager.switch(scene)
    _ability, rect = scene._ability_slots()[2]
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    assert tips.ABILITY_USE in manager.session.tips_seen
    assert any(isinstance(item, TipToast) for item in _shown(manager))


def test_clicking_a_slot_without_charges_shows_nothing():
    from vector_drift.scenes.game import GameScene

    manager = _scene_manager()
    manager.session.level_id = 1
    scene = GameScene(manager)
    manager.switch(scene)
    _ability, rect = scene._ability_slots()[2]
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))
    assert manager.session.tips_seen == set()


def test_the_first_trajectory_preview_shows_its_tip():
    from vector_drift.scenes.game import GameScene

    manager = _scene_manager()
    manager.session.level_id = 1
    manager.session.fx_text, manager.session.fy_text = "1", "0"
    scene = GameScene(manager)
    manager.switch(scene)
    scene._update_preview()
    assert scene.preview is not None
    assert tips.PREVIEW in manager.session.tips_seen
    assert any(isinstance(item, TipToast) for item in _shown(manager))


def test_the_tutorial_shows_no_tips():
    from vector_drift.scenes.tutorial_basics import BasicsScene

    manager = _scene_manager()
    scene = BasicsScene(manager, 0)
    manager.switch(scene)
    scene._spend_life()
    scene._update_preview()
    assert manager.session.tips_seen == set()


def _import_scene(module, name):
    import importlib
    return getattr(importlib.import_module(f"vector_drift.scenes.{module}"), name)


@pytest.mark.parametrize("open_scene, tip_id", [
    (lambda m: _import_scene("shop", "ShopScene")(m), tips.SHOP),
    (lambda m: _import_scene("function_lab", "FunctionLabScene")(m), tips.LAB),
    (lambda m: _import_scene("daily_page", "DailyScene")(m), tips.DAILY),
    (lambda m: _import_scene("replay", "ReplayScene")(m), tips.REPLAYS),
    (lambda m: _import_scene("level_editor", "LevelEditorScene")(m), tips.EDITOR),
    (lambda m: _import_scene("versus_lobby", "VersusLobbyScene")(m), tips.VERSUS),
], ids=["shop", "lab", "daily", "replays", "editor", "versus"])
def test_entering_a_screen_shows_its_tip_once(open_scene, tip_id):
    manager = _scene_manager()
    open_scene(manager)
    assert tip_id in manager.session.tips_seen
    count = len(manager.toasts.shown)
    open_scene(manager)
    assert len(manager.toasts.shown) == count          # only once


# --- saved with the profile ---------------------------------------------------------
def _session(seen=()):
    session = Session()
    session.tips_seen = set(seen)
    return session


def test_tips_ride_in_the_profile_stats():
    profile = session_to_profile(_session([tips.SHOP]), "u1")
    assert profile.stats[TIPS_SEEN_KEY] == [tips.SHOP]


def test_tips_survive_a_guest_save_and_load():
    save_guest_profile(_session([tips.SHOP]))
    loaded = _session()
    assert load_guest_profile_into_session(loaded) is True
    assert loaded.tips_seen == {tips.SHOP}
    assert TIPS_SEEN_KEY not in loaded.stats          # kept apart from win/fail stats


def test_tips_survive_a_cloud_round_trip():
    # Through JSON, the way the cloud row is stored and read back.
    row = json.loads(json.dumps(session_to_profile(_session([tips.PREVIEW]), "u1").to_row()))
    loaded = _session()
    apply_profile_to_session(loaded, PlayerProfile.from_row(row, "u1"), "u1")
    assert loaded.tips_seen == {tips.PREVIEW}


def test_a_tip_still_shows_once_after_a_save_and_load():
    save_guest_profile(_session([tips.SHOP]))
    loaded = _session()
    load_guest_profile_into_session(loaded)
    manager = _manager(loaded)
    assert not tips.show(manager, tips.SHOP)
    assert tips.show(manager, tips.DAILY)


def test_an_old_save_without_tips_reads_as_none():
    session = _session()
    apply_guest_profile_to_session(session, PlayerProfile(user_id="guest", stats={}))
    assert session.tips_seen == set()


@pytest.mark.parametrize("saved, expected", [
    ("shop", set()),                                  # not a list
    ({"shop": True}, set()),                           # not a list
    ([1, None, "shop"], {"shop"}),                     # broken entries dropped
    (["shop", "daily"], {"shop", "daily"}),
])
def test_saved_tips_are_read_defensively(saved, expected):
    session = _session()
    apply_profile_to_session(session, PlayerProfile(user_id="u1",
                                                    stats={TIPS_SEEN_KEY: saved}), "u1")
    assert session.tips_seen == expected


def test_applying_an_old_profile_keeps_the_session_tips():
    session = _session([tips.SHOP])
    apply_profile_to_session(session, PlayerProfile(user_id="u1", stats={}), "u1")
    assert session.tips_seen == {tips.SHOP}


def test_applying_a_save_merges_the_tips():
    profile = PlayerProfile(user_id="u1", stats={TIPS_SEEN_KEY: [tips.SHOP]})
    session = _session([tips.PREVIEW])
    apply_profile_to_session(session, profile, "u1")
    assert session.tips_seen == {tips.PREVIEW, tips.SHOP}


def test_switching_accounts_does_not_carry_tips_over():
    session = _session([tips.SHOP])
    session.user_id = "a"
    apply_profile_to_session(session, PlayerProfile(user_id="b", stats={}), "b")
    assert session.tips_seen == set()


def test_tips_alone_never_make_local_and_cloud_data_differ():
    local = session_to_profile(_session([tips.SHOP]), "guest")
    cloud = PlayerProfile(user_id="u1", stats={k: v for k, v in local.stats.items()
                                               if k != TIPS_SEEN_KEY})
    assert profiles_equal(local, cloud)
    cloud.stats[TIPS_SEEN_KEY] = []                    # merged: still no conflict
    assert profiles_equal(local, cloud)


def test_deleting_local_data_forgets_the_tips():
    session = _session([tips.SHOP])
    reset_session_to_guest(session)
    assert session.tips_seen == set()
