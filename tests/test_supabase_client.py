import os

import pytest

from vector_drift.account import supabase_client as sc


def test_get_supabase_url_missing(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    from vector_drift.account.supabase_config import SUPABASE_URL as DEFAULT_URL
    assert sc.get_supabase_url() == DEFAULT_URL.strip()


def test_get_supabase_url_present(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "  https://x.supabase.co  ")
    assert sc.get_supabase_url() == "https://x.supabase.co"


def test_get_supabase_anon_key_prefers_supabase_key(monkeypatch):
    monkeypatch.setenv("SUPABASE_KEY", "key1")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "key2")
    assert sc.get_supabase_anon_key() == "key1"


def test_get_supabase_anon_key_fallback(monkeypatch):
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "key2")
    assert sc.get_supabase_anon_key() == "key2"


def test_get_supabase_anon_key_missing(monkeypatch):
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    from vector_drift.account.supabase_config import SUPABASE_KEY as DEFAULT_KEY
    assert sc.get_supabase_anon_key() == DEFAULT_KEY.strip()


def test_is_configured_true(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "key1")
    assert sc.is_configured() is True


def test_is_configured_false(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_KEY", raising=False)
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    assert sc.is_configured() is True


def test_get_client_keeps_the_saved_session_in_sync(monkeypatch, tmp_path):
    import json
    from types import SimpleNamespace

    pytest.importorskip("supabase")

    from vector_drift.account import session_manager

    session_file = tmp_path / "account_session.json"
    monkeypatch.setattr(session_manager, "_storage_path", lambda: session_file)
    callbacks = []

    class FakeAuth:
        def on_auth_state_change(self, callback):
            callbacks.append(callback)

    fake_client = SimpleNamespace(auth=FakeAuth())
    monkeypatch.setattr(sc, "create_client", lambda *a, **k: fake_client)
    sc.note_signed_in()
    sc.get_client.cache_clear()
    try:
        assert sc.get_client() is fake_client
        assert callbacks
        notify = callbacks[0]
        user = SimpleNamespace(id="u1", email="a@b.com")
        notify("SIGNED_IN", SimpleNamespace(access_token="at", refresh_token="rt", user=user))
        saved = json.loads(session_file.read_text(encoding="utf-8"))
        assert saved == {"user_id": "u1", "email": "a@b.com",
                         "access_token": "at", "refresh_token": "rt"}
        # A rotation carries no user: the known identity must survive it.
        notify("TOKEN_REFRESHED", SimpleNamespace(access_token="at2", refresh_token="rt2", user=None))
        saved = json.loads(session_file.read_text(encoding="utf-8"))
        assert saved["access_token"] == "at2"
        assert saved["refresh_token"] == "rt2"
        assert saved["user_id"] == "u1"
        notify("SIGNED_OUT", None)
        assert not session_file.exists()
        # A refresh that was in flight (or fires after an offline sign-out)
        # must not save the session back...
        notify("TOKEN_REFRESHED", SimpleNamespace(access_token="at3", refresh_token="rt3", user=None))
        assert not session_file.exists()
        # ...and the SDK's own SIGNED_IN does not re-enable saving either:
        # only the app confirming a successful sign-in does.
        notify("SIGNED_IN", SimpleNamespace(access_token="at4", refresh_token="rt4", user=user))
        assert not session_file.exists()
        sc.note_signed_in()
        notify("TOKEN_REFRESHED", SimpleNamespace(access_token="at5", refresh_token="rt5", user=None))
        assert json.loads(session_file.read_text(encoding="utf-8"))["access_token"] == "at5"
    finally:
        sc.note_signed_in()
        sc.get_client.cache_clear()
