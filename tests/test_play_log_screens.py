"""Screens and lesson pages in the play log."""

import json

import pygame
import pytest

from vector_drift.play_log import PlayLog
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes.menu import MenuScene
from vector_drift.scenes.tutorial_menu import TutorialMenuScene, open_blocks_lesson
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")


class Audio:
    def play(self, *a, **k):
        pass

    def start_loop(self, *a, **k):
        pass

    def stop_loop(self, *a, **k):
        pass

    def toggle_mute(self):
        pass


@pytest.fixture
def log_path(tmp_path):
    return tmp_path / "play_log.jsonl"


@pytest.fixture
def manager(log_path):
    return SceneManager(Audio(), play_log=PlayLog(log_path))


def _entries(path, event=None):
    if not path.exists():
        return []
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [e for e in entries if event is None or e["event"] == event]


def _click(manager, rect):
    manager.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))


# --- screens ----------------------------------------------------------------------------

def test_each_new_screen_is_recorded_by_its_class_name(manager, log_path):
    menu = MenuScene(manager)
    manager.switch(menu)
    manager.switch(menu)                        # the same screen again: nothing new
    manager.switch(TutorialMenuScene(manager))
    assert [e["name"] for e in _entries(log_path, "screen")] == ["MenuScene", "TutorialMenuScene"]


def test_a_restart_is_a_new_screen(manager, log_path):
    manager.session.level_id = 1
    manager.switch(GameScene(manager))
    manager.switch(GameScene(manager))
    assert [e["name"] for e in _entries(log_path, "screen")] == ["GameScene", "GameScene"]


# --- lesson pages -----------------------------------------------------------------------

def test_lesson_pages_opened_from_the_tutorial(manager, log_path):
    lesson = tutorial().lesson
    scene = LessonScene(manager)
    manager.switch(scene)
    _click(manager, scene.next_button.rect)
    pages = _entries(log_path, "lesson_page")
    assert [(e["lesson"], e["page"], e["source"]) for e in pages] == [
        (lesson.title, 1, "tutorial"), (lesson.title, 2, "tutorial")]


def test_a_page_with_an_id_is_recorded_by_its_id(manager, log_path):
    blocks = tutorial().blocks_lesson
    manager.switch(open_blocks_lesson(manager, 1))
    (page,) = _entries(log_path, "lesson_page")
    assert (page["lesson"], page["page"], page["source"]) == (blocks.title, blocks.pages[1].id, "tutorial")


def test_a_lesson_page_opened_over_a_paused_level_comes_from_the_pause_menu(manager, log_path):
    manager.session.level_id = 1
    game = GameScene(manager)
    manager.switch(game)
    block_id = tutorial().blocks_lesson.pages[0].id
    game._open_pause()
    game._open_block_lesson(block_id)
    (page,) = _entries(log_path, "lesson_page")
    assert (page["page"], page["source"]) == (block_id, "pause")


# --- cleared pages ----------------------------------------------------------------------

def test_a_cleared_page_is_recorded_the_first_time_only(manager, log_path):
    scene = LessonScene(manager)
    scene.mark_cleared(1)
    scene.mark_cleared(1)
    (cleared,) = _entries(log_path, "lesson_cleared")
    assert (cleared["lesson"], cleared["page"]) == (tutorial().lesson.title, 2)


def test_a_saved_clear_is_recorded_once_by_its_page_id(manager, log_path):
    blocks = tutorial().blocks_lesson
    scene = open_blocks_lesson(manager, 0)
    scene.mark_cleared(0)
    scene.mark_cleared(0)
    again = open_blocks_lesson(manager, 0)      # already saved: not a first clear
    again.mark_cleared(0)
    (cleared,) = _entries(log_path, "lesson_cleared")
    assert (cleared["lesson"], cleared["page"]) == (blocks.title, blocks.pages[0].id)
