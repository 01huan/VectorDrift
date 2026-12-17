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
