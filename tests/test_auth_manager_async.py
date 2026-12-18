import time
from types import SimpleNamespace

import pytest

from vector_drift.account.auth_manager import AccountManager, AccountUser
from vector_drift.account.models import PlayerProfile
from vector_drift.account.errors import AuthenticationError


def _wait(am, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        am.poll()
        if not am.is_busy:
            return
        time.sleep(0.02)
    am.poll()


def _fake_user():
    return SimpleNamespace(id="u1", email="a@b.com", email_confirmed_at="2026-01-01")


def _fake_session():
    return SimpleNamespace(access_token="at", refresh_token="rt")


def _setup(am, monkeypatch, client, session_data=None):
    monkeypatch.setattr(am, "is_configured", lambda: True)
    monkeypatch.setattr("vector_drift.account.auth_manager.get_client", lambda: client)
    am.session_manager = SimpleNamespace(
        save=lambda data, unless=None: None,
        clear=lambda: None,
        load=lambda: session_data,
    )
    am.profile_manager = SimpleNamespace(
        fetch=lambda uid: PlayerProfile(user_id=uid, money=5),
        ensure_exists=lambda uid, email=None: PlayerProfile(user_id=uid, money=5, display_name=email),
        upsert=lambda profile: None,
    )


def test_sign_up_async_success(monkeypatch):
    user = _fake_user()
    sess = _fake_session()
    client = SimpleNamespace(auth=SimpleNamespace(
        sign_up=lambda creds: SimpleNamespace(user=user, session=sess),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client)
    successes = []
    am.sign_up_async("a@b.com", "pw", on_success=successes.append)
    _wait(am)
    assert am.current_user is not None
    assert am.current_user.id == "u1"
    assert am.status == "authenticated"
    assert successes and successes[0].id == "u1"


def test_sign_up_async_no_user(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace(
        sign_up=lambda creds: SimpleNamespace(user=None, session=None),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client)
    errors = []
    am.sign_up_async("a@b.com", "pw", on_error=errors.append)
    _wait(am)
    assert errors
    assert "no user returned" in str(errors[0])


def test_sign_in_async_success(monkeypatch):
    user = _fake_user()
    sess = _fake_session()
    client = SimpleNamespace(auth=SimpleNamespace(
        sign_in_with_password=lambda creds: SimpleNamespace(user=user, session=sess),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client)
    successes = []
    am.sign_in_async("a@b.com", "pw", on_success=successes.append)
    _wait(am)
    assert am.status == "authenticated"
    assert successes


def test_sign_in_async_invalid(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace(
        sign_in_with_password=lambda creds: SimpleNamespace(user=None, session=None),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client)
    errors = []
    am.sign_in_async("a@b.com", "pw", on_error=errors.append)
    _wait(am)
    assert errors


def test_sign_out_async(monkeypatch):
    user = _fake_user()
    sess = _fake_session()
    client = SimpleNamespace(auth=SimpleNamespace(sign_out=lambda: None))
    am = AccountManager()
    _setup(am, monkeypatch, client)
    am.current_user = AccountUser(id="u1", email="a@b.com", access_token="at", refresh_token="rt")
    am.status = "authenticated"
    successes = []
    am.sign_out_async(on_success=lambda: successes.append(True))
    _wait(am)
    assert successes
    assert am.current_user is None
    assert am.status == "guest"


def test_a_rejected_sign_out_still_blocks_saving_the_sdk_session(monkeypatch):
    # Logout while another request runs: the sign-out request is refused, but
    # the player is signed out locally, so a later SDK refresh must not save
    # the session back (it would auto-login the account the player just left).
    from vector_drift.account import supabase_client as sc

    am = AccountManager()
    monkeypatch.setattr(am, "is_configured", lambda: True)
    am.is_busy = True
    am.session_manager = SimpleNamespace(clear=lambda: None, load=lambda: None,
                                        save=lambda data, unless=None: None)
    errors = []
    sc.note_signed_in()
    try:
        am.sign_out_async(on_error=errors.append)
        assert errors
        assert sc._signed_out.is_set()
    finally:
        sc.note_signed_in()


def test_a_refused_sign_out_wins_over_an_in_flight_restore(monkeypatch):
    # Account screen Logout while the startup restore is still running: the
    # sign-out request is refused, but the player is signed out locally and
    # the restore that finishes later must not log them back in.
    import threading
    from vector_drift.account import supabase_client as sc

    gate = threading.Event()
    user = _fake_user()

    def get_user():
        gate.wait(5)
        return SimpleNamespace(user=user)

    client = SimpleNamespace(auth=SimpleNamespace(
        set_session=lambda a, b: None,
        get_user=get_user,
        get_session=lambda: SimpleNamespace(
            access_token="at", refresh_token="rt", user=user),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client, session_data={
        "access_token": "at", "refresh_token": "rt",
        "user_id": "u1", "email": "a@b.com",
    })
    saved, successes = [], []
    am.session_manager.save = lambda data, unless=None: saved.append(data)
    sc.note_signed_in()
    try:
        am.restore_session_async(on_success=successes.append)
        deadline = time.time() + 2
        while am.is_busy is False and time.time() < deadline:
            time.sleep(0.01)
        errors = []
        am.sign_out_async(on_error=errors.append)
        assert errors                    # refused: the restore is still running
        gate.set()
        _wait(am)
        assert am.status == "guest"
        assert am.current_user is None
        assert successes == []
        assert saved == []               # the stale restore saved nothing
    finally:
        sc.note_signed_in()


def test_restore_session_no_saved(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace())
    am = AccountManager()
    _setup(am, monkeypatch, client, session_data=None)
    errors = []
    am.restore_session_async(on_error=errors.append)
    _wait(am)
    assert errors
    assert "No saved session" in str(errors[0])


def test_restore_session_success(monkeypatch):
    user = _fake_user()
    sess = _fake_session()
    client = SimpleNamespace(auth=SimpleNamespace(
        set_session=lambda a, b: None,
        get_user=lambda: SimpleNamespace(user=user),
        refresh_session=lambda rt: SimpleNamespace(user=user, session=sess),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client, session_data={
        "access_token": "at", "refresh_token": "rt", "user_id": "u1", "email": "a@b.com",
    })
    successes = []
    am.restore_session_async(on_success=successes.append)
    _wait(am)
    assert am.status == "authenticated"
    assert successes


def test_restore_session_saves_the_tokens_the_client_holds(monkeypatch):
    # Checking the saved token can refresh it (and rotate the refresh token):
    # the rotated pair, not the stale one from the file, must be persisted.
    user = _fake_user()
    rotated = SimpleNamespace(access_token="new-at", refresh_token="new-rt", user=user)
    client = SimpleNamespace(auth=SimpleNamespace(
        set_session=lambda a, b: None,
        get_user=lambda: SimpleNamespace(user=user),
        get_session=lambda: rotated,
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client, session_data={
        "access_token": "old-at", "refresh_token": "old-rt",
        "user_id": "u1", "email": "a@b.com",
    })
    saved = []
    am.session_manager.save = lambda data, unless=None: saved.append(data)
    am.restore_session_async()
    _wait(am)
    assert am.status == "authenticated"
    assert saved and saved[-1]["access_token"] == "new-at"
    assert saved[-1]["refresh_token"] == "new-rt"


def test_restore_session_uses_the_live_tokens_before_refreshing(monkeypatch):
    # get_user may fail after set_session already rotated the refresh token:
    # refreshing with the stale token from the file would get a definitive
    # rejection and delete a perfectly valid session.
    user = _fake_user()
    live = SimpleNamespace(access_token="new-at", refresh_token="new-rt", user=user)
    refreshed = []
    client = SimpleNamespace(auth=SimpleNamespace(
        set_session=lambda a, b: None,
        get_user=lambda: (_ for _ in ()).throw(RuntimeError("network")),
        get_session=lambda: live,
        refresh_session=lambda token: refreshed.append(token),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client, session_data={
        "access_token": "old-at", "refresh_token": "old-rt",
        "user_id": "u1", "email": "a@b.com",
    })
    saved = []
    am.session_manager.save = lambda data, unless=None: saved.append(data)
    am.restore_session_async()
    _wait(am)
    assert am.status == "authenticated"
    assert refreshed == []                       # no refresh with the old token
    assert saved[-1]["access_token"] == "new-at"
    assert saved[-1]["refresh_token"] == "new-rt"


def test_sign_up_async_existing_email_with_confirmation_on(monkeypatch):
    # With email confirmation on, Supabase returns an obfuscated user with no
    # identities instead of an error for an address that already has an account.
    user = SimpleNamespace(id="u1", email="a@b.com", email_confirmed_at=None,
                           identities=[])
    client = SimpleNamespace(auth=SimpleNamespace(
        sign_up=lambda creds: SimpleNamespace(user=user, session=None),
    ))
    am = AccountManager()
    _setup(am, monkeypatch, client)
    errors = []
    am.sign_up_async("a@b.com", "pw", on_error=errors.append)
    _wait(am)
    assert errors
    assert "already registered" in str(errors[0]).lower()
    assert am.current_user is None


def test_load_profile_async_not_authenticated():
    am = AccountManager()
    errors = []
    am.load_profile_async(on_error=errors.append)
    assert errors
    assert "Not authenticated" in str(errors[0])


def test_load_profile_async_success(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace())
    am = AccountManager()
    _setup(am, monkeypatch, client)
    am.current_user = AccountUser(id="u1", email="a@b.com")
    successes = []
    am.load_profile_async(on_success=successes.append)
    _wait(am)
    assert am.profile is not None
    assert successes


def test_save_profile_async_success(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace())
    am = AccountManager()
    _setup(am, monkeypatch, client)
    successes = []
    profile = PlayerProfile(user_id="u1", money=9)
    am.save_profile_async(profile, on_success=lambda: successes.append(True))
    _wait(am)
    assert successes
    assert am.profile == profile


def test_save_profile_async_error(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace())
    am = AccountManager()
    _setup(am, monkeypatch, client)
    am.profile_manager.upsert = lambda p: (_ for _ in ()).throw(RuntimeError("boom"))
    errors = []
    profile = PlayerProfile(user_id="u1", money=9)
    am.save_profile_async(profile, on_error=errors.append)
    _wait(am)
    assert errors


def test_save_profile_async_skipped_is_not_a_success(monkeypatch):
    client = SimpleNamespace(auth=SimpleNamespace())
    am = AccountManager()
    _setup(am, monkeypatch, client)
    winning = PlayerProfile(user_id="u1", money=42)
    am.profile_manager.upsert_if_newer = lambda profile: (False, winning)
    successes, skipped = [], []
    am.save_profile_async(PlayerProfile(user_id="u1", money=9),
                          on_success=lambda: successes.append(True),
                          on_skipped=skipped.append)
    _wait(am)
    assert successes == []
    assert skipped == [winning]
    assert am.profile is winning
