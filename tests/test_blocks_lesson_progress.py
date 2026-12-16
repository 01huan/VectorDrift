"""Which pages of "Field Blocks" the player has cleared: saved like seen_intro, shown in the menu."""

import json
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.account.integration import (
    BLOCKS_LESSON_CLEARED_KEY,
    apply_guest_profile_to_session,
    apply_profile_to_session,
    load_guest_profile_into_session,
    profiles_equal,
    reset_session_to_guest,
    save_guest_profile,
    session_to_profile,
)
from vector_drift.account.local_profile_manager import LocalProfileManager
from vector_drift.account.models import PlayerProfile
from vector_drift.scenes.base import SceneManager, Session
from vector_drift.scenes.game_layout import FLIGHT
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes.lesson_block_page import BlockPageView
from vector_drift.scenes.tutorial_menu import TutorialMenuScene, blocks_lesson_label, open_blocks_lesson
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")

PAGES = len(tutorial().blocks_lesson.pages)
IDS = [page.id for page in tutorial().blocks_lesson.pages]


def _session(cleared=()):
    session = Session()
    session.blocks_lesson_cleared = set(cleared)
    return session


def _manager(cleared=(), account=None):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio, account) if account is not None else SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.blocks_lesson_cleared = set(cleared)
    return manager


def _click(scene, pos):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))


def _menu(cleared=()):
    manager = _manager(cleared)
    scene = TutorialMenuScene(manager)
    manager.switch(scene)
    return manager, scene


def _blocks_button(scene):
    return next(b for b, action in scene.buttons if action == "blocks")


def _clear_page(scene):
    """Fly the open page's reference solution to the planet."""
    page = scene.page
    page.editor.set_block(page.spec.solution)
    page.block_changed(page.spec.solution)
    page.launch()
    for _ in range(12 * 60):
        if page.game.state != FLIGHT:
            break
        scene.update(1 / 60)


# --- the record ------------------------------------------------------------------------------------
def test_a_new_session_has_cleared_nothing():
    assert Session().blocks_lesson_cleared == set()


def test_the_record_rides_in_the_profile_stats_as_page_ids():
    profile = session_to_profile(_session({"swirl", "adding"}), "u1")
    assert profile.stats[BLOCKS_LESSON_CLEARED_KEY] == ["adding", "swirl"]
    assert session_to_profile(_session(), "u1").stats[BLOCKS_LESSON_CLEARED_KEY] == []


def test_the_record_survives_a_guest_save_and_load():
    save_guest_profile(_session({"pull", "stretch"}))
    loaded = _session()
    assert load_guest_profile_into_session(loaded) is True
    assert loaded.blocks_lesson_cleared == {"pull", "stretch"}
    assert BLOCKS_LESSON_CLEARED_KEY not in loaded.stats


def test_the_record_survives_a_cloud_profile_round_trip():
    row = json.loads(json.dumps(session_to_profile(_session({"switch"}), "u1").to_row()))
    loaded = _session()
    apply_profile_to_session(loaded, PlayerProfile.from_row(row, "u1"), "u1")
    assert loaded.blocks_lesson_cleared == {"switch"}


def test_an_old_save_without_the_record_reads_as_nothing_cleared():
    session = _session()
    apply_guest_profile_to_session(session, PlayerProfile(user_id="guest", stats={"reason": "TIME UP"}))
    assert session.blocks_lesson_cleared == set()


def test_a_broken_record_keeps_only_page_ids():
    session = _session()
    stats = {BLOCKS_LESSON_CLEARED_KEY: ["push", "", "  ", None, 3, True, ["ramp"], "later"]}
    apply_profile_to_session(session, PlayerProfile(user_id="u1", stats=stats), "u1")
    assert session.blocks_lesson_cleared == {"push", "later"}          # an unknown id is kept
    apply_profile_to_session(session, PlayerProfile(user_id="u1", stats={BLOCKS_LESSON_CLEARED_KEY: "ramp"}), "u1")
    assert session.blocks_lesson_cleared == {"push", "later"}


def test_applying_a_save_keeps_every_page_either_side_cleared():
    profile = PlayerProfile(user_id="u1", stats={BLOCKS_LESSON_CLEARED_KEY: ["pull", "adding"]})
    cloud = _session({"push", "pull"})
    apply_profile_to_session(cloud, profile, "u1")              # signing in
    assert cloud.blocks_lesson_cleared == {"push", "pull", "adding"}
    guest = _session({"swirl"})
    apply_guest_profile_to_session(guest, profile)              # loading the guest save
    assert guest.blocks_lesson_cleared == {"pull", "adding", "swirl"}


def test_the_record_alone_never_makes_local_and_cloud_data_differ():
    local = session_to_profile(_session({"push", "pull"}), "guest")
    cloud = PlayerProfile(user_id="u1", stats={k: v for k, v in local.stats.items()
                                               if k != BLOCKS_LESSON_CLEARED_KEY})
    assert profiles_equal(local, cloud)
    cloud.stats[BLOCKS_LESSON_CLEARED_KEY] = ["stretch"]
    assert profiles_equal(local, cloud)


def test_deleting_local_data_forgets_the_record():
    session = _session({"push", "pull"})
    reset_session_to_guest(session)
    assert session.blocks_lesson_cleared == set()


# --- clearing a page ---------------------------------------------------------------------------------
def test_reaching_the_planet_records_the_page_and_saves_it_at_once():
    manager = _manager()
    scene = open_blocks_lesson(manager, 1)
    manager.switch(scene)
    _clear_page(scene)
    assert manager.session.blocks_lesson_cleared == {"pull"}            # page 2
    saved = LocalProfileManager().load()
    assert saved is not None and saved.stats[BLOCKS_LESSON_CLEARED_KEY] == ["pull"]


def test_the_cloud_profile_is_saved_too_when_signed_in():
    sent = []
    account = SimpleNamespace(
        is_authenticated=lambda: True, current_user=SimpleNamespace(id="u-blocks"), is_busy=False,
        save_profile_async=lambda profile, on_success=None, on_error=None, on_skipped=None: sent.append(profile))
    manager = _manager(account=account)
    manager.account = account
    scene = open_blocks_lesson(manager, 0)
    manager.switch(scene)
    _clear_page(scene)
    assert sent and sent[-1].stats[BLOCKS_LESSON_CLEARED_KEY] == ["push"]


def test_a_page_cleared_before_shows_its_check_mark():
    manager = _manager({"swirl"})
    scene = open_blocks_lesson(manager, 3)
    manager.switch(scene)
    assert isinstance(scene.page, BlockPageView)
    assert scene.page.cleared and scene.page.title.endswith("✓")
    scene._open_page(2)
    assert not scene.page.cleared


def test_clearing_again_saves_nothing_new(monkeypatch):
    from vector_drift.scenes import lesson as lesson_module
    saves = []
    monkeypatch.setattr(lesson_module, "save_progress", lambda *a: saves.append(a))
    manager = _manager({"push"})
    scene = open_blocks_lesson(manager, 0)
    manager.switch(scene)
    _clear_page(scene)
    assert saves == [] and manager.session.blocks_lesson_cleared == {"push"}


def test_the_vector_field_lesson_records_nothing():
    manager = _manager()
    scene = LessonScene(manager, 2)
    manager.switch(scene)
    scene.mark_cleared(2)
    assert manager.session.blocks_lesson_cleared == set()


# --- the Tutorial menu ---------------------------------------------------------------------------------
@pytest.mark.parametrize("cleared, label", [
    ((), f"Field Blocks (0/{PAGES})"),
    (("push", "adding", "swirl"), f"Field Blocks (3/{PAGES})"),
    (IDS[1:], f"Field Blocks ({PAGES - 1}/{PAGES})"),
    (IDS, "Field Blocks ✓"),
])
def test_the_menu_button_shows_the_progress(cleared, label):
    assert blocks_lesson_label(_session(cleared)) == label
    _, scene = _menu(cleared)
    assert _blocks_button(scene).label == label


def test_pages_that_no_longer_exist_do_not_count():
    assert blocks_lesson_label(_session({"push", "magnet"})) == f"Field Blocks (1/{PAGES})"


def test_the_record_follows_a_page_when_the_pages_are_reordered():
    """Cleared pages are kept by id, so moving a page keeps its record with it."""
    from dataclasses import replace
    lesson = tutorial().blocks_lesson
    pages = list(lesson.pages)
    pages[0], pages[1] = pages[1], pages[0]                 # Pull first, then Push
    swapped = replace(lesson, pages=tuple(pages))
    manager = _manager({"push"})
    scene = LessonScene(manager, 0, lesson=swapped, done=TutorialMenuScene, save_clears=True)
    manager.switch(scene)
    assert scene.page.spec.id == "pull" and not scene.is_cleared(0)
    assert scene.is_cleared(1)                              # Push, now the second page
    _clear_page(scene)                                      # clear Pull, now the first page
    assert manager.session.blocks_lesson_cleared == {"push", "pull"}


def test_field_blocks_sits_under_what_is_a_vector_field():
    _, scene = _menu()
    actions = [action for _b, action in scene.buttons]
    assert actions.index("blocks") == actions.index("lesson") + 1


def test_field_blocks_opens_page_1_and_back_and_done_return_to_the_menu():
    manager, scene = _menu()
    _click(scene, _blocks_button(scene).rect.center)
    lesson = manager.scene
    assert isinstance(lesson, LessonScene) and lesson.index == 0
    assert lesson.lesson is tutorial().blocks_lesson
    lesson.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="",
                                           scancode=0))
    assert isinstance(manager.scene, TutorialMenuScene)
    lesson = open_blocks_lesson(manager, PAGES - 1)
    manager.switch(lesson)
    done = next(b for b in lesson.buttons() if b.label == "Done")
    _click(lesson, done.rect.center)
    assert isinstance(manager.scene, TutorialMenuScene)


def test_the_menu_shows_the_new_progress_after_the_lesson():
    manager, scene = _menu()
    _click(scene, _blocks_button(scene).rect.center)
    lesson = manager.scene
    _clear_page(lesson)
    lesson.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="",
                                           scancode=0))
    assert _blocks_button(manager.scene).label == f"Field Blocks (1/{PAGES})"
