"""The lesson "Field Blocks" and the field blocks' player text in every shipped language."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, i18n
from vector_drift.field_blocks import blocks
from vector_drift.scenes.base import SceneManager, Session
from vector_drift.scenes.tutorial_menu import TutorialMenuScene, blocks_lesson_label, open_blocks_lesson
from vector_drift.tutorial import tutorial

LANGUAGES = ("zh-TW", "ja", "ko")
# Variable names stay as they are in every language (no catalog entry).
IDENTIFIERS = {"x", "y"}


def _block_texts():
    texts = []
    for block in blocks().values():
        texts += [block.name, block.summary]
        texts += [p.label for p in block.params]
        for option in block.options:
            texts.append(option.label)
            texts += [label for _value, label in option.values]
    return [t for t in texts if t not in IDENTIFIERS]


def _lesson_texts():
    lesson = tutorial().blocks_lesson
    texts = [lesson.title]
    for page in lesson.pages:
        texts += [page.title, page.text, page.goal]
    return texts + ["Goal", "(fixed)", "Cleared!", "Launch", "Stop", "Reset", "Back to start",
                    "Field Blocks ({done}/{total})"]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("text", _block_texts() + _lesson_texts())
def test_every_text_has_a_translation(language, text):
    catalog = i18n._CATALOGS[language]
    assert text in catalog and catalog[text].strip() and catalog[text] != text


@pytest.fixture
def language(request, monkeypatch, tmp_path):
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: "en_US")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    i18n.set_language(request.param)
    yield request.param
    i18n.set_language("en")


@pytest.mark.parametrize("language", LANGUAGES, indirect=True)
def test_the_menu_label_is_translated(language):
    session = Session()
    session.blocks_lesson_cleared = {"push", "pull"}
    label = blocks_lesson_label(session)
    assert label == i18n.t("Field Blocks ({done}/{total})", done=2, total=7) and "2/7" in label
    assert label != "Field Blocks (2/7)"
    session.blocks_lesson_cleared = {page.id for page in tutorial().blocks_lesson.pages}
    assert blocks_lesson_label(session) == i18n.translate("Field Blocks") + " ✓"


@pytest.mark.parametrize("language", LANGUAGES, indirect=True)
def test_the_fixed_mark_is_translated(language, pygame_display):
    manager = _manager()
    scene = open_blocks_lesson(manager, 2)
    manager.switch(scene)
    (line,) = scene.page.fixed_lines()
    assert line.endswith(i18n.translate("(fixed)")) and "(fixed)" not in line


@pytest.mark.parametrize("language", LANGUAGES, indirect=True)
def test_every_page_and_the_menu_draw(language, pygame_display):
    manager = _manager()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    menu = TutorialMenuScene(manager)
    menu.draw(surface)
    for index in range(len(tutorial().blocks_lesson.pages)):
        scene = open_blocks_lesson(manager, index)
        manager.switch(scene)
        scene.update(0.0)
        scene.draw(surface)


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager
