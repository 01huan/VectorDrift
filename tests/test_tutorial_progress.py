"""Tutorial progress: reopened where it was left, saved and merged like the rest."""

import json
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.account.integration import (
    TUTORIAL_PROGRESS_KEY,
    apply_profile_to_session,
    load_guest_profile_into_session,
    profiles_equal,
    reset_session_to_guest,
    save_guest_profile,
    session_to_profile,
)
from vector_drift.account.models import PlayerProfile
from vector_drift.scenes.base import SceneManager, Session
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _session(progress=None):
    session = Session()
    session.tutorial_progress = dict(progress or {})
    return session


def _click(scene, button):
    pos = button.rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))


# --- saved with the profile ---------------------------------------------------------
def test_progress_rides_in_the_profile_stats():
    profile = session_to_profile(_session({"basics": 2}), "u1")
    assert profile.stats[TUTORIAL_PROGRESS_KEY] == {"basics": 2}


def test_progress_survives_a_guest_save_and_load():
    save_guest_profile(_session({"lesson": 1}))
    loaded = _session()
    assert load_guest_profile_into_session(loaded) is True
    assert loaded.tutorial_progress == {"lesson": 1}
    assert TUTORIAL_PROGRESS_KEY not in loaded.stats      # kept apart from win/fail stats


def test_progress_survives_a_cloud_round_trip():
    # Through JSON, the way the cloud row is stored and read back.
    row = json.loads(json.dumps(session_to_profile(_session({"basics": 3}), "u1").to_row()))
    loaded = _session()
    apply_profile_to_session(loaded, PlayerProfile.from_row(row, "u1"), "u1")
    assert loaded.tutorial_progress == {"basics": 3}


def test_applying_a_save_keeps_the_furthest_progress():
    profile = PlayerProfile(user_id="u1",
                            stats={TUTORIAL_PROGRESS_KEY: {"basics": 1, "lesson": 2}})
    session = _session({"basics": 3})
    apply_profile_to_session(session, profile, "u1")
    assert session.tutorial_progress == {"basics": 3, "lesson": 2}


def test_merging_an_old_finished_save_does_not_skip_the_new_blocks_page():
    from vector_drift.tutorial import BASICS_VERSION
    profile = PlayerProfile(user_id="u1",
                            stats={TUTORIAL_PROGRESS_KEY: {"basics": 4}})
    session = _session({"basics": 3, "basics_version": BASICS_VERSION})
    apply_profile_to_session(session, profile, "u1")
    assert session.tutorial_progress["basics"] == 3


@pytest.mark.parametrize("saved", ["2", [2], {"basics": "2"}, {"basics": True}, {"basics": -1}])
def test_broken_saved_progress_is_ignored(saved):
    session = _session()
    apply_profile_to_session(session, PlayerProfile(
        user_id="u1", stats={TUTORIAL_PROGRESS_KEY: saved}), "u1")
    assert session.tutorial_progress == {}


def test_progress_alone_never_makes_local_and_cloud_data_differ():
    local = session_to_profile(_session({"basics": 2}), "guest")
    cloud = PlayerProfile(user_id="u1", stats={k: v for k, v in local.stats.items()
                                               if k != TUTORIAL_PROGRESS_KEY})
    assert profiles_equal(local, cloud)


def test_deleting_local_data_forgets_the_progress():
    session = _session({"basics": 3})
    reset_session_to_guest(session)
    assert session.tutorial_progress == {}


# --- where each screen reopens -------------------------------------------------------
def test_the_walkthrough_reopens_at_the_saved_step():
    from vector_drift.scenes.tutorial_screen import TutorialScene
    manager = _manager()
    manager.session.tutorial_progress = {"basics": 2}
    assert TutorialScene(manager).inner.index == 2


def test_an_old_finished_walkthrough_reopens_on_the_new_blocks_page():
    from vector_drift.scenes.tutorial_screen import TutorialScene
    from vector_drift.tutorial import BASICS_VERSION
    manager = _manager()
    manager.session.tutorial_progress = {"basics": 4}       # the old four-page Basics
    assert TutorialScene(manager).inner.index == 3
    assert manager.session.tutorial_progress == {"basics": 3,
                                                 "basics_version": BASICS_VERSION}


@pytest.mark.parametrize("bad", ["2", None, 2.5, True, [2]])
def test_a_damaged_basics_version_reads_as_the_old_one(bad):
    from vector_drift.tutorial import BASICS_VERSION, migrate_basics_progress
    progress = migrate_basics_progress({"basics": 4, "basics_version": bad})
    assert progress["basics"] == 3
    assert progress["basics_version"] == BASICS_VERSION


def test_a_damaged_cloud_version_does_not_crash():
    profile = PlayerProfile(user_id="u1", stats={
        TUTORIAL_PROGRESS_KEY: {"basics": 4, "basics_version": "2"}})
    session = _session()
    apply_profile_to_session(session, profile, "u1")
    assert session.tutorial_progress["basics"] == 3


def test_a_current_finished_walkthrough_stays_on_help():
    from vector_drift.scenes.tutorial_screen import TutorialScene
    from vector_drift.tutorial import BASICS_VERSION
    manager = _manager()
    manager.session.tutorial_progress = {"basics": 4, "basics_version": BASICS_VERSION}
    assert TutorialScene(manager).inner.index == 4


def test_a_finished_walkthrough_starts_over():
    from vector_drift.scenes.tutorial_screen import TutorialScene
    manager = _manager()
    manager.session.tutorial_progress = {"basics": len(tutorial().basics)}
    assert TutorialScene(manager).inner.index == 0


def test_the_lesson_reopens_at_the_saved_page():
    from vector_drift.scenes.lesson import LessonScene
    manager = _manager()
    manager.session.tutorial_progress = {"lesson": 2}
    assert LessonScene(manager).index == 2


def test_a_finished_lesson_starts_over():
    from vector_drift.scenes.lesson import LessonScene
    manager = _manager()
    manager.session.tutorial_progress = {"lesson": len(tutorial().lesson.pages)}
    assert LessonScene(manager).index == 0


@pytest.mark.parametrize("saved", [-1, 99, "2", True])
def test_a_bad_saved_position_starts_at_the_top(saved):
    from vector_drift.scenes.lesson import LessonScene
    from vector_drift.scenes.tutorial_screen import TutorialScene
    manager = _manager()
    manager.session.tutorial_progress = {"basics": saved, "lesson": saved}
    assert TutorialScene(manager).inner.index == 0
    assert LessonScene(manager).index == 0


def test_finishing_a_step_records_it():
    from vector_drift.scenes.tutorial_basics import BasicsScene
    from vector_drift.tutorial import BASICS_VERSION
    manager = _manager()
    BasicsScene(manager, 0).advance()
    assert manager.session.tutorial_progress == {"basics": 1,
                                                 "basics_version": BASICS_VERSION}


def test_finishing_the_walkthrough_marks_it_done():
    from vector_drift.scenes.tutorial_basics import BasicsScene
    manager = _manager()
    BasicsScene(manager, len(tutorial().basics) - 1).advance()
    assert manager.session.tutorial_progress["basics"] == len(tutorial().basics)


def test_leaving_early_does_not_mark_done():
    from vector_drift.scenes.lesson import LessonScene
    from vector_drift.scenes.tutorial_basics import BasicsScene
    manager = _manager()
    esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0)
    BasicsScene(manager, 0).handle_event(esc)
    LessonScene(manager).handle_event(esc)
    assert manager.session.tutorial_progress == {}


def test_finishing_the_lesson_marks_it_done():
    from vector_drift.scenes.lesson import LessonScene
    manager = _manager()
    scene = LessonScene(manager, len(tutorial().lesson.pages) - 1)
    _click(scene, scene.next_button)
    assert manager.session.tutorial_progress["lesson"] == len(tutorial().lesson.pages)


def test_switching_accounts_does_not_carry_progress_over():
    session = _session({"basics": 2})
    session.user_id = "a"
    apply_profile_to_session(session, PlayerProfile(user_id="b", stats={}), "b")
    assert session.tutorial_progress == {}


def test_the_blocks_lesson_keeps_its_own_progress():
    """It counts cleared pages by id; the main lesson's page must not resume it."""
    from vector_drift.scenes.tutorial_menu import open_blocks_lesson
    manager = _manager()
    manager.session.tutorial_progress = {"lesson": 2}
    scene = open_blocks_lesson(manager)
    assert scene.index == 0
    assert manager.session.tutorial_progress == {"lesson": 2}


def test_the_tutorial_menu_marks_progress():
    from vector_drift.scenes.tutorial_menu import TutorialMenuScene
    manager = _manager()
    manager.session.tutorial_progress = {"basics": 2, "lesson": len(tutorial().lesson.pages)}
    scene = TutorialMenuScene(manager)
    assert scene.marks == {"basics": "resume", "lesson": "done"}
