"""The check-in and chest fields in the saved profile (cloud and guest)."""

import json

from vector_drift.account.integration import (_apply_profile_stats, apply_profile_to_session,
                                              session_to_profile)
from vector_drift.account.models import PlayerProfile
from vector_drift.scenes.base import Session

CHEST_KEYS = ("chest_shards", "chests_ready", "checkin_days", "shards_rewarded_level",
              "chests_opened")


def _session_with_chests():
    session = Session()
    session.chest_shards = 7
    session.chests_ready = 2
    session.checkin_days = {
        "2026-12-20": {"kind": "coins", "amount": 15},
        "2026-12-21": {"kind": "abilities", "amount": 2,
                       "abilities": ["ability_boost", "ability_blink"]},
    }
    session.shards_rewarded_level = 4
    session.chests_opened = 5
    return session


def _through_json(profile):
    """The profile as it comes back from the save file or the cloud."""
    return PlayerProfile.from_row(json.loads(json.dumps(profile.to_row())), profile.user_id)


def _assert_same_chests(loaded, original):
    for name in CHEST_KEYS:
        assert getattr(loaded, name) == getattr(original, name), name


# --- cloud profile ----------------------------------------------------------------
def test_chest_fields_survive_a_cloud_save_and_load():
    original = _session_with_chests()
    loaded = Session()
    apply_profile_to_session(loaded, _through_json(session_to_profile(original, "u")), "u")
    _assert_same_chests(loaded, original)


def test_chest_fields_are_written_into_the_stats():
    stats = session_to_profile(_session_with_chests(), "u").stats
    assert stats["chest_shards"] == 7
    assert stats["chests_ready"] == 2
    assert stats["shards_rewarded_level"] == 4
    assert stats["chests_opened"] == 5
    assert set(stats["checkin_days"]) == {"2026-12-20", "2026-12-21"}


def test_saved_days_are_a_copy():
    session = _session_with_chests()
    stats = session_to_profile(session, "u").stats
    stats["checkin_days"]["2026-12-20"]["amount"] = 999
    assert session.checkin_days["2026-12-20"]["amount"] == 15


def test_the_chest_keys_do_not_stay_in_session_stats():
    loaded = Session()
    apply_profile_to_session(loaded, _through_json(session_to_profile(_session_with_chests(), "u")),
                             "u")
    for key in CHEST_KEYS:
        assert key not in loaded.stats


def test_applying_a_profile_replaces_the_session_values():
    session = _session_with_chests()
    _apply_profile_stats(session, {"chest_shards": 1, "chests_ready": 0, "checkin_days": {},
                                   "shards_rewarded_level": 2, "chests_opened": 0})
    assert (session.chest_shards, session.chests_ready, session.checkin_days,
            session.shards_rewarded_level, session.chests_opened) == (1, 0, {}, 2, 0)


def test_an_old_profile_without_the_keys_loads_the_defaults():
    session = _session_with_chests()
    _apply_profile_stats(session, {"clear_rewarded_levels": [1]})
    assert session.chest_shards == 0
    assert session.chests_ready == 0
    assert session.checkin_days == {}
    assert session.chests_opened == 0


# --- guest save -------------------------------------------------------------------
def test_chest_fields_survive_a_guest_save_and_load():
    from vector_drift.account.integration import (load_guest_profile_into_session,
                                                  save_guest_profile)
    original = _session_with_chests()
    save_guest_profile(original)
    loaded = Session()
    assert load_guest_profile_into_session(loaded) is True
    _assert_same_chests(loaded, original)


def test_guest_profile_carries_the_chest_fields():
    from vector_drift.account.integration import session_to_guest_profile
    stats = session_to_guest_profile(_session_with_chests()).stats
    for key in CHEST_KEYS:
        assert key in stats


def test_deleting_local_data_resets_the_chest_fields():
    from vector_drift.account.integration import reset_session_to_guest
    session = _session_with_chests()
    reset_session_to_guest(session)
    assert session.chest_shards == 0
    assert session.chests_ready == 0
    assert session.checkin_days == {}
    assert session.shards_rewarded_level == 1
    assert session.chests_opened == 0


# --- comparing the local and the cloud copy ----------------------------------------
def _profile(**stats):
    return PlayerProfile(user_id="u", stats=stats)


def test_a_profile_without_the_keys_equals_one_with_the_defaults():
    from vector_drift.account.integration import profiles_equal
    defaults = {"chest_shards": 0, "chests_ready": 0, "checkin_days": {},
                "shards_rewarded_level": 1, "chests_opened": 0}
    assert profiles_equal(_profile(), _profile(**defaults))


def test_a_saved_and_reloaded_profile_equals_the_original():
    from vector_drift.account.integration import profiles_equal
    profile = session_to_profile(_session_with_chests(), "u")
    assert profiles_equal(profile, _through_json(profile))


def test_different_chest_progress_is_a_difference():
    from vector_drift.account.integration import profiles_equal
    base = session_to_profile(_session_with_chests(), "u")
    for name, value in (("chest_shards", 8), ("chests_ready", 3), ("shards_rewarded_level", 5),
                        ("chests_opened", 6)):
        session = _session_with_chests()
        setattr(session, name, value)
        assert not profiles_equal(base, session_to_profile(session, "u")), name
        assert not profiles_equal(base, session_to_profile(session, "u"),
                                  include_preferences=True), name


def test_a_check_in_is_a_difference():
    from vector_drift.account.integration import profiles_equal
    base = session_to_profile(_session_with_chests(), "u")
    session = _session_with_chests()
    session.checkin_days["2026-12-22"] = {"kind": "xp", "amount": 50}
    assert not profiles_equal(base, session_to_profile(session, "u"))


def test_the_chosen_copy_replaces_the_chest_fields(monkeypatch):
    """Use Local / Use Cloud: the newer (chosen) copy wins whole, nothing is merged."""
    from vector_drift.account import integration
    local = _session_with_chests()
    integration.save_guest_profile(local)
    cloud_session = Session()
    cloud_session.chest_shards = 2
    cloud_session.checkin_days = {"2026-12-01": {"kind": "coins", "amount": 10}}
    cloud = session_to_profile(cloud_session, "u")
    cloud.updated_at = "2099-01-01T00:00:00+00:00"
    target = Session()
    integration.apply_best_profile(target, cloud, "u")
    assert target.chest_shards == 2
    assert target.chests_ready == 0
    assert target.checkin_days == {"2026-12-01": {"kind": "coins", "amount": 10}}


# --- damaged saves ---------------------------------------------------------------------
import pytest  # noqa: E402


@pytest.mark.parametrize("bad", [-3, "7", 2.5, True, None, [1], {"a": 1}])
def test_broken_counts_load_as_the_defaults(bad):
    session = _session_with_chests()
    _apply_profile_stats(session, {"chest_shards": bad, "chests_ready": bad,
                                   "shards_rewarded_level": bad, "chests_opened": bad})
    assert session.chest_shards == 0
    assert session.chests_ready == 0
    assert session.shards_rewarded_level == 1
    assert session.chests_opened == 0


def test_rewarded_level_below_one_is_one():
    session = Session()
    _apply_profile_stats(session, {"shards_rewarded_level": 0})
    assert session.shards_rewarded_level == 1


def test_a_huge_chest_count_is_capped():
    from vector_drift.account.integration import MAX_SAVED_CHESTS
    session = Session()
    _apply_profile_stats(session, {"chests_ready": 10 ** 18})
    assert session.chests_ready == MAX_SAVED_CHESTS


@pytest.mark.parametrize("bad", ["2026-12-21", ["2026-12-21"], 5, None])
def test_check_in_days_that_are_not_a_mapping_load_as_none(bad):
    session = _session_with_chests()
    _apply_profile_stats(session, {"checkin_days": bad})
    assert session.checkin_days == {}


def test_broken_check_in_entries_are_cleaned():
    session = Session()
    _apply_profile_stats(session, {"checkin_days": {
        "2026-12-20": {"kind": "coins", "amount": 20},
        "2026-12-21": "coins",                                  # broken reward: the day stays
        "2026-12-22": {"kind": "gems", "amount": 5},            # unknown kind
        "2026-12-23": {"kind": "xp", "amount": -50},            # negative amount
        "2026-12-24": {"kind": "abilities", "amount": 2, "abilities": ["ability_boost", 7]},
        "not a day": {"kind": "coins", "amount": 10},
        "2026-02-30": {"kind": "coins", "amount": 10},
        5: {"kind": "coins", "amount": 10},
    }})
    assert session.checkin_days == {
        "2026-12-20": {"kind": "coins", "amount": 20},
        "2026-12-21": {},
        "2026-12-22": {},
        "2026-12-23": {},
        "2026-12-24": {"kind": "abilities", "amount": 2, "abilities": ["ability_boost"]},
    }


def test_a_damaged_profile_still_compares():
    from vector_drift.account.integration import profiles_equal
    assert profiles_equal(_profile(chest_shards="x", checkin_days=[1]), _profile())
