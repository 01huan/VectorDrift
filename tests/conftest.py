import os
import gc

import pytest

# Run headless at 1x scale (config reads these when first imported).
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")


# Capture the pristine built-in level registry at import time so every test
# starts from the same clean state regardless of prior registration/reset.
from vector_drift import data as _data_module

_BASE_LEVELS = tuple(_data_module.LEVELS)
_BASE_CUSTOM_LEVELS = {}
# The registries themselves: other modules imported them by name, so a test
# must change them in place or with monkeypatch, never rebind them.
_LEVELS_LIST = _data_module.LEVELS
_CUSTOM_LEVELS_DICT = _data_module.CUSTOM_LEVELS


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_teardown(item):
    """Fail a test that left data.LEVELS / CUSTOM_LEVELS rebound.

    Checked after every fixture (monkeypatch included) is torn down; the
    originals are put back so the tests after it are not affected.
    """
    yield
    rebound = [name for name, original in (("LEVELS", _LEVELS_LIST),
                                           ("CUSTOM_LEVELS", _CUSTOM_LEVELS_DICT))
               if getattr(_data_module, name) is not original]
    if rebound:
        _data_module.LEVELS = _LEVELS_LIST
        _data_module.CUSTOM_LEVELS = _CUSTOM_LEVELS_DICT
        pytest.fail(f"the test rebound data.{' and data.'.join(rebound)}: "
                    "use monkeypatch.setattr", pytrace=False)


@pytest.fixture(autouse=True)
def reset_custom_level_registries():
    """Keep the global custom-level registry from leaking across tests."""
    from vector_drift import data as data_module

    previous_levels = list(data_module.LEVELS)
    previous_custom = dict(data_module.CUSTOM_LEVELS)
    previous_rows = dict(data_module.COMMUNITY_ROWS)
    data_module.LEVELS[:] = list(_BASE_LEVELS)
    data_module.CUSTOM_LEVELS.clear()
    data_module.CUSTOM_LEVELS.update(_BASE_CUSTOM_LEVELS)
    data_module.COMMUNITY_ROWS.clear()

    yield

    data_module.LEVELS[:] = previous_levels
    data_module.CUSTOM_LEVELS.clear()
    data_module.CUSTOM_LEVELS.update(previous_custom)
    data_module.COMMUNITY_ROWS.clear()
    data_module.COMMUNITY_ROWS.update(previous_rows)


@pytest.fixture(autouse=True)
def guest_save_in_tmp(tmp_path, monkeypatch):
    """Keep the guest save file, and everything else under ~, out of the real home folder.

    Path.home() points at an empty folder in tmp_path, so code that builds
    ~/.vector_drift/... (main.main()'s game settings and play log) never reads
    or writes the player's real files.
    """
    from pathlib import Path

    from vector_drift.account import local_profile_manager
    monkeypatch.setattr(local_profile_manager, "_storage_path", lambda: tmp_path / "guest_profile.json")
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))


@pytest.fixture(autouse=True)
def isolate_i18n(tmp_path, monkeypatch):
    """Keep language tests independent of the machine locale and real settings.

    Tests run with a fresh English preference stored in a temp file, never
    reading or writing ~/.vector_drift/settings.json, and the module-level
    singleton is reset afterwards.  Tests that need another language patch
    i18n._preferences themselves.
    """
    from vector_drift import i18n
    settings = tmp_path / "vector_drift_settings.json"
    monkeypatch.setattr(i18n, "_settings_path", lambda: settings)
    monkeypatch.setattr(i18n, "_preferences",
                        i18n.LanguagePreferences(settings, system_locale=lambda: "en"))


@pytest.fixture(autouse=True)
def no_solver(monkeypatch, request):
    """Keep the heavy offline AI solver (PSO + process pool) out of scene tests."""
    from types import SimpleNamespace

    module_name = getattr(getattr(request, "module", None), "__name__", "")
    if "solver_lifecycle" in module_name:
        yield []
        return

    calls = []

    def fake_run(solver, level, **kwargs):
        calls.append(getattr(level, "id", None))
        return SimpleNamespace(running=True, cancel=lambda: None, error=None, result=None)

    from vector_drift.scenes import game as game_module
    monkeypatch.setattr(game_module, "run_solver_async", fake_run)
    yield calls


@pytest.fixture(scope="module")
def pygame_display():
    """pygame with a tiny display for one test module."""
    import pygame
    from vector_drift import ui
    ui._font_cache.clear()
    pygame.init()
    pygame.display.set_mode((1, 1))
    yield
    ui._font_cache.clear()
    pygame.quit()


def pytest_collection_finish(session):
    """Move everything loaded during collection out of the collector's reach.

    Modules, pygame and level data live for the whole run; freezing them keeps
    the per-test gc.collect() below from rescanning them after every test.
    """
    gc.collect()
    gc.freeze()


@pytest.fixture
def generic_smoothscale():
    """pygame's portable smoothscale: the one macOS arm64 runs with pygame 2.x.

    pygame has no NEON backend, so on Apple silicon smoothscale takes the
    GENERIC code path, which Windows and Linux (SSE) never run unless asked.
    """
    import pygame

    before = pygame.transform.get_smoothscale_backend()
    pygame.transform.set_smoothscale_backend("GENERIC")
    yield
    pygame.transform.set_smoothscale_backend(before)


@pytest.fixture(autouse=True)
def _collect_garbage_after_test():
    """Reclaim scenes/solvers promptly so background work cannot accumulate."""
    yield
    gc.collect()


@pytest.fixture(autouse=True)
def no_level_select_popups(monkeypatch):
    """The level select pops its check-in card (and chests) up by itself in the game.

    Tests that click the level select expect the level select itself, so the
    pop-ups are off unless a test turns levels.AUTO_POPUPS back on.
    """
    from vector_drift.scenes import levels
    monkeypatch.setattr(levels, "AUTO_POPUPS", False)
