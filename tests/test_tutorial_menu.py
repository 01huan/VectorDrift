"""The Tutorial menu: what the Tutorial button on level select opens."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.levels import LevelSelectScene
from vector_drift.scenes.menu import MenuScene
from vector_drift.scenes.story import StoryScene
from vector_drift.scenes.tutorial_menu import TutorialMenuScene
from vector_drift.scenes.tutorial_screen import TutorialScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(seen_intro=True):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.seen_intro = seen_intro
    return manager


def _open():
    manager = _manager()
    scene = TutorialMenuScene(manager)
    manager.switch(scene)
    return manager, scene


def _click(manager, button):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        manager.scene.handle_event(pygame.event.Event(kind, button=1, pos=button.rect.center))


def _key(manager, key):
    manager.scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))


def _button(scene, label):
    return next(b for b, _action in scene.buttons if b.label == label)


def test_the_tutorial_button_on_level_select_opens_the_menu():
    manager = _manager()
    levels = LevelSelectScene(manager)
    manager.switch(levels)
    _click(manager, levels.tutorial_button)
    assert isinstance(manager.scene, TutorialMenuScene)


def test_the_buttons_from_top_to_bottom():
    _, scene = _open()
    assert [b.label for b, _action in scene.buttons] == [
        "Story", "Basics", "What is a vector field?", "Field Blocks (0/7)", "Back"]
    tops = [b.rect.top for b, _action in scene.buttons]
    assert tops == sorted(tops)
    for (a, _), (b, _) in zip(scene.buttons, scene.buttons[1:]):
        assert a.rect.bottom < b.rect.top
    assert all(scene.card.contains(b.rect) for b, _action in scene.buttons)
    assert pygame.Rect(0, 0, config.WINDOW_W, config.WINDOW_H).contains(scene.card)


def test_the_title_is_tutorial(monkeypatch):
    from vector_drift.scenes import tutorial_menu
    drawn = []
    real = tutorial_menu.draw_text
    monkeypatch.setattr(tutorial_menu, "draw_text",
                        lambda s, text, *a, **k: drawn.append(text) or real(s, text, *a, **k))
    _, scene = _open()
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert "Tutorial" in drawn


def test_story_plays_the_story_then_returns_to_the_menu():
    manager, scene = _open()
    _click(manager, _button(scene, "Story"))
    assert isinstance(manager.scene, StoryScene) and manager.scene.index == 0
    _key(manager, pygame.K_ESCAPE)                  # skip the story
    assert isinstance(manager.scene, TutorialMenuScene)


def test_basics_opens_the_tutorial_screen():
    manager, scene = _open()
    _click(manager, _button(scene, "Basics"))
    assert isinstance(manager.scene, TutorialScene) and manager.scene.inner.index == 0


def test_what_is_a_vector_field_opens_the_lesson():
    from vector_drift.scenes.lesson import LessonScene
    manager, scene = _open()
    _click(manager, _button(scene, "What is a vector field?"))
    assert isinstance(manager.scene, LessonScene) and manager.scene.index == 0


def test_back_goes_to_level_select():
    manager, scene = _open()
    _click(manager, _button(scene, "Back"))
    assert isinstance(manager.scene, LevelSelectScene)


def test_esc_goes_to_level_select():
    manager, _scene = _open()
    _key(manager, pygame.K_ESCAPE)
    assert isinstance(manager.scene, LevelSelectScene)


def test_the_first_start_still_goes_story_then_tutorial_screen_without_the_menu():
    manager = _manager(seen_intro=False)
    manager.switch(MenuScene(manager))
    _key(manager, pygame.K_RETURN)
    assert isinstance(manager.scene, StoryScene)
    _key(manager, pygame.K_ESCAPE)
    assert isinstance(manager.scene, TutorialScene)
