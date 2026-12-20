"""The lesson "Field Blocks" and the field blocks' player text in every shipped language."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, i18n
from vector_drift.field_blocks import DESCRIBE_TEMPLATES, Block, blocks, describe
from vector_drift.scenes.base import SceneManager, Session
from vector_drift.scenes.tutorial_menu import TutorialMenuScene, blocks_lesson_label, open_blocks_lesson
from vector_drift.tutorial import tutorial

LANGUAGES = ("zh-TW", "ja", "ko")
# Variable names stay as they are in every language (no catalog entry).
IDENTIFIERS = {"x", "y"}


def _block_texts():
    from vector_drift.field_blocks import INVERSE_SLOPE_LABEL, SIDE_LABELS_ON_X

    texts = []
    for block in blocks().values():
        texts += [block.name, block.summary]
        texts += [p.label for p in block.params]
        for option in block.options:
            texts.append(option.label)
            texts += [label for _value, label in option.values]
    # Labels that only some option values show (Pull sideways, Switch along x)
    # still need a translation.
    texts += [INVERSE_SLOPE_LABEL, *SIDE_LABELS_ON_X.values()]
    return [t for t in texts if t not in IDENTIFIERS]


def _lesson_texts():
    lesson = tutorial().blocks_lesson
    texts = [lesson.title]
    for page in lesson.pages:
        texts += [page.title, page.text, page.goal]
    return texts + ["Goal", "(fixed)", "Cleared!", "Launch", "Stop", "Reset", "Back to start",
                    "Field Blocks ({done}/{total})"]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("text", _block_texts() + _lesson_texts() + list(DESCRIBE_TEMPLATES))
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
    assert label == i18n.t("Field Blocks ({done}/{total})", done=2, total=8) and "2/8" in label
    assert label != "Field Blocks (2/8)"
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


# One block of each kind, with every optional part of its description written.
DESCRIBED = [
    Block("push", params={"fx": -2.5, "fy": 3}),
    Block("pull", options={"axis": "x"}, params={"c": 4, "m": -0.5, "k": 2}),
    Block("swirl", params={"a": -6.7, "b": 2.5, "sx": 2}),
    Block("swirl", options={"direction": "cw"}, params={"a": 6}),
    Block("ramp", options={"target": "fy", "var": "y"}, params={"c": -7, "k": 0.5}),
    Block("switch", options={"target": "fy", "side": "below"}, params={"c": 3, "k": -10}),
    Block("switch", options={"side": "above"}, params={"c": 10}),
]
ENGLISH_WORDS = ("Push", "Pull", "Swirl", "Ramp", "Switch", "toward", "around", "clockwise",
                 "strength", "grows", "zero", "only where", ", on ")


def _numbers_and_names(text):
    import re
    return re.findall(r"-?\d+(?:\.\d+)?|(?<![A-Za-z])F?[xy](?![A-Za-z])", text)


@pytest.mark.parametrize("language", LANGUAGES, indirect=True)
@pytest.mark.parametrize("block", DESCRIBED, ids=lambda b: b.kind)
def test_describe_speaks_the_language_and_keeps_numbers_and_names(language, block):
    text = describe(block)
    i18n.set_language("en")
    english = describe(block)
    i18n.set_language(language)
    assert text != english
    for word in ENGLISH_WORDS:
        assert word not in text, (word, text)
    # Numbers, x, y, Fx and Fy are written as they are, none lost.
    assert sorted(_numbers_and_names(text)) == sorted(_numbers_and_names(english))


@pytest.mark.parametrize("language", LANGUAGES, indirect=True)
def test_the_fixed_line_is_translated_whole(language, pygame_display):
    manager = _manager()
    scene = open_blocks_lesson(manager, 2)
    manager.switch(scene)
    (line,) = scene.page.fixed_lines()
    assert line == f"{describe(tutorial().blocks_lesson.pages[2].fixed[0])} {i18n.translate('(fixed)')}"
    assert "Push" not in line


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def test_korean_lesson_texts_keep_a_space_after_each_sentence():
    catalog = i18n._CATALOGS["ko"]
    for page in tutorial().blocks_lesson.pages:
        text = catalog[page.text]
        # a space follows a sentence's period: never "다.단"
        assert not any(text[k] == "." and "\uac00" <= text[k + 1] <= "\ud7a3"
                       for k in range(len(text) - 1)), (page.id, text)
