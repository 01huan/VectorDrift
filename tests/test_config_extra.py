import os
import subprocess
import sys
from pathlib import Path

import pytest

from vector_drift import config

ROOT = Path(__file__).resolve().parent.parent


def test_detect_ui_scale_override(monkeypatch):
    monkeypatch.setenv("VECTOR_DRIFT_SCALE", "1.5")
    assert config._detect_ui_scale(1.0, 1920, 1080) == 1.5


def test_detect_ui_scale_ignores_a_broken_override(monkeypatch):
    # A typo in the environment must not stop the game from starting.
    monkeypatch.setenv("VECTOR_DRIFT_SCALE", "big")
    monkeypatch.setattr(config, "FULLSCREEN", True)
    with pytest.warns(RuntimeWarning):
        assert config._detect_ui_scale(1.0, 1920, 1080) == 1920 / 1280


def test_detect_ui_scale_no_screen():
    assert config._detect_ui_scale(1.0, None, None) == 1.0


def test_detect_ui_scale_fullscreen(monkeypatch):
    monkeypatch.delenv("VECTOR_DRIFT_SCALE", raising=False)
    monkeypatch.setattr(config, "FULLSCREEN", True)
    assert config._detect_ui_scale(1.0, 1920, 1080) == 1920 / 1280


def test_detect_ui_scale_windowed(monkeypatch):
    monkeypatch.delenv("VECTOR_DRIFT_SCALE", raising=False)
    monkeypatch.setattr(config, "FULLSCREEN", False)
    val = config._detect_ui_scale(2.0, 1920, 1080)
    assert val >= 1.0


def test_detect_screen_is_empty_without_a_display(monkeypatch):
    monkeypatch.setattr(config, "HEADLESS", True)
    assert config.detect_screen() == (None, None, 1.0)


def test_detect_screen_uses_the_win32_api_on_windows(monkeypatch):
    monkeypatch.setattr(config, "HEADLESS", False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(config, "_win_screen_size", lambda: (1920, 1080))
    monkeypatch.setattr(config, "_win_dpi_scale", lambda: 1.25)
    assert config.detect_screen() == (1920, 1080, 1.25)


def test_detect_screen_uses_sdl_everywhere_else(monkeypatch):
    monkeypatch.setattr(config, "HEADLESS", False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(config, "_sdl_screen_size", lambda: (1920, 1080))
    assert config.detect_screen() == (1920, 1080, 1.0)


def test_in_multiprocessing_child_is_false_in_the_main_process():
    assert config._in_multiprocessing_child() is False


def test_detect_screen_is_skipped_in_a_worker_process(monkeypatch):
    # macOS spawns the solver workers: measuring the display there would
    # start the SDL video subsystem in every worker.
    monkeypatch.setattr(config, "HEADLESS", False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(config, "_in_multiprocessing_child", lambda: True)
    monkeypatch.setattr(config, "_sdl_screen_size",
                        lambda: pytest.fail("a worker process must not open the display"))
    assert config.detect_screen() == (None, None, 1.0)


WORKER_PROBE = """
import multiprocessing as mp
import os

# The game is not headless: let the child import config like the game does.
os.environ.pop("SDL_VIDEODRIVER", None)

from vector_drift import config

# Measured while the spawned child imports its main module (spawn bootstrap),
# before the parent process is recorded.
IMPORT_STATE = (config._in_multiprocessing_child(), config.SCREEN_SIZE)


def probe(queue):
    # During the spawn bootstrap the parent process is not recorded yet.
    real_parent = mp.parent_process
    mp.parent_process = lambda: None
    try:
        detected = config._in_multiprocessing_child()
    finally:
        mp.parent_process = real_parent

    def refuse():
        raise AssertionError("a worker opened the display")

    config._sdl_screen_size = refuse
    config._win_screen_size = refuse
    queue.put((IMPORT_STATE, detected, config.detect_screen()))


if __name__ == "__main__":
    context = mp.get_context("spawn")
    queue = context.Queue()
    process = context.Process(target=probe, args=(queue,))
    process.start()
    print(queue.get(timeout=60))
    process.join(60)
"""


def test_a_spawned_worker_never_measures_the_screen(tmp_path):
    script = tmp_path / "worker_probe.py"
    script.write_text(WORKER_PROBE, encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT) + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    result = subprocess.run(
        [sys.executable, str(script)], cwd=ROOT, env=env,
        capture_output=True, text=True, timeout=120,
        stdin=subprocess.DEVNULL,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "((True, (None, None)), True, (None, None, 1.0))" in result.stdout


def test_win_screen_size_reports_the_primary_display(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    class _User32:
        @staticmethod
        def GetSystemMetrics(index):
            return {0: 1920, 1: 1080}[index]
    import ctypes
    # ctypes.windll only exists on Windows; the test fakes it everywhere else.
    monkeypatch.setattr(ctypes, "windll",
                        type("W", (), {"user32": _User32})(), raising=False)
    assert config._win_screen_size() == (1920, 1080)


def _fake_dpi_api(monkeypatch, shcore_result):
    """Replace the Win32 DPI calls and record which ones were used."""
    calls = []

    class _Shcore:
        @staticmethod
        def SetProcessDpiAwareness(level):
            calls.append(("shcore", level))
            return shcore_result

    class _User32:
        @staticmethod
        def SetProcessDPIAware():
            calls.append(("user32", None))
            return 1

    monkeypatch.setattr(sys, "platform", "win32")
    import ctypes
    monkeypatch.setattr(ctypes, "windll",
                        type("W", (), {"shcore": _Shcore, "user32": _User32})(),
                        raising=False)
    return calls


def test_set_dpi_awareness_uses_the_new_api_when_it_works(monkeypatch):
    calls = _fake_dpi_api(monkeypatch, 0)          # S_OK
    config._set_dpi_awareness()
    assert calls == [("shcore", 2)]


def test_set_dpi_awareness_falls_back_when_the_new_api_refuses(monkeypatch):
    # SetProcessDpiAwareness reports the failure in its return value and
    # never raises, so the fallback has to look at the result.
    calls = _fake_dpi_api(monkeypatch, -2147024891)  # E_ACCESSDENIED
    config._set_dpi_awareness()
    assert calls == [("shcore", 2), ("user32", None)]


def test_sdl_screen_size_uses_sdl(monkeypatch):
    import pygame
    monkeypatch.setattr(pygame.display, "get_init", lambda: True)
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: [(1920, 1080), (800, 600)])
    assert config._sdl_screen_size() == (1920, 1080)


def test_sdl_screen_size_survives_a_missing_display(monkeypatch):
    import pygame

    def _no_display():
        raise pygame.error("video system not initialized")

    monkeypatch.setattr(pygame.display, "get_init", lambda: True)
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", _no_display)
    with pytest.warns(RuntimeWarning):
        assert config._sdl_screen_size() == (None, None)


def test_sdl_screen_size_ignores_an_empty_display_list(monkeypatch):
    import pygame
    monkeypatch.setattr(pygame.display, "get_init", lambda: True)
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: [])
    assert config._sdl_screen_size() == (None, None)


def test_sdl_screen_size_ignores_a_broken_display_list(monkeypatch):
    import pygame
    monkeypatch.setattr(pygame.display, "get_init", lambda: True)
    monkeypatch.setattr(pygame.display, "get_desktop_sizes", lambda: [(0, 0)])
    assert config._sdl_screen_size() == (None, None)


def test_the_screen_size_is_measured_once():
    # One source of truth: the window and the canvas are built from the same
    # numbers, so the canvas can never be bigger than the window.
    assert config.SCREEN_SIZE == (config.SCREEN_W, config.SCREEN_H)


def test_the_layout_matches_the_measured_screen():
    # The canvas is built from the screen size, so it always fits.
    if config.SCREEN_W and config.FULLSCREEN:
        assert config.WINDOW_W <= config.SCREEN_W
        assert config.WINDOW_H <= config.SCREEN_H
