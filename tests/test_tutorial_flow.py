"""How the tutorial is reached: first Start -> story -> tutorial screen -> lesson -> level select,
and the Tutorial button on level select (menu -> Story -> story -> menu,
or menu -> Basics -> tutorial screen)."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.lesson import LessonScene
from vector_drift.scenes import levels as levels_module
from vector_drift.scenes.levels import LevelSelectScene
from vector_drift.scenes.menu import MenuScene
from vector_drift.scenes.story import StoryScene
from vector_drift.scenes.tutorial_basics import BasicsScene
from vector_drift.scenes.tutorial_menu import TutorialMenuScene
from vector_drift.scenes.tutorial_screen import TutorialScene
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager(seen_intro=False):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    manager.session.seen_intro = seen_intro
    return manager


def _key(manager, key):
    manager.scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="",
                                                  scancode=0))


def _click(manager, rect):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        manager.scene.handle_event(pygame.event.Event(kind, button=1, pos=rect.center))


def _start(manager):
    manager.switch(MenuScene(manager))
    _key(manager, pygame.K_RETURN)


def _play_story_through(manager):
    story = manager.scene
    assert isinstance(story, StoryScene)
    for _ in range(len(story.panels)):
        story.update(3.0)               # long enough for the ship's line to be typed out
        story.update(3.0)
        story.next()


def _end_story(manager, how):
    if how == "played through":
        _play_story_through(manager)
    elif how == "skip":
        _click(manager, manager.scene.skip_button.rect)
    else:
        _key(manager, pygame.K_ESCAPE)


def _press_tutorial(manager, label="Story"):
    """The Tutorial button, then ``label`` in its menu: the scene that opens."""
    scene = LevelSelectScene(manager)
    manager.switch(scene)
    _click(manager, scene.tutorial_button.rect)
    assert isinstance(manager.scene, TutorialMenuScene)
    button = next(b for b, _action in manager.scene.buttons if b.label == label)
    _click(manager, button.rect)
    return manager.scene


def _on_tutorial_screen(manager, step=0):
    scene = manager.scene
    return isinstance(scene, TutorialScene) and scene.inner.index == step


# --- the first Start ----------------------------------------------------------------------
def _on_lesson(manager, page=0):
    scene = manager.scene
    return isinstance(scene, LessonScene) and scene.index == page


def _press_lesson(manager, label):
    lesson = manager.scene
    _click(manager, next(b for b in lesson.buttons() if b.label == label).rect)


def test_first_start_plays_the_story_then_basics_then_the_lesson_then_level_select():
    manager = _manager()
    _start(manager)
    _play_story_through(manager)
    assert _on_tutorial_screen(manager)
    _key(manager, pygame.K_ESCAPE)
    assert _on_lesson(manager)
    _key(manager, pygame.K_ESCAPE)
    assert isinstance(manager.scene, LevelSelectScene)


@pytest.mark.parametrize("how", ["skip", "esc"])
def test_skipping_the_first_story_still_opens_basics(how):
    manager = _manager()
    _start(manager)
    _end_story(manager, how)
    assert _on_tutorial_screen(manager)


@pytest.mark.parametrize("how", ["exit", "esc"])
def test_leaving_the_first_basics_half_way_still_opens_the_lesson(how):
    manager = _manager()
    _start(manager)
    _end_story(manager, "skip")
    if how == "exit":
        _click(manager, manager.scene.exit_button.rect)
    else:
        _key(manager, pygame.K_ESCAPE)
    assert _on_lesson(manager)


def test_finishing_the_first_basics_opens_the_lesson():
    manager = _manager()
    _start(manager)
    _end_story(manager, "skip")
    screen = manager.scene
    screen.switch_from_inside(BasicsScene(screen.inner_manager, len(tutorial().basics) - 1,
                                         restore=screen.inner.restore))
    inner = screen.inner
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):     # full-size coordinates
        inner.handle_event(pygame.event.Event(kind, button=1, pos=inner.card_button.rect.center))
    assert _on_lesson(manager)


@pytest.mark.parametrize("how", ["back", "esc", "done"])
def test_every_way_out_of_the_first_lesson_goes_to_level_select(how):
    manager = _manager()
    _start(manager)
    _end_story(manager, "skip")
    _key(manager, pygame.K_ESCAPE)
    if how == "back":
        _press_lesson(manager, "Back")
    elif how == "esc":
        _key(manager, pygame.K_ESCAPE)
    else:
        lesson = manager.scene
        lesson._open_page(len(lesson.lesson.pages) - 1)
        _press_lesson(manager, "Done")
    assert isinstance(manager.scene, LevelSelectScene)


def test_the_first_start_gives_the_session_back_after_the_whole_chain():
    manager = _manager()
    manager.session.fx_text, manager.session.fy_text = "x", "y"
    _start(manager)
    _end_story(manager, "skip")
    _key(manager, pygame.K_ESCAPE)
    _key(manager, pygame.K_ESCAPE)
    assert (manager.session.fx_text, manager.session.fy_text) == ("x", "y")


def test_after_basics_start_goes_straight_to_level_select():
    manager = _manager()
    _start(manager)
    _key(manager, pygame.K_ESCAPE)                  # skip the story
    _key(manager, pygame.K_ESCAPE)                  # leave Basics half way
    _key(manager, pygame.K_ESCAPE)                  # leave the lesson
    _start(manager)
    assert isinstance(manager.scene, LevelSelectScene)


def test_finishing_basics_ends_at_level_select():
    manager = _manager(seen_intro=True)
    manager.switch(BasicsScene(manager, len(tutorial().basics) - 1))
    _click(manager, manager.scene.card_button.rect)
    assert isinstance(manager.scene, LevelSelectScene)


# --- the story achievement -------------------------------------------------------------------
def test_the_first_story_watched_through_unlocks_is_anyone_out_there():
    manager = _manager()
    _start(manager)
    _play_story_through(manager)
    assert "is_anyone_out_there" in manager.session.achievements


def test_the_story_from_the_tutorial_button_unlocks_it_too():
    manager = _manager(seen_intro=True)
    _press_tutorial(manager)
    _play_story_through(manager)
    assert "is_anyone_out_there" in manager.session.achievements
    assert isinstance(manager.scene, TutorialMenuScene)


def test_a_skipped_story_unlocks_nothing():
    manager = _manager()
    _start(manager)
    _key(manager, pygame.K_ESCAPE)
    assert "is_anyone_out_there" not in manager.session.achievements


# --- the Tutorial button ----------------------------------------------------------------------
def test_the_tutorial_button_plays_the_story_from_its_menu():
    manager = _manager(seen_intro=True)
    story = _press_tutorial(manager)
    assert isinstance(story, StoryScene) and story.index == 0


@pytest.mark.parametrize("how", ["played through", "skip", "esc"])
def test_the_story_from_the_tutorial_button_always_ends_on_the_tutorial_menu(how):
    manager = _manager(seen_intro=True)
    _press_tutorial(manager)
    _end_story(manager, how)
    assert isinstance(manager.scene, TutorialMenuScene)
    assert ("is_anyone_out_there" in manager.session.achievements) == (how == "played through")


def test_basics_from_the_tutorial_button_opens_the_tutorial_screen_without_the_story():
    manager = _manager(seen_intro=True)
    visited = []
    real = manager.switch
    manager.switch = lambda scene, *a, **k: visited.append(scene) or real(scene, *a, **k)
    _press_tutorial(manager, "Basics")
    assert [type(s) for s in visited] == [LevelSelectScene, TutorialMenuScene, TutorialScene]
    assert _on_tutorial_screen(manager)


def test_basics_from_the_tutorial_menu_does_not_chain_the_lesson():
    manager = _manager(seen_intro=True)
    _press_tutorial(manager, "Basics")
    _key(manager, pygame.K_ESCAPE)
    assert isinstance(manager.scene, LevelSelectScene)


@pytest.mark.parametrize("how", ["back", "esc"])
def test_the_lesson_from_the_tutorial_menu_does_not_chain_anything(how):
    manager = _manager(seen_intro=True)
    _press_tutorial(manager, "What is a vector field?")
    assert _on_lesson(manager)
    if how == "back":
        _press_lesson(manager, "Back")
    else:
        _key(manager, pygame.K_ESCAPE)
    assert isinstance(manager.scene, TutorialMenuScene)


@pytest.mark.parametrize("how", ["exit", "esc"])
def test_leaving_the_tutorial_screen_goes_back_to_level_select(how):
    manager = _manager(seen_intro=True)
    scene = _press_tutorial(manager, "Basics")
    if how == "exit":
        _click(manager, scene.exit_button.rect)
    else:
        _key(manager, pygame.K_ESCAPE)
    assert isinstance(manager.scene, LevelSelectScene)


def test_level_select_itself_has_no_tutorial_popup():
    manager = _manager(seen_intro=True)
    scene = LevelSelectScene(manager)
    for name in ("tutorial_menu", "tutorial_items", "tutorial_card"):
        assert not hasattr(scene, name)
    for name in ("TUTORIAL_ITEMS", "TUTORIAL_CARD"):
        assert not hasattr(levels_module, name)
    with pytest.raises(TypeError):
        LevelSelectScene(manager, tutorial_menu=True)
    manager.switch(scene)
    _key(manager, pygame.K_ESCAPE)                  # Esc goes back to the main menu as before
    assert isinstance(manager.scene, MenuScene)
