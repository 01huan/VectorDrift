"""The cloud SDKs (supabase, python-dotenv) are optional: guest mode runs without them.

The imports are blocked with a meta_path finder and the account modules built
on them are re-imported from scratch, so the check is real even on a machine
where supabase is installed (the normal test environment).
"""

import importlib
import sys
from contextlib import contextmanager
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.menu import MenuScene

CLOUD_ROOTS = ("supabase", "dotenv")
ACCOUNT_PACKAGE = "vector_drift.account"
HIDDEN_PREFIXES = CLOUD_ROOTS + (ACCOUNT_PACKAGE,)


class _BlockCloudImports:
    """A meta_path finder that makes the optional cloud SDKs unimportable."""

    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] in CLOUD_ROOTS:
            raise ImportError(f"{fullname} is blocked by the optional-dependency test")
        return None


def _hidden(name):
    return any(name == prefix or name.startswith(prefix + ".")
               for prefix in HIDDEN_PREFIXES)


@contextmanager
def cloud_sdks_blocked():
    """Hide supabase/dotenv and the account modules built on them.

    Everything imported during the block is discarded afterwards and the
    original modules are restored, so the rest of the test session is
    unaffected.
    """
    saved = {name: module for name, module in sys.modules.items() if _hidden(name)}
    for name in saved:
        del sys.modules[name]
    finder = _BlockCloudImports()
    sys.meta_path.insert(0, finder)
    try:
        yield
    finally:
        sys.meta_path.remove(finder)
        for name in [name for name in sys.modules if _hidden(name)]:
            del sys.modules[name]
        sys.modules.update(saved)
        if ACCOUNT_PACKAGE in saved:
            # Re-importing the package replaced the attribute on its parent.
            import vector_drift
            vector_drift.account = saved[ACCOUNT_PACKAGE]


def _isolate_local_storage(monkeypatch, tmp_path):
    """Keep the re-imported account modules out of the real home folder."""
    from vector_drift.account import local_profile_manager, session_manager

    monkeypatch.setattr(local_profile_manager, "_storage_path",
                        lambda: tmp_path / "guest_profile.json")
    monkeypatch.setattr(session_manager, "_storage_path",
                        lambda: tmp_path / "account_session.json")


def test_import_account_without_cloud_sdks():
    with cloud_sdks_blocked():
        account = importlib.import_module("vector_drift.account")
        assert account.AccountManager is not None
        assert account.LocalProfileManager is not None


def test_account_manager_is_guest_without_cloud_sdks(monkeypatch, tmp_path):
    with cloud_sdks_blocked():
        _isolate_local_storage(monkeypatch, tmp_path)
        from vector_drift.account import supabase_client
        from vector_drift.account.auth_manager import AccountManager

        assert supabase_client.cloud_support_available() is False
        assert AccountManager().is_configured() is False
        with pytest.raises(RuntimeError):
            supabase_client.get_client()


def test_menu_scene_starts_without_cloud_sdks(pygame_display, monkeypatch, tmp_path):
    with cloud_sdks_blocked():
        _isolate_local_storage(monkeypatch, tmp_path)
        from vector_drift.account.auth_manager import AccountManager

        audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None)
        manager = SceneManager(audio, account_manager=AccountManager())
        scene = MenuScene(manager)
        manager.switch(scene)
        surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
        scene.update(1 / 60)
        scene.draw(surface)
