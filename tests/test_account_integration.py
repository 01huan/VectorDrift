import json
from types import SimpleNamespace

import pytest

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
        blocks=[{"kind": "push", "options": {}, "params": {"fx": 5, "fy": 0}}],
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


def test_session_to_profile_keeps_the_newest_replays_up_to_the_limit():
    from vector_drift.replay import MAX_REPLAYS

    s = _session()
    s.replays = [{"created_at": float(i)} for i in range(MAX_REPLAYS + 4)]
    profile = session_to_profile(s, "u1")
    assert len(profile.replays) == MAX_REPLAYS
    assert profile.replays[0]["created_at"] == 4.0
    assert profile.replays[-1]["created_at"] == float(MAX_REPLAYS + 3)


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
    assert s.blocks == []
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


# --- startup restore: the local mirror vs. the cloud profile ---------------------

def _seed_local_mirror(session, updated_at):
    """Write the local guest save the way the game does, then backdate it."""
    from vector_drift.account import local_profile_manager as lpm

    session.language = "en"
    save_guest_profile(session)
    path = lpm.LocalProfileManager().path
    _backdate_mirror(path, updated_at)
    return path


def _backdate_mirror(path, updated_at):
    from vector_drift.account import local_profile_manager as lpm

    row = json.loads(path.read_text(encoding="utf-8"))
    row["updated_at"] = updated_at
    path.write_text(json.dumps(row), encoding="utf-8")
    lpm._last_written.clear()       # a new process: only the file on disk remains


def _rewrite_mirror(path, change):
    row = json.loads(path.read_text(encoding="utf-8"))
    change(row)
    path.write_text(json.dumps(row), encoding="utf-8")


def _account(uploads, user_id="userB"):
    return SimpleNamespace(
        current_user=SimpleNamespace(id=user_id, email=f"{user_id}@example.com"),
        is_authenticated=lambda: True,
        is_busy=False,
        save_profile_async=lambda profile, **_kwargs: uploads.append(profile),
    )


def _restore_like_main(session, cloud, account):
    """The merge main.py's _on_restored does once the session is restored."""
    from vector_drift.account.integration import apply_best_profile, save_progress

    # 先將目前未登入賺的進度寫入本地，避免登入後被雲端舊資料覆蓋。
    save_guest_profile(session)
    chosen = apply_best_profile(
        session, cloud, account.current_user.id, account.current_user.email)
    # 雲端較新：把套用後的進度寫回本地。
    if chosen is cloud:
        save_guest_profile(session)
    # 本地較新且雲端已有資料時，把本地推回雲端，讓兩端收斂。
    if chosen is not None and chosen is not cloud and cloud is not None:
        save_progress(account, session)
    return chosen


def test_startup_restore_applies_a_newer_cloud_profile(tmp_path):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    _seed_local_mirror(guest, "2024-01-01T00:00:00+00:00")

    # A new game start loads the mirror into the session.
    startup = _session()
    assert load_guest_profile_into_session(startup) is True
    assert startup.money.amount == 100

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud                    # the newer cloud copy wins
    assert startup.money.amount == 999
    assert uploads == []                      # the stale local copy is not pushed
    assert lpm.LocalProfileManager().load().money == 999   # cloud mirrored back


def test_startup_restore_still_pushes_newer_local_progress(tmp_path):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    _seed_local_mirror(guest, "2024-01-01T00:00:00+00:00")

    startup = _session()
    assert load_guest_profile_into_session(startup) is True
    startup.money = Money(150)                 # earned as a guest after the save

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is not cloud
    assert startup.money.amount == 150
    assert [p.money for p in uploads] == [150]  # genuine new progress converges up


def test_startup_restore_equal_timestamps_keep_local_trusted(tmp_path):
    from vector_drift.account import integration as integ

    integ._last_uploaded_profiles.clear()
    stamp = "2024-06-01T00:00:00+00:00"
    guest = _session()
    guest.money = Money(100)
    _seed_local_mirror(guest, stamp)

    startup = _session()
    assert load_guest_profile_into_session(startup) is True

    cloud = PlayerProfile(user_id="userB", money=999, updated_at=stamp)
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is not cloud                # documented: local is trusted on ties
    assert startup.money.amount == 100
    assert [p.money for p in uploads] == [100]


def test_startup_restore_keeps_cloud_over_a_legacy_mirror(tmp_path):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    guest.records = {1: 5.0}
    path = _seed_local_mirror(guest, "2024-01-01T00:00:00+00:00")

    def make_legacy(row):
        stats = row["stats"]
        stats.pop("language", None)
        for key in ("xp_total", "fixed_clear_counts",
                    "xp_achievements", "xp_rewarded_level"):
            stats.pop(key, None)             # an old save, XP gets backfilled
        stats["story_seen"] = ["intro"]
        row["launch_records"] = row.pop("replays", [])
        row["records"] = {key: int(value) for key, value in row["records"].items()}
    _rewrite_mirror(path, make_legacy)

    startup = _session()
    assert load_guest_profile_into_session(startup) is True

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud
    assert startup.money.amount == 999
    assert uploads == []
    assert lpm.LocalProfileManager().load().money == 999


def test_startup_restore_keeps_cloud_over_a_mirror_missing_only_language(tmp_path):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    path = _seed_local_mirror(guest, "2024-01-01T00:00:00+00:00")
    _rewrite_mirror(path, lambda row: row["stats"].pop("language", None))

    startup = _session()
    assert load_guest_profile_into_session(startup) is True

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud
    assert startup.money.amount == 999
    assert uploads == []
    assert lpm.LocalProfileManager().load().money == 999


def test_startup_restore_keeps_cloud_over_a_corrupt_mirror(tmp_path):
    from vector_drift.account import integration as integ

    integ._last_uploaded_profiles.clear()
    path = tmp_path / "guest_profile.json"
    path.write_text("{not json", encoding="utf-8")

    startup = _session()
    assert load_guest_profile_into_session(startup) is False

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud
    assert startup.money.amount == 999
    assert uploads == []                     # the empty session never clobbers cloud


def test_startup_restore_without_a_mirror_keeps_the_cloud_profile(tmp_path):
    from vector_drift.account import integration as integ

    integ._last_uploaded_profiles.clear()
    startup = _session()
    assert load_guest_profile_into_session(startup) is False

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud
    assert startup.money.amount == 999
    assert uploads == []                     # a fresh install never pushes 0 to cloud


def test_startup_restore_a_legacy_mirror_still_wins_when_newer(tmp_path):
    from vector_drift.account import integration as integ

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    path = _seed_local_mirror(guest, "2024-06-01T00:00:00+00:00")
    _rewrite_mirror(path, lambda row: row["stats"].pop("language", None))

    startup = _session()
    assert load_guest_profile_into_session(startup) is True

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-01-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is not cloud               # the mirror's real timestamp is newer
    assert startup.money.amount == 100
    assert [p.money for p in uploads] == [100]


@pytest.mark.parametrize("damage", [
    lambda row: row["stats"].update({"clear_rewarded_levels": 5}),
    lambda row: row.update({"stats": [1, 2]}),          # not even a mapping
])
def test_startup_restore_keeps_cloud_over_a_mirror_with_damaged_stats(tmp_path, damage):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    path = _seed_local_mirror(guest, "2024-01-01T00:00:00+00:00")
    _rewrite_mirror(path, damage)

    startup = _session()
    assert load_guest_profile_into_session(startup) is True

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-06-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud
    assert startup.money.amount == 999
    assert uploads == []
    assert lpm.LocalProfileManager().load().money == 999


def test_a_mirror_that_fails_to_apply_does_not_beat_the_cloud(tmp_path, monkeypatch):
    from vector_drift.account import integration as integ

    integ._last_uploaded_profiles.clear()
    guest = _session()
    guest.money = Money(100)
    # Even a mirror that looks newer than the cloud must not win when it
    # cannot be applied: its date cannot be trusted.
    _seed_local_mirror(guest, "2024-06-01T00:00:00+00:00")

    real_apply = integ._apply_profile_stats

    def apply_then_fail(session, stats):
        real_apply(session, stats)
        raise RuntimeError("damaged stats")

    monkeypatch.setattr(integ, "_apply_profile_stats", apply_then_fail)

    startup = _session()
    with pytest.raises(RuntimeError):
        load_guest_profile_into_session(startup)
    monkeypatch.setattr(integ, "_apply_profile_stats", real_apply)

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-01-01T00:00:00+00:00")
    uploads = []
    chosen = _restore_like_main(startup, cloud, _account(uploads))

    assert chosen is cloud
    assert startup.money.amount == 999
    assert uploads == []


def test_apply_best_profile_distrusts_a_mirror_that_failed_to_load(tmp_path, monkeypatch):
    from vector_drift.account import integration as integ
    from vector_drift.account.integration import apply_best_profile

    guest = _session()
    guest.money = Money(100)
    _seed_local_mirror(guest, "2024-06-01T00:00:00+00:00")

    real_apply = integ._apply_profile_stats

    def apply_then_fail(session, stats):
        real_apply(session, stats)
        raise RuntimeError("damaged stats")

    monkeypatch.setattr(integ, "_apply_profile_stats", apply_then_fail)
    with pytest.raises(RuntimeError):
        load_guest_profile_into_session(_session())
    monkeypatch.setattr(integ, "_apply_profile_stats", real_apply)

    cloud = PlayerProfile(user_id="userB", money=999,
                          updated_at="2024-01-01T00:00:00+00:00")
    startup = _session()
    chosen = apply_best_profile(startup, cloud, "userB")

    assert chosen is cloud                   # no save happened in between
    assert startup.money.amount == 999


def test_damaged_stats_entries_are_skipped_and_the_rest_applies():
    from vector_drift.account.integration import (
        ACHIEVEMENT_PROGRESS_KEY,
        ABILITY_CHARGES_KEY,
        ACHIEVEMENTS_KEY,
        CLEAR_REWARDED_KEY,
        CUSTOM_LEVELS_KEY,
        DAILY_RECORDS_KEY,
        FUNCTION_LIBRARY_KEY,
        IMPORTED_FUNCTION_KEY,
        NEXT_CUSTOM_LEVEL_ID_KEY,
    )

    session = _session()
    apply_guest_profile_to_session(session, PlayerProfile(
        user_id="guest", money=7,
        stats={
            CLEAR_REWARDED_KEY: [1, "not-a-level", 5],
            DAILY_RECORDS_KEY: "broken",
            FUNCTION_LIBRARY_KEY: 5,
            CUSTOM_LEVELS_KEY: {"not": "a list"},
            ACHIEVEMENTS_KEY: 5,
            ACHIEVEMENT_PROGRESS_KEY: "broken",
            ABILITY_CHARGES_KEY: [1, 2],
            NEXT_CUSTOM_LEVEL_ID_KEY: {"nope": 1},
            IMPORTED_FUNCTION_KEY: 123,
            "kept_stat": "v",
        }))

    assert session.money.amount == 7
    assert session.clear_rewarded_levels == {1, 5}
    assert session.daily_records == {}
    assert session.custom_levels == []
    assert session.function_library == []
    assert session.ability_charges == {}
    assert session.next_custom_level_id == 1000
    assert session.imported_function_id == "123"
    assert session.stats == {"kept_stat": "v"}


def test_a_profile_whose_stats_is_not_a_mapping_still_applies():
    session = _session()
    apply_guest_profile_to_session(
        session, PlayerProfile(user_id="guest", money=3, stats=[1, 2]))

    assert session.money.amount == 3
    assert session.clear_rewarded_levels == set()


def test_a_damaged_cloud_profile_still_applies():
    from vector_drift.account.integration import CLEAR_REWARDED_KEY, DAILY_RECORDS_KEY

    session = _session()
    apply_profile_to_session(
        session,
        PlayerProfile(user_id="userB", money=42,
                      stats={CLEAR_REWARDED_KEY: 5, DAILY_RECORDS_KEY: 5}),
        "userB", "b@example.com")

    assert session.money.amount == 42
    assert session.clear_rewarded_levels == set()
    assert session.daily_records == {}
    assert session.user_id == "userB"
    assert session.auth_status == "authenticated"


def test_damaged_stats_with_mixed_types_do_not_break_the_profile_comparison():
    from vector_drift.account.integration import profiles_equal

    # The comparison sorts list and dict values.  A damaged row can hold
    # mixed types there (the apply path already tolerates them), and the
    # TypeError used to abort the login conflict check silently.
    rewarded = PlayerProfile.from_row(
        {"stats": {"clear_rewarded_levels": [1, "not-a-level", 5]}}, "u")
    assert profiles_equal(rewarded, rewarded)
    reordered = PlayerProfile.from_row(
        {"stats": {"clear_rewarded_levels": [5, 1, "not-a-level"]}}, "u")
    assert profiles_equal(rewarded, reordered)

    nested = PlayerProfile.from_row(
        {"stats": {"nested": {1: "a", "b": [2, "c"]}}}, "u")
    assert profiles_equal(nested, nested)


# --- cloud save dedupe: only a real upload may be cached ------------------------

def _upsert_account(uploads, attempts, cloud):
    """A fake account whose save follows ProfileManager.upsert_if_newer()."""
    from vector_drift.account.profile_manager import _ts_gte

    account = SimpleNamespace(
        current_user=SimpleNamespace(id="user-1"),
        is_authenticated=lambda: True,
        profile=None,
    )

    def save_profile_async(profile, on_success=None, on_error=None, on_skipped=None):
        attempts.append(profile)
        if cloud is not None and _ts_gte(cloud.updated_at, profile.updated_at):
            account.profile = cloud
            if on_skipped is not None:
                on_skipped(cloud)
            return
        uploads.append(profile)
        account.profile = profile
        if on_success is not None:
            on_success()

    account.save_profile_async = save_profile_async
    return account


def test_a_skipped_upload_is_not_cached_and_the_next_save_retries(tmp_path, monkeypatch):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm
    from vector_drift.account.integration import save_progress

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    integ._last_uploaded_profiles.clear()

    session = _session()
    session.money = Money(7)
    cloud = PlayerProfile(user_id="user-1", money=999,
                          updated_at="2999-01-01T00:00:00+00:00")
    uploads, attempts = [], []
    account = _upsert_account(uploads, attempts, cloud)

    save_progress(account, session)

    assert uploads == []                                   # the cloud copy won
    assert "user-1" not in integ._last_uploaded_profiles   # nothing was uploaded
    assert session.sync_status == "error"
    assert session.last_sync_error and "newer" in session.last_sync_error
    assert account.profile is cloud

    # The same local content saved again is attempted again, not deduplicated.
    save_progress(account, session)
    assert len(attempts) == 2
    assert uploads == []


def test_a_successful_upload_is_cached_and_deduplicated(tmp_path, monkeypatch):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm
    from vector_drift.account.integration import save_progress

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    integ._last_uploaded_profiles.clear()

    session = _session()
    session.money = Money(7)
    cloud = PlayerProfile(user_id="user-1", money=1,
                          updated_at="2000-01-01T00:00:00+00:00")
    uploads, attempts = [], []
    account = _upsert_account(uploads, attempts, cloud)

    save_progress(account, session)

    assert [p.money for p in uploads] == [7]
    assert integ._last_uploaded_profiles["user-1"].money == 7
    assert session.sync_status == "idle"
    assert session.last_sync_error is None

    save_progress(account, session)      # unchanged content: no new attempt
    assert len(attempts) == 1


def test_a_rejected_upload_keeps_the_cache_and_reports_the_error(tmp_path, monkeypatch):
    from vector_drift.account import integration as integ
    from vector_drift.account import local_profile_manager as lpm
    from vector_drift.account.integration import save_progress

    monkeypatch.setattr(lpm, "_storage_path", lambda: tmp_path / "guest.json")
    integ._last_uploaded_profiles.clear()
    previous = PlayerProfile(user_id="user-1", money=1)
    integ._last_uploaded_profiles["user-1"] = previous

    session = _session()
    session.money = Money(7)

    def save_profile_async(profile, on_success=None, on_error=None, on_skipped=None):
        if on_error is not None:
            on_error(RuntimeError("boom"))

    account = SimpleNamespace(
        current_user=SimpleNamespace(id="user-1"),
        is_authenticated=lambda: True,
        save_profile_async=save_profile_async,
    )

    save_progress(account, session)

    assert integ._last_uploaded_profiles["user-1"] is previous   # untouched
    assert session.sync_status == "error"
    assert "boom" in session.last_sync_error
