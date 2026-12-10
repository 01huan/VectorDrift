"""The game screen says which section of a multi-section level is in play."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import i18n
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _scene(level_id):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _texts(scene, monkeypatch):
    drawn = []
    real = game_module.draw_text

    def spy(surface, text, *a, **k):
        drawn.append(str(text))
        return real(surface, text, *a, **k)

    monkeypatch.setattr(game_module, "draw_text", spy)
    scene.draw(pygame.Surface((1280, 720)))
    return drawn


def test_a_multi_section_level_shows_its_section(monkeypatch):
    scene = _scene(9)
    assert scene.section_total == 2
    assert "Section 1 / 2" in _texts(scene, monkeypatch)


def test_the_label_follows_the_section(monkeypatch):
    scene = _scene(9)
    scene.section_index = 1
    assert "Section 2 / 2" in _texts(scene, monkeypatch)


def test_a_one_screen_level_shows_no_section(monkeypatch):
    scene = _scene(1)
    assert not any(text.startswith("Section") for text in _texts(scene, monkeypatch))


@pytest.mark.parametrize("language, expected", [
    ("zh-TW", "區段 2 / 3"), ("ja", "セクション 2 / 3"), ("ko", "구역 2 / 3")])
def test_the_label_is_translated(language, expected):
    assert i18n.set_language(language)
    assert str(i18n.translate("Section 2 / 3")) == expected
