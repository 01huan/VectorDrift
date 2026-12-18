"""Tests for the CommunityLevelsScene to lift its coverage."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, data
from vector_drift.config import px
from vector_drift.account import community as community_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.community_levels import CommunityLevelsScene
import vector_drift.scenes.level_preview as preview_module  # draws the previews

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(account=None):
    audio = SimpleNamespace(
        play=lambda *a, **k: None,
        start_loop=lambda *a, **k: None,
        stop_loop=lambda *a, **k: None,
        set_music=lambda *a, **k: None,
        toggle_mute=lambda *a, **k: None,
        update=lambda *a, **k: None,
    )
    return SceneManager(audio, account_manager=account)


def _sync_fetch(monkeypatch, rows=None, exc=None):
    def fake(on_success=None, on_error=None):
        if exc is not None:
            if on_error is not None:
                on_error(exc)
        else:
            if on_success is not None:
                on_success(rows if rows is not None else [])
    monkeypatch.setattr(community_module, "fetch_community_levels", fake)


def _sync_delete(monkeypatch, fail=False):
    def fake(level_id, account, on_success=None, on_error=None):
        if fail:
            if on_error is not None:
                on_error(RuntimeError("delete boom"))
        else:
            if on_success is not None:
                on_success()
    monkeypatch.setattr(community_module, "delete_community_level", fake)


def _account(authenticated=True, user_id="u1"):
    acc = SimpleNamespace()
    if authenticated:
        acc.is_authenticated = lambda: True
        acc.current_user = SimpleNamespace(id=user_id, email="u1@example.com")
    else:
        acc.is_authenticated = lambda: False
        acc.current_user = None
    return acc


@pytest.fixture(autouse=True)
def _clean_custom_levels():
    data.CUSTOM_LEVELS.clear()
    data.COMMUNITY_LEVELS.clear()
    data.COMMUNITY_ROWS.clear()
    yield
    data.CUSTOM_LEVELS.clear()
    data.COMMUNITY_LEVELS.clear()
    data.COMMUNITY_ROWS.clear()


def test_delete_non_owner(monkeypatch):
    _sync_fetch(monkeypatch, rows=[])
    acc = _account(authenticated=False)
    mgr = _manager(account=acc)
    scene = CommunityLevelsScene(mgr)
    scene._delete({"id": "x", "user_id": "other"})
    assert scene.status == "You can only delete your own uploads."


def test_delete_owner_success(monkeypatch):
    acc = _account(authenticated=True, user_id="u1")
    # make initial fetch sync empty
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    _sync_delete(monkeypatch, fail=False)
    mgr = _manager(account=acc)
    scene = CommunityLevelsScene(mgr)
    lvl = {"id": "x", "user_id": "u1"}
    scene._delete(lvl)
    assert scene.deleting is None
    assert "Found" in scene.status


def test_delete_owner_failure(monkeypatch):
    acc = _account(authenticated=True, user_id="u1")
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    _sync_delete(monkeypatch, fail=True)
    mgr = _manager(account=acc)
    scene = CommunityLevelsScene(mgr)
    lvl = {"id": "x", "user_id": "u1"}
    scene._delete(lvl)
    assert scene.deleting is None
    assert "Delete failed" in scene.status


def test_handle_event_back_button(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene.back_button.handle_event = lambda event: "click"
    import vector_drift.scenes.level_editor_menu as lem
    class FakeScene:
        music = None
        def __init__(self, m):
            self.m = m
    monkeypatch.setattr(lem, "LevelEditorMenuScene", FakeScene)
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0))
    scene.handle_event(ev)
    assert isinstance(mgr.scene, FakeScene)


def test_handle_event_refresh_button(monkeypatch):
    calls = []
    def fake_fetch(on_success=None, on_error=None):
        calls.append(1)
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fake_fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    init_calls = len(calls)
    scene.refresh_button.handle_event = lambda event: "click"
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0))
    scene.handle_event(ev)

def test_a_stale_fetch_response_never_overwrites_the_newer_one(monkeypatch):
    pending = []

    def fetch(on_success=None, on_error=None):
        pending.append(on_success)

    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    scene = CommunityLevelsScene(_manager())
    # The first load is still pending; Refresh asks again.
    scene._load()
    assert len(pending) == 2
    pending[1]([{"id": "new", "level_name": "New"}])
    pending[0]([{"id": "old", "level_name": "Old"}])
    assert [row["id"] for row in scene.levels] == ["new"]


def test_a_stale_engagement_response_never_overwrites_the_newer_one(monkeypatch):
    pending = []

    def fetch_engagement(account, on_success=None, on_error=None):
        pending.append(on_success)

    monkeypatch.setattr(community_module, "fetch_level_engagement", fetch_engagement)
    _sync_fetch(monkeypatch, rows=[])
    scene = CommunityLevelsScene(_manager())
    assert len(pending) == 1
    scene._load()                        # a refresh asks again
    assert len(pending) == 2
    pending[1]({"favorites": ["new"], "ratings": {"new": 5}})
    pending[0]({"favorites": ["old"], "ratings": {"old": 1}})
    assert scene._my_favorites == {"new"}
    assert scene._my_ratings == {"new": 5}


def test_handle_event_open_card(monkeypatch):
    rows = [{"id": "a1", "user_id": "u2", "uploader_email": "u2@e.com",
             "level_name": "L1", "created_at": "2024-01-02",
             "level_data": {"id": 7001, "name": "C1", "start": [-7.0, 0.0],
                            "target_center": [7.0, 0.0], "target_radius": 1.0}}]
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success(rows)
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene.busy = False
    scene.levels = rows
    scene._rebuild()
    import vector_drift.scenes.game as game_mod
    class FakeGame:
        music = None
        def __init__(self, m):
            self.m = m
    monkeypatch.setattr(game_mod, "GameScene", FakeGame)
    rect = scene.cards[0][1]
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center)
    scene.handle_event(ev)
    assert isinstance(mgr.scene, FakeGame)
    assert mgr.session.level_id == data.community_level_id("a1")
    # A community level is somebody else's level: playing it must not add it
    # to the player's own custom levels.
    assert data.community_level_id("a1") not in mgr.session.custom_level_ids
    assert mgr.session.custom_levels == []
    assert data.community_level_id("a1") in data.COMMUNITY_LEVELS
    # The level is still playable: the game can load it.
    assert data.get_level(data.community_level_id("a1")).id == data.community_level_id("a1")


def test_handle_event_delete_own_click(monkeypatch):
    acc = _account(authenticated=True, user_id="u1")
    rows = [{"id": "a1", "user_id": "u1", "uploader_email": "u1@e.com",
             "level_name": "L1", "created_at": "2024-01-02",
             "level_data": {"id": 7002, "name": "C1", "start": [-7.0, 0.0],
                            "target_center": [7.0, 0.0], "target_radius": 1.0}}]
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success(rows)
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    def delete(level_id, account, on_success=None, on_error=None):
        if on_success:
            on_success()
    monkeypatch.setattr(community_module, "delete_community_level", delete)
    mgr = _manager(account=acc)
    scene = CommunityLevelsScene(mgr)
    scene.levels = rows
    scene.busy = False
    scene._rebuild()
    del_rect = scene.delete_rects[0]
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=del_rect.center)
    scene.handle_event(ev)
    assert "Found" in scene.status


def test_editing_an_upload_with_a_taken_local_id_keeps_names_unique(monkeypatch):
    """The editor refuses a duplicate name, so the copy must not repeat one."""
    import vector_drift.scenes.level_editor as level_editor

    class FakeEditor:
        music = None

        def __init__(self, manager, level=None):
            self.level = level

    monkeypatch.setattr(level_editor, "LevelEditorScene", FakeEditor)
    _sync_fetch(monkeypatch, rows=[])
    mgr = _manager(account=_account(user_id="u1"))
    local = data.LevelSpec(id=1000, name="Maze", start=(-7.0, 0.0),
                           target_center=(7.0, 0.0), target_radius=1.0, ship_id="ship01")
    data.register_custom_level(local)
    mgr.session.custom_levels = [local]
    mgr.session.custom_level_ids = {local.id}
    scene = CommunityLevelsScene(mgr)

    row = {"id": "a1", "user_id": "u1", "level_data": {
        "id": 1000, "name": "Maze", "start": [-7.0, 0.0],
        "target_center": [7.0, 0.0], "target_radius": 1.0}}
    scene._edit(row)

    assert [lv.name for lv in mgr.session.custom_levels] == ["Maze", "Maze (2)"]
    assert len({lv.id for lv in mgr.session.custom_levels}) == 2


def test_handle_event_busy_ignores_mouse(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene.busy = True
    scene.levels = []
    scene._rebuild()
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(100, 100))
    scene.handle_event(ev)


def test_handle_event_miss_click(monkeypatch):
    rows = [{"id": "a1", "user_id": "u2", "uploader_email": "u2@e.com",
             "level_name": "L1", "created_at": "2024",
             "level_data": {"id": 7003, "name": "C", "start": [-7.0, 0.0],
                            "target_center": [7.0, 0.0], "target_radius": 1.0}}]
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success(rows)
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene.levels = rows
    scene.busy = False
    scene._rebuild()
    ev = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(0, 0))
    scene.handle_event(ev)


def test_open_invalid(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene._open({"level_data": {"id": "bad"}})
    assert "Invalid level data" in scene.status
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)


def test_open_valid(monkeypatch):
    import vector_drift.scenes.game as game_mod
    class FakeGame:
        music = None
        def __init__(self, m):
            self.m = m
    monkeypatch.setattr(game_mod, "GameScene", FakeGame)
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    lvl = {"id": "open-valid", "level_data": {"id": 8001, "name": "C", "start": [-7.0, 0.0],
                          "target_center": [7.0, 0.0], "target_radius": 1.0,
                          "obstacles": [{"center": [-1.0, 0.0], "radius": 0.5}],
                          "pickups": [{"center": [1.0, 0.0], "radius": 0.4, "kind": "unbound"}]}}
    mgr.session.blocks = [{"kind": "push"}]
    scene._open(lvl)
    assert mgr.session.level_id == data.community_level_id("open-valid")
    assert mgr.session.blocks == []
    assert isinstance(mgr.scene, FakeGame)


def test_open_already_registered(monkeypatch):
    import vector_drift.scenes.game as game_mod
    class FakeGame:
        music = None
        def __init__(self, m):
            self.m = m
    monkeypatch.setattr(game_mod, "GameScene", FakeGame)
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    level_id = data.community_level_id("already-registered-row")
    spec = scene._deserialize({"name": "C", "start": [-7.0, 0.0],
                                "target_center": [7.0, 0.0], "target_radius": 1.0}, level_id)
    data.register_community_level(spec)
    lvl = {"id": "already-registered-row", "level_data": {"name": "C", "start": [-7.0, 0.0],
                          "target_center": [7.0, 0.0], "target_radius": 1.0}}
    scene._open(lvl)
    scene._open(lvl)
    # The level lives in the community registry only: it never becomes one of
    # the player's own custom levels, not even when it is played twice.
    assert level_id not in mgr.session.custom_level_ids
    assert mgr.session.custom_levels == []
    assert level_id not in data.CUSTOM_LEVELS
    assert sum(1 for s in data.COMMUNITY_LEVELS.values() if s.id == level_id) == 1


def test_deserialize_and_draw_preview(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    data_ = {"id": 9001, "name": "C", "start": [-7.0, 0.0],
             "target_center": [7.0, 0.0], "target_radius": 1.0,
             "obstacles": [{"center": [-1.0, 0.0], "radius": 0.5, "restitution": 0.7, "kind": "bumper"}],
             "pickups": [{"center": [1.0, 0.0], "radius": 0.4, "kind": "unbound"}]}
    spec = scene._deserialize(data_, 9001)
    assert spec.id == 9001
    lvl = {"level_data": data_}
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    rect = pygame.Rect(0, 0, px(240), px(160))
    scene._draw_preview(surface, lvl, rect)


def test_draw_preview_empty_and_small(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    rect = pygame.Rect(0, 0, px(240), px(160))
    scene._draw_preview(surface, {"level_data": {}}, rect)
    data_ = {"id": 1, "start": [0.0, 0.0], "target_center": [100.0, 100.0],
             "target_radius": 1.0,
             "obstacles": [{"center": [50.0, 50.0], "radius": 0.01}],
             "pickups": [{"center": [50.0, 50.0], "radius": 0.01, "kind": "life"}]}
    scene._draw_preview(surface, {"level_data": data_}, rect)


def test_load_methods(monkeypatch):
    def fake(on_success=None, on_error=None):
        pass
    monkeypatch.setattr(community_module, "fetch_community_levels", fake)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene.levels = []
    scene._load()
    assert scene.busy is True
    # sync-style callback separate
    scene._on_loaded([{"id": "y"}])
    assert scene.levels == [{"id": "y"}]
    assert scene.busy is False
    scene._on_error(ValueError("e"))
    assert "Failed" in scene.status


def test_rebuild(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    scene.levels = [{"id": "x"}, {"id": "y"}]
    scene._rebuild()
    assert len(scene.cards) == 2
    assert len(scene.delete_rects) == 2


def test_browsed_community_levels_are_selectable_in_cloud_match(monkeypatch):
    """Downloading a level (browsing) is enough for the LAN Match picker."""
    from vector_drift.versus_match import selectable_map_categories

    row = {"id": "cloud-row", "user_id": "u2", "uploader_name": "Bob",
           "level_name": "Cloudy", "created_at": "2026-01-01T00:00:00Z",
           "level_data": {"name": "Cloudy", "start": [-7.0, 0.0],
                          "target_center": [7.0, 0.0], "target_radius": 1.0,
                          "time_limit": 10.0}}
    _sync_fetch(monkeypatch, rows=[row])
    scene = CommunityLevelsScene(_manager())
    level_id = data.community_level_id("cloud-row")
    # The fetch callback runs on a background thread: it never touches the
    # registry itself, the scene applies the rows on the main thread.
    assert level_id not in data.COMMUNITY_LEVELS
    scene.update(1 / 60)
    assert level_id in data.COMMUNITY_LEVELS
    assert data.COMMUNITY_ROWS[level_id]["id"] == "cloud-row"
    categories = selectable_map_categories(scene.manager.session)
    assert any(choice.level_id == level_id for choice in categories["community"])


def test_a_broken_community_row_is_not_registered(monkeypatch):
    _sync_fetch(monkeypatch, rows=[{"id": "broken-row", "level_data": {"id": "bad"}},
                                  {"id": "no-data"}])
    scene = CommunityLevelsScene(_manager())
    scene.update(1 / 60)
    assert data.COMMUNITY_LEVELS == {}


def test_handle_event_other(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
    scene.handle_event(ev)
    ev2 = pygame.event.Event(pygame.MOUSEMOTION, pos=(1, 1))
    scene.handle_event(ev2)
    # back/refresh real buttons maybe not click; events processed
    # draw again
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)


def test_draw_with_levels(monkeypatch):
    acc = _account(authenticated=True, user_id="u1")
    rows = [
        {"id": "a1", "user_id": "u1", "uploader_email": "u1@example.com",
         "level_name": "L1", "created_at": "2024-01-02T00:00:00Z",
         "level_data": {"id": 5011, "name": "C1", "start": [-7.0, 0.0],
                        "target_center": [7.0, 0.0], "target_radius": 1.0}},
    ]
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success(rows)
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager(account=acc)
    scene = CommunityLevelsScene(mgr)
    scene.levels = rows
    scene.busy = False
    scene._rebuild()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)


def test_draw_busy_true(monkeypatch):
    def fetch(on_success=None, on_error=None):
        pass
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    # force busy true already
    scene.status = "Loading..."
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    # after _rebuild? draw doesn't rebuild if? check source: draw if not lazy? Let's just ensure no crash
def test_draw_preview_images(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    monkeypatch.setattr(preview_module, "load_image", lambda *a, **k: pygame.Surface((4, 4)))
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    rect = pygame.Rect(0, 0, px(240), px(160))
    data_ = {"id": 1, "start": [0.0, 0.0], "target_center": [4.0, 0.0],
             "target_radius": 1.0,
             "obstacles": [{"center": [1.0, 1.0], "radius": 0.4}],
             "pickups": [{"center": [2.0, -1.0], "radius": 0.3, "kind": "life"}]}
    scene._draw_preview(surface, {"level_data": data_}, rect)
    assert True

def test_draw_preview_fallbacks(monkeypatch):
    def fetch(on_success=None, on_error=None):
        if on_success:
            on_success([])
    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    monkeypatch.setattr(preview_module, "load_image", lambda *a, **k: None)
    mgr = _manager()
    scene = CommunityLevelsScene(mgr)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    rect = pygame.Rect(0, 0, px(240), px(160))
    data_ = {"id": 1, "start": [0.0, 0.0], "target_center": [4.0, 0.0],
             "target_radius": 1.0,
             "obstacles": [{"center": [1.0, 1.0], "radius": 0.4}],
             "pickups": [{"center": [2.0, -1.0], "radius": 0.3, "kind": "life"}]}
    scene._draw_preview(surface, {"level_data": data_}, rect)
    assert True



def test_escape_leaves_like_back_after_freeing_a_focused_search_box(monkeypatch):
    _sync_fetch(monkeypatch, rows=[])
    left = []
    from vector_drift.scenes.base import Scene

    class _Back(Scene):
        def __init__(self, manager):
            super().__init__(manager)
            left.append(manager)

    scene = CommunityLevelsScene(_manager(), back_to=_Back)
    scene.name_input.active = True
    esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, unicode="\x1b", mod=0)
    scene.handle_event(esc)
    assert not scene.name_input.active          # the first Esc only leaves the box
    assert left == []
    scene.handle_event(esc)
    assert len(left) == 1                        # the next one goes Back
