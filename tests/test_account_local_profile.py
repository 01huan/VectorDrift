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


def test_saving_unchanged_content_keeps_the_saved_timestamp(tmp_path):
    from vector_drift.account import local_profile_manager as lpm

    path = tmp_path / "p.json"
    first = PlayerProfile(user_id="guest", money=5,
                          updated_at="2024-01-01T00:00:00+00:00")
    LocalProfileManager(path).save(first)

    # A new process: the in-memory dedupe cache is empty, only the file remains.
    lpm._last_written.clear()
    again = PlayerProfile(user_id="guest", money=5,
                          updated_at="2025-06-01T00:00:00+00:00")
    LocalProfileManager(path).save(again)

    row = json.loads(path.read_text(encoding="utf-8"))
    assert row["money"] == 5
    # The timestamp is not content: rewriting it would make unchanged local
    # data look newer than a newer cloud profile.
    assert row["updated_at"] == "2024-01-01T00:00:00+00:00"


def test_saving_changed_content_writes_the_new_timestamp(tmp_path):
    from vector_drift.account import local_profile_manager as lpm

    path = tmp_path / "p.json"
    LocalProfileManager(path).save(PlayerProfile(
        user_id="guest", money=5, updated_at="2024-01-01T00:00:00+00:00"))

    lpm._last_written.clear()
    LocalProfileManager(path).save(PlayerProfile(
        user_id="guest", money=6, updated_at="2025-06-01T00:00:00+00:00"))

    row = json.loads(path.read_text(encoding="utf-8"))
    assert row["money"] == 6
    assert row["updated_at"] == "2025-06-01T00:00:00+00:00"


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


def test_an_unreadable_save_is_quarantined_before_it_is_overwritten(tmp_path, monkeypatch):
    path = tmp_path / "p.json"
    content = b'{"money": 7}'
    path.write_bytes(content)

    def deny(self, *args, **kwargs):
        raise PermissionError("denied")
    monkeypatch.setattr(type(path), "read_text", deny)

    mgr = LocalProfileManager(path)
    assert mgr.load() is None
    assert mgr.load() is None                   # loading again adds no second copy
    copies = list(tmp_path.glob("p.json.unreadable-*"))
    assert len(copies) == 1 and copies[0].read_bytes() == content

    # the player can still save, and the unreadable data survives
    mgr.save(PlayerProfile(user_id="g", money=3))
    assert json.loads(path.read_bytes())["money"] == 3
    assert copies[0].read_bytes() == content


def test_a_missing_save_starts_a_new_profile(tmp_path):
    path = tmp_path / "p.json"
    mgr = LocalProfileManager(path)
    assert mgr.load() is None
    assert list(tmp_path.glob("p.json.unreadable-*")) == []
    mgr.save(PlayerProfile(user_id="g", money=2))
    assert mgr.load().money == 2


def test_a_readable_save_roundtrips_without_quarantine(tmp_path):
    path = tmp_path / "p.json"
    mgr = LocalProfileManager(path)
    mgr.save(PlayerProfile(user_id="g", money=4))
    assert mgr.load().money == 4
    assert list(tmp_path.glob("p.json.unreadable-*")) == []


def test_save_refuses_to_overwrite_when_the_unreadable_copy_cannot_be_kept(tmp_path, monkeypatch):
    from vector_drift.account.errors import ProfileError

    path = tmp_path / "p.json"
    content = b'{"money": 7}'
    path.write_bytes(content)

    def deny(self, *args, **kwargs):
        raise PermissionError("denied")
    monkeypatch.setattr(type(path), "read_text", deny)
    monkeypatch.setattr(type(path), "read_bytes", deny)
    monkeypatch.setattr(type(path), "rename", deny)

    mgr = LocalProfileManager(path)
    assert mgr.load() is None
    with pytest.raises(ProfileError, match="Refusing to overwrite"):
        mgr.save(PlayerProfile(user_id="g", money=3))
    with open(path, "rb") as handle:            # the only copy is untouched
        assert handle.read() == content


def test_a_save_that_becomes_readable_is_not_quarantined(tmp_path, monkeypatch):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"money": 7}), encoding="utf-8")

    real = {name: getattr(type(path), name)
            for name in ("read_text", "read_bytes", "rename")}
    state = {"denied": True}

    def make(name):
        def method(self, *args, **kwargs):
            if state["denied"]:
                raise PermissionError("denied")
            return real[name](self, *args, **kwargs)
        return method

    for name in real:
        monkeypatch.setattr(type(path), name, make(name))

    mgr = LocalProfileManager(path)
    assert mgr.load() is None                   # unreadable, nothing to keep
    assert list(tmp_path.glob("p.json.unreadable-*")) == []

    state["denied"] = False
    assert mgr.load().money == 7                # readable again
    mgr.save(PlayerProfile(user_id="g", money=8))
    assert list(tmp_path.glob("p.json.unreadable-*")) == []
    assert json.loads(path.read_text(encoding="utf-8"))["money"] == 8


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
