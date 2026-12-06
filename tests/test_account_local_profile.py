import json

import pytest

from vector_drift.account.local_profile_manager import LocalProfileManager
from vector_drift.account.models import PlayerProfile


def test_local_profile_manager_roundtrip(tmp_path):
    mgr = LocalProfileManager(tmp_path / "p.json")
    assert mgr.exists() is False
    assert mgr.load() is None

    p = PlayerProfile(user_id="g", money=5, display_name="Guest")
    mgr.save(p)
    assert mgr.exists() is True
    loaded = mgr.load()
    assert loaded is not None
    assert loaded.money == 5
    assert loaded.display_name == "Guest"

    mgr.save_profile(p)
    mgr.save_session(None)  # None -> no-op
    mgr.clear()
    assert mgr.exists() is False
    assert mgr.load() is None


def test_the_save_dedupe_does_not_keep_the_callers_object(tmp_path):
    path = tmp_path / "p.json"
    mgr = LocalProfileManager(path)
    profile = PlayerProfile(user_id="g", money=1)
    mgr.save(profile)
    profile.money = 99                 # the caller keeps using the same object
    mgr.save(profile)
    assert json.loads(path.read_text(encoding="utf-8"))["money"] == 99


def test_local_profile_manager_load_variants(tmp_path):
    path = tmp_path / "p.json"
    mgr = LocalProfileManager(path)

    # bad json
    path.write_text("{not json", encoding="utf-8")
    assert mgr.load() is None

    # non-dict
    path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    assert mgr.load() is None

    # canonical loader
    path.write_text(json.dumps({"money": 9}), encoding="utf-8")
    assert mgr.load().money == 9


@pytest.mark.parametrize("content", [b"{not json", b"[1, 2, 3]", b"\xff\xfe broken"])
def test_an_unreadable_save_is_kept_before_it_is_overwritten(tmp_path, content):
    path = tmp_path / "p.json"
    path.write_bytes(content)
    mgr = LocalProfileManager(path)

    assert mgr.load() is None
    assert mgr.load() is None                   # loading again adds no second copy
    copies = list(tmp_path.glob("p.json.corrupt-*"))
    assert len(copies) == 1 and copies[0].read_bytes() == content

    mgr.save(PlayerProfile(user_id="g", money=3))   # the new guest overwrites the file
    assert copies[0].read_bytes() == content


def test_a_readable_or_missing_save_leaves_no_copy(tmp_path):
    path = tmp_path / "p.json"
    mgr = LocalProfileManager(path)
    assert mgr.load() is None
    path.write_text(json.dumps({"money": 9}), encoding="utf-8")
    assert mgr.load().money == 9
    assert list(tmp_path.glob("*.corrupt-*")) == []


def test_a_failed_copy_does_not_block_the_load(tmp_path, monkeypatch):
    path = tmp_path / "p.json"
    path.write_text("{not json", encoding="utf-8")

    def refuse(self, data):
        raise OSError("read-only")
    monkeypatch.setattr(type(path), "write_bytes", refuse)
    assert LocalProfileManager(path).load() is None


def test_local_profile_manager_coerce_and_session_save(tmp_path, monkeypatch):
    from vector_drift.account import integration as integ

    def _session_to_profile(session, uid):
        return PlayerProfile(user_id=uid, money=11)

    monkeypatch.setattr(integ, "session_to_profile", _session_to_profile)

    mgr = LocalProfileManager(tmp_path / "p.json")

    # session-like object
    class S:
        money = 1
        records = {}

    mgr.save(S())
    assert mgr.load().money == 11

    # dict
    mgr2 = LocalProfileManager(tmp_path / "p2.json")
    mgr2.save({"money": 7})
    assert mgr2.load().money == 7

    # None -> no-op
    mgr3 = LocalProfileManager(tmp_path / "p3.json")
    mgr3.save(None)
    assert not (tmp_path / "p3.json").exists()


def test_delete_aliases(tmp_path):
    mgr = LocalProfileManager(tmp_path / "p.json")
    mgr.save(PlayerProfile(user_id="g", money=1))
    for method in ("delete_profile",):
        getattr(mgr, method)()
        # recreate for next
        mgr.save(PlayerProfile(user_id="g", money=1))
    mgr.clear()
    assert mgr.load() is None


def test_save_reports_local_write_error(tmp_path):
    from vector_drift.account.errors import ProfileError

    blocker = tmp_path / "not-a-directory"
    blocker.write_text("x", encoding="utf-8")
    manager = LocalProfileManager(blocker / "profile.json")

    with pytest.raises(ProfileError, match="Failed to save local profile"):
        manager.save(PlayerProfile(user_id="guest", money=1))
