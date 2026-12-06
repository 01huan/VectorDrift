from types import SimpleNamespace

from vector_drift.account.integration import (
    apply_profile_to_session,
    session_to_profile,
    reset_session_to_guest,
    apply_guest_profile_to_session,
    session_to_guest_profile,
    load_guest_profile_into_session,
    save_guest_profile,
    clear_guest_profile,
)
from vector_drift.account.models import PlayerProfile
from vector_drift.money import Money


def _session():
    return SimpleNamespace(
        money=Money(0),
        owned_ships={"ship01"},
        purchased_items=set(),
        records={},
        collected_money_pickups=set(),
        stats={},
        display_name=None,
        user_id=None,
        email=None,
        auth_status="guest",
        profile_loaded=False,
        sync_status="idle",
        last_sync_error=None,
        fx_text="x",
        fy_text="y",
        random_seed=1,
        level_id=2,
        ship_id="ship02",
        hint_answer_confirmed=True,
    )


def test_session_to_profile_and_apply_roundtrip():
    s = _session()
    s.money = Money(10)
    s.owned_ships = {"ship01", "ship02"}
    s.records = {1: 5.0}
    # Level 1's clear already gave its XP: the load has nothing to backfill.
    s.xp_total, s.fixed_clear_counts, s.xp_achievements, s.xp_rewarded_level = 100, {1: 1}, set(), 2
    s.collected_money_pickups = {(1, (1.0, 2.0))}
    s.stats = {"k": "v"}
    s.display_name = "Bob"

    profile = session_to_profile(s, "u9")
    assert profile.user_id == "u9"
    assert profile.money == 10
    assert profile.records == {1: 5.0}

    s2 = _session()
    apply_profile_to_session(s2, profile, "u9", "bob@example.com")
    assert s2.money.amount == 10
    assert s2.owned_ships == {"ship01", "ship02"}
    assert s2.records == {1: 5.0}
    assert s2.collected_money_pickups == {(1, (1.0, 2.0))}
    assert s2.display_name == "Bob"
    assert s2.user_id == "u9"
    assert s2.email == "bob@example.com"
    assert s2.auth_status == "authenticated"
    assert s2.profile_loaded is True
    assert s2.sync_status == "idle"
    assert s2.last_sync_error is None


def test_reset_session_to_guest():
    s = _session()
    s.money = Money(10)
    s.auth_status = "authenticated"
    reset_session_to_guest(s)
    assert s.money.amount == 0
    assert s.owned_ships == {"ship01"}
    assert s.purchased_items == set()
    assert s.records == {}
    assert s.collected_money_pickups == set()
    assert s.stats == {}
    assert s.user_id is None
    assert s.email is None
    assert s.display_name is None
    assert s.auth_status == "guest"
    assert s.profile_loaded is False
    assert s.sync_status == "idle"
    assert s.last_sync_error is None
    assert s.fx_text == ""
    assert s.fy_text == ""
    assert s.random_seed is None
    assert s.level_id == 1
    assert s.ship_id is None
    assert s.hint_answer_confirmed is False


def test_guest_profile_helpers_with_tmp_path(tmp_path, monkeypatch):
    from vector_drift.account import local_profile_manager as lpm

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")

    s = _session()
    s.money = Money(7)
    save_guest_profile(s)
    assert (tmp_path / "guest.json").exists()

    s2 = _session()
    assert load_guest_profile_into_session(s2) is True
    assert s2.money.amount == 7

    # apply guest profile (no auth)
    p = PlayerProfile(user_id="guest", money=3)
    s3 = _session()
    apply_guest_profile_to_session(s3, p)
    assert s3.money.amount == 3
    assert s3.auth_status == "guest"
    assert s3.profile_loaded is False

    assert session_to_guest_profile(s3).user_id == "guest"

    clear_guest_profile(s3)
    assert not (tmp_path / "guest.json").exists()


def test_save_progress_writes_local_and_syncs_when_authenticated(tmp_path, monkeypatch):
    from vector_drift.account import local_profile_manager as lpm
    from vector_drift.account.integration import save_progress

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    session = _session()
    session.money = Money(21)
    uploads = []
    account = SimpleNamespace(
        current_user=SimpleNamespace(id="user-1"),
        is_authenticated=lambda: True,
        save_profile_async=lambda profile, **_kwargs: uploads.append(profile),
    )

    save_progress(account, session)

    local = lpm.LocalProfileManager().load()
    assert local is not None
    assert local.money == 21
    assert len(uploads) == 1
    assert uploads[0].user_id == "user-1"
    assert uploads[0].money == 21


def test_save_progress_writes_guest_local_profile(tmp_path, monkeypatch):
    from vector_drift.account import local_profile_manager as lpm
    from vector_drift.account.integration import save_progress

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    session = _session()
    session.money = Money(8)

    save_progress(None, session)

    local = lpm.LocalProfileManager().load()
    assert local is not None
    assert local.user_id == "guest"
    assert local.money == 8
    assert session.sync_status == "idle"


# --- saves from before the story was removed ------------------------------------
OLD_STATS = {"reason": "TIME UP", "story_seen": ["intro", "level1.intro", "level1.win"],
             "clear_rewarded_levels": [1]}


def test_an_old_cloud_profile_with_story_seen_still_loads():
    profile = PlayerProfile(user_id="u1", money=5, stats=dict(OLD_STATS))
    s = _session()
    apply_profile_to_session(s, profile, "u1")
    assert s.money.amount == 5
    assert s.clear_rewarded_levels == {1}
    assert s.stats == {"reason": "TIME UP"}             # story_seen dropped, not kept as a stat
    assert not hasattr(s, "story_seen")


def test_an_old_guest_save_with_story_seen_still_loads(tmp_path, monkeypatch):
    from vector_drift.account import local_profile_manager as lpm

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    lpm.LocalProfileManager().save(PlayerProfile(user_id="guest", money=4, stats=dict(OLD_STATS)))

    s = _session()
    assert load_guest_profile_into_session(s) is True
    assert s.money.amount == 4
    assert "story_seen" not in s.stats


def test_new_saves_no_longer_write_story_seen():
    s = _session()
    s.story_seen = {"intro"}                            # even if something still sets it
    assert "story_seen" not in session_to_profile(s, "u1").stats


def test_another_players_profile_does_not_inherit_ability_charges():
    s = _session()
    s.user_id = "alice"
    s.ability_charges = {"ability_boost": 3}
    apply_profile_to_session(s, PlayerProfile(user_id="bob"), "bob")
    assert s.ability_charges == {}


def test_same_user_round_trip_keeps_ability_charges():
    s = _session()
    s.user_id = "alice"
    s.ability_charges = {"ability_boost": 3}
    apply_profile_to_session(s, PlayerProfile(user_id="alice"), "alice")
    assert s.ability_charges.get("ability_boost") == 3


def test_applying_another_profile_drops_stale_custom_levels():
    from vector_drift import data
    from vector_drift.data import LevelSpec

    old = LevelSpec(id=7777, name="old", start=(0.0, 0.0), target_center=(1.0, 0.0),
                    target_radius=0.5, ship_id="ship01")
    data.register_custom_level(old)
    s = _session()
    s.custom_levels = [old]
    s.custom_level_ids = {old.id}

    apply_profile_to_session(s, PlayerProfile(user_id="bob"), "bob")

    assert s.custom_levels == []
    assert old.id not in data.CUSTOM_LEVELS        # no longer reachable by id
