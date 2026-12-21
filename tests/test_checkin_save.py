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
