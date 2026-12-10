"""Regression tests for SceneManager.draw containment (defect C-04).

A drawing error in a scene or in the toast stack must never escape to the
game loop (main.py quits the game on any exception), and a per-frame failure
must not flood the log.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from types import SimpleNamespace

import pygame
import pytest

from vector_drift.scenes import base
from vector_drift.scenes.base import SceneManager

pytestmark = pytest.mark.usefixtures("pygame_display")


class DummyAudio:
    """The smallest audio object SceneManager accepts."""

    def play(self, *args, **kwargs):
        pass

    def toggle_mute(self):
        pass

    def update(self, dt):
        pass


class RecordingToasts:
    """Stand-in for ToastStack that counts draws and can fail."""

    def __init__(self, error=None):
        self.error = error
        self.drawn = 0

    def draw(self, surface):
        self.drawn += 1
        if self.error is not None:
            raise self.error

    def update(self, dt):
        pass


class DummyScene:
    """Stand-in for Scene that counts draws and can fail."""

    def __init__(self, error=None):
        self.error = error
        self.drawn = 0

    def draw(self, surface):
        self.drawn += 1
        if self.error is not None:
            raise self.error

    def update(self, dt):
        pass

    def handle_event(self, event):
        pass


@pytest.fixture
def surface():
    return pygame.Surface((64, 64))


@pytest.fixture
def manager():
    mgr = SceneManager(DummyAudio())
    mgr.toasts = RecordingToasts()
    return mgr


def test_scene_draw_error_is_contained(manager, surface):
    manager.scene = DummyScene(error=RuntimeError("boom"))

    manager.draw(surface)  # must not raise


def test_toast_draw_error_is_contained(manager, surface):
    manager.scene = DummyScene()
    manager.toasts = RecordingToasts(error=RuntimeError("toast boom"))

    manager.draw(surface)  # must not raise


def test_toasts_still_draw_when_scene_draw_fails(manager, surface):
    manager.scene = DummyScene(error=RuntimeError("boom"))

    manager.draw(surface)

    assert manager.toasts.drawn == 1


def test_normal_scene_still_draws(manager, surface):
    scene = DummyScene()
    manager.scene = scene

    manager.draw(surface)

    assert scene.drawn == 1
    assert manager.toasts.drawn == 1


def test_repeated_draw_errors_do_not_flood_the_log(manager, surface, monkeypatch):
    calls = []
    monkeypatch.setattr(base.log, "exception", lambda *a, **k: calls.append(a))
    now = [1000.0]
    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: now[0]))
    manager.scene = DummyScene(error=RuntimeError("boom"))

    for _ in range(200):
        manager.draw(surface)

    assert len(calls) == 1              # one traceback for 200 failed frames
    assert manager.toasts.drawn == 200  # the toasts kept drawing

    now[0] += base.DRAW_ERROR_LOG_INTERVAL_S
    manager.draw(surface)
    assert len(calls) == 2              # visible again after the interval


def test_system_exit_is_not_swallowed(manager, surface):
    manager.scene = DummyScene(error=SystemExit(1))

    with pytest.raises(SystemExit):
        manager.draw(surface)


def test_keyboard_interrupt_is_not_swallowed(manager, surface):
    manager.scene = DummyScene(error=KeyboardInterrupt)

    with pytest.raises(KeyboardInterrupt):
        manager.draw(surface)
