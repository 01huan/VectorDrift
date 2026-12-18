import pytest

from vector_drift.account.errors import AccountError
from vector_drift.account.session_manager import SessionManager, _storage_path


def test_session_manager_roundtrip(tmp_path):
    path = tmp_path / "session.json"
    sm = SessionManager(path)
    assert sm.load() is None
    sm.save({"refresh_token": "abc"})
    assert path.exists()
    assert sm.load() == {"refresh_token": "abc"}
    sm.clear()
    assert not path.exists()
    assert sm.load() is None


def test_merge_keeps_the_other_fields_and_ignores_none(tmp_path):
    path = tmp_path / "session.json"
    sm = SessionManager(path)
    sm.save({"user_id": "u1", "email": "a@b.com",
             "access_token": "at", "refresh_token": "rt"})
    sm.merge(access_token="at2", refresh_token="rt2", user_id=None, email=None)
    assert sm.load() == {"user_id": "u1", "email": "a@b.com",
                         "access_token": "at2", "refresh_token": "rt2"}


def test_merge_starts_from_nothing_when_no_session_exists(tmp_path):
    path = tmp_path / "session.json"
    SessionManager(path).merge(access_token="at", refresh_token="rt", user_id=None)
    assert SessionManager(path).load() == {"access_token": "at", "refresh_token": "rt"}


def test_merge_with_nothing_to_change_writes_nothing(tmp_path):
    path = tmp_path / "session.json"
    SessionManager(path).merge(user_id=None, email=None)
    assert not path.exists()


def test_merge_can_refuse_under_the_lock(tmp_path):
    # A sign-out must win over a refresh that was already in flight.
    path = tmp_path / "session.json"
    sm = SessionManager(path)
    sm.merge(access_token="at", refresh_token="rt")
    sm.merge(unless=lambda: True, access_token="at2", refresh_token="rt2")
    assert sm.load() == {"access_token": "at", "refresh_token": "rt"}


def test_session_manager_bad_json(tmp_path):
    path = tmp_path / "session.json"
    path.write_text("{bad", encoding="utf-8")
    sm = SessionManager(path)
    assert sm.load() is None


def test_session_manager_non_utf8_file(tmp_path):
    path = tmp_path / "session.json"
    path.write_bytes(b'{"access_token": "\xff\xfe"}')
    assert SessionManager(path).load() is None


def test_session_manager_ignores_json_that_is_not_an_object(tmp_path):
    path = tmp_path / "session.json"
    for text in ("[1, 2]", '"token"', "42", "null"):
        path.write_text(text, encoding="utf-8")
        assert SessionManager(path).load() is None


def test_session_manager_save_error_raises(tmp_path):
    # The parent is a file, so creating the folder must fail.
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    sm = SessionManager(blocker / "session.json")
    with pytest.raises(AccountError, match="Failed to save session"):
        sm.save({"a": 1})


def test_storage_path_default():
    p = _storage_path()
    assert p.name == "account_session.json"
