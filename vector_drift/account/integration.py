"""Bridge helpers between account profiles and game Session.

Kept in the account package but importing the game Session lazily so that the
account subsystem stays usable (and testable) without importing pygame scenes.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any

from ..replay import newest_records
from .models import PlayerProfile
from .profile_manager import _profile_updated_at, _ts_gte

log = logging.getLogger(__name__)


def _set_quietly(session: Any, name: str, value: Any) -> None:
    """Set one session field; a session that refuses it is logged, not fatal.

    Tests and older callers pass light stand-ins (slots, namespaces) that may
    not take every field, and syncing must never stop play over that.
    """
    try:
        setattr(session, name, value)
    except Exception:  # noqa: BLE001 - see docstring
        log.debug("session refused %s=%r", name, value, exc_info=True)


# The last profile uploaded to the cloud per user id: _save_cloud_profile()
# skips a cloud upload whose game data is unchanged since the last one.
_last_uploaded_profiles: dict = {}

# The guest-mirror content last loaded into (or saved from) a session, per
# mirror path: (content fingerprint, updated_at).  Saving content that has
# not changed since then keeps the mirror's timestamp instead of stamping
# "now", so a save made just before comparing with the cloud profile cannot
# make unchanged local data look newer than it really is.
_mirror_states: dict = {}


# Saves made before the story was removed carry the story lines already
# shown in their stats; the key is dropped on load and no longer written.
LEGACY_STORY_SEEN_KEY = "story_seen"
# Fixed levels whose clear reward was paid ride along in the profile's stats
# so the cloud schema needs no new column; Session keeps them apart
# (session.stats is overwritten by every win / fail).
CLEAR_REWARDED_KEY = "clear_rewarded_levels"
ABILITY_CHARGES_KEY = "ability_charges"


def _consumable_ability_ids() -> set:
    try:
        from ..abilities import ABILITIES
        return {aid for aid, ability in ABILITIES.items()
                if getattr(ability, "consumable", True)}
    except Exception:
        return set()
CUSTOM_LEVELS_KEY = "custom_levels"
# The Block Workshop's library (named Fx/Fy pairs) rides along in the profile's
# stats, so the cloud schema needs no new column.
FUNCTION_LIBRARY_KEY = "function_library"
# The id of the function the player imported for use in the normal levels.
IMPORTED_FUNCTION_KEY = "imported_function_id"
# Whether the intro story has started (Session.seen_intro), saved the same way.
# Missing means not seen. Applying a save keeps it if either side saw it.
SEEN_INTRO_KEY = "seen_intro"
# The pages of the lesson "Field Blocks" whose planet the player has reached
# (Session.blocks_lesson_cleared, the pages' ids), saved like seen_intro.
# Missing means none. Applying a save keeps every page either side cleared.
BLOCKS_LESSON_CLEARED_KEY = "blocks_lesson_cleared"
# Tip ids already shown (Session.tips_seen), saved the same way. Applying a
# save merges the two sides: a tip seen anywhere stays seen.
TIPS_SEEN_KEY = "tips_seen"
# How far the Basics walkthrough and the lesson were reached
# (Session.tutorial_progress). Merged by taking the larger value: progress
# only moves forward.
TUTORIAL_PROGRESS_KEY = "tutorial_progress"
# Local id of the player (Session.player_key): the community statistics use
# it to count the different players who cleared a level.  It rides along in
# the profile's stats, so no extra column is needed.
PLAYER_KEY_KEY = "player_key"
# Monotonic high-water mark for player-created level ids (saved in the
# profile's stats).  Prevents re-issuing the id of a deleted custom level,
# which would inherit its records, paid-answer and reward state.
NEXT_CUSTOM_LEVEL_ID_KEY = "next_custom_level_id"
# Achievements (Session.achievements, Session.achievement_progress), saved the
# same way.  They are progress like the rest: applying a save replaces the
# session's with the applied copy's, so the achievements follow the player's
# choice (local or cloud) when the two copies differ.
ACHIEVEMENTS_KEY = "achievements"
ACHIEVEMENT_PROGRESS_KEY = "achievement_progress"
# Experience and player level (Session.xp_total, ...), saved the same way.
# Like the achievements, applying a save replaces the session's with that
# copy's.  A save without the keys (made before XP existed) and broken values
# load as the defaults.
XP_TOTAL_KEY = "xp_total"
FIXED_CLEAR_COUNTS_KEY = "fixed_clear_counts"
XP_ACHIEVEMENTS_KEY = "xp_achievements"
XP_REWARDED_LEVEL_KEY = "xp_rewarded_level"
XP_KEYS = (XP_TOTAL_KEY, FIXED_CLEAR_COUNTS_KEY, XP_ACHIEVEMENTS_KEY, XP_REWARDED_LEVEL_KEY)
# How many maps of each random level were cleared (Session.random_maps_cleared,
# random level id -> count), saved the same way: applying a save replaces the
# session's counts.  An int is the old count shared by both difficulties: it is
# split over the cards (see _random_maps_cleared_from).  A save without the key
# (made before the count existed) or with a broken value counts one map if its
# records hold a random level's best time, else none.
RANDOM_MAPS_CLEARED_KEY = "random_maps_cleared"
# Daily challenge records (Session.daily_records), saved the same way. Like
# the achievements, applying a save replaces the session's with that copy's;
# a save without the key (made before the daily challenge) has none.
DAILY_RECORDS_KEY = "daily_records"
# Daily check-in and chests (Session.chest_shards, ...), saved the same way.
# Like the XP, applying a save replaces the session's with that copy's; a
# save without the keys (made before check-in existed) loads the defaults.
CHEST_SHARDS_KEY = "chest_shards"
CHESTS_READY_KEY = "chests_ready"
CHECKIN_DAYS_KEY = "checkin_days"
SHARDS_REWARDED_LEVEL_KEY = "shards_rewarded_level"
CHESTS_OPENED_KEY = "chests_opened"
CHEST_KEYS = (CHEST_SHARDS_KEY, CHESTS_READY_KEY, CHECKIN_DAYS_KEY,
              SHARDS_REWARDED_LEVEL_KEY, CHESTS_OPENED_KEY)
# Application preferences that must travel with a user's cloud/guest profile.
LANGUAGE_KEY = "language"


def _custom_levels_to_rows(levels: Any) -> list[dict]:
    return [level.to_row() for level in (levels or ())]


def _restore_custom_levels(session: Any, rows: Any) -> None:
    from vector_drift import data
    from vector_drift.data import LevelSpec

    previous_ids = set(getattr(session, "custom_level_ids", ()) or ())
    levels = []
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        level = LevelSpec.from_row(row)
        if level is None:
            continue
        if level.id < 0:
            # An older version added the community levels it played to the
            # player's own custom levels.  Community levels have a negative
            # local id and belong to another player, so they are dropped here
            # instead of being restored as the player's own levels.
            data.CUSTOM_LEVELS.pop(level.id, None)
            continue
        try:
            data.register_custom_level(level)
        except ValueError:
            # A legacy profile can carry a custom id that collides with a
            # built-in level.  Built-ins are immutable and win, so skip the
            # custom copy instead of corrupting the level registry.
            continue
        levels.append(level)
    session.custom_levels = levels
    session.custom_level_ids = {level.id for level in levels}
    # Levels of the profile applied before must not stay reachable (a replay
    # or a colliding new id would still resolve them): the applied profile is
    # the only source of the player's own levels.
    for stale_id in previous_ids - session.custom_level_ids:
        data.CUSTOM_LEVELS.pop(stale_id, None)


def _restore_function_library(session: Any, rows: Any) -> None:
    """Put the saved functions back into the session."""
    from vector_drift.function_library import library_from_rows

    session.function_library = library_from_rows(rows)


def _plain_int(value: Any) -> int | None:
    """``value`` when it is a real int (a bool is not), else None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _xp_from_stats(stats: dict) -> tuple[int, dict, set, int]:
    """The XP fields saved in a profile's stats, as the Session holds them.

    Returns (xp_total, fixed_clear_counts, xp_achievements, xp_rewarded_level).
    A missing or broken field gives its default; inside fixed_clear_counts and
    xp_achievements only the broken entries are dropped.  JSON turns the
    fixed_clear_counts keys into text, so they are read back as ints.
    """
    total = _plain_int(stats.get(XP_TOTAL_KEY))
    if total is None or total < 0:
        total = 0
    counts = {}
    raw_counts = stats.get(FIXED_CLEAR_COUNTS_KEY)
    if isinstance(raw_counts, dict):
        for key, value in raw_counts.items():
            if isinstance(key, bool):
                continue
            try:
                level_id = int(key)
            except (TypeError, ValueError, OverflowError):
                continue
            count = _plain_int(value)
            if count is not None and count > 0:
                counts[level_id] = count
    raw_ids = stats.get(XP_ACHIEVEMENTS_KEY)
    achievement_ids = ({aid for aid in raw_ids if isinstance(aid, str)}
                       if isinstance(raw_ids, list) else set())
    rewarded = _plain_int(stats.get(XP_REWARDED_LEVEL_KEY))
    if rewarded is None or rewarded < 1:
        rewarded = 1
    return total, counts, achievement_ids, rewarded


def _played_random_ids(records: Any) -> list:
    """Ids of the random levels with a best time in ``records``, in card order."""
    from vector_drift.level_presets import dynamic_ids, is_dynamic_level
    played = set()
    for key in (records if isinstance(records, dict) else {}):
        try:
            level_id = int(key)
        except (TypeError, ValueError, OverflowError):
            continue
        if is_dynamic_level(level_id):
            played.add(level_id)
    order = list(dynamic_ids())
    return [level_id for level_id in order if level_id in played] + sorted(
        played - set(order))


def _legacy_random_counts(total: int, records: Any) -> dict:
    """The old shared map count split over the random cards.

    The old save kept one number for both difficulties and nothing says how
    it split them, so it is shared as evenly as possible over the random
    levels with a best time (the earlier card takes the remainder).  With no
    record at all, the whole count goes to the first card.
    """
    from vector_drift.level_presets import RANDOM_LEVEL_ID
    ids = _played_random_ids(records) or [RANDOM_LEVEL_ID]
    share, extra = divmod(int(total), len(ids))
    counts = {}
    for index, level_id in enumerate(ids):
        count = share + (1 if index < extra else 0)
        if count > 0:
            counts[level_id] = count
    return counts


def _random_maps_cleared_from(stats: dict, records: Any) -> dict:
    """The saved cleared-map counts per random level, as the Session holds them.

    New saves keep a dict (random level id -> maps cleared; JSON turns the
    keys into text, so they are read back as ints).  An int is the old count
    shared by both difficulties, split by _legacy_random_counts.  A missing
    or broken value counts one map when ``records`` holds a random level's
    best time, else none.
    """
    raw = stats.get(RANDOM_MAPS_CLEARED_KEY)
    if isinstance(raw, dict):
        counts = {}
        for key, value in raw.items():
            if isinstance(key, bool):
                continue
            try:
                level_id = int(key)
            except (TypeError, ValueError, OverflowError):
                continue
            count = _plain_int(value)
            if count is not None and count > 0:
                counts[level_id] = count
        return counts
    total = _plain_int(raw)
    if total is not None and total >= 0:
        return _legacy_random_counts(total, records)
    played = _played_random_ids(records)
    return {played[0]: 1} if played else {}


# A damaged or edited save could ask for any number of chests; Open all opens
# them one by one, so the count read back is kept to a sane size.
MAX_SAVED_CHESTS = 999


def _count_from(value: Any, default: int, least: int = 0, most: int | None = None) -> int:
    """A saved count: a real int of at least ``least`` (capped at ``most``), else ``default``."""
    count = _plain_int(value)
    if count is None or count < least:
        return default
    return count if most is None else min(count, most)


def _checkin_days_from(raw: Any) -> dict:
    """Saved check-in days: ISO day keys only, each reward cleaned (see rewards.clean_saved_reward)."""
    from ..daily_records import _is_day_key
    from ..rewards import clean_saved_reward
    if not isinstance(raw, dict):
        return {}
    return {day: clean_saved_reward(reward) for day, reward in raw.items() if _is_day_key(day)}


def _level_of(total_xp: int) -> int:
    """The player level ``total_xp`` reaches."""
    from ..xp import level_progress
    return level_progress(total_xp).level


def _current_level(stats: dict) -> int:
    """The player level the XP saved in ``stats`` reaches."""
    return _level_of(_xp_from_stats(stats)[0])


def _chest_fields_from_stats(stats: dict, level: int | None = None) -> tuple[int, int, dict, int, int]:
    """The check-in and chest fields saved in a profile's stats, as the Session holds them.

    Returns (chest_shards, chests_ready, checkin_days, shards_rewarded_level,
    chests_opened); a missing or broken field (negative, not a whole number,
    the wrong type) gives its default, and a broken check-in day loses only
    its reward, not the day.  A save from before the shards has no
    shards_rewarded_level: it gets the level the save's XP reaches, so the
    levels reached before are never paid in shards; only later ones are.
    ``level`` is that level when the XP keys were already taken out of ``stats``.
    """
    return (_count_from(stats.get(CHEST_SHARDS_KEY), 0),
            _count_from(stats.get(CHESTS_READY_KEY), 0, most=MAX_SAVED_CHESTS),
            _checkin_days_from(stats.get(CHECKIN_DAYS_KEY)),
            _count_from(stats.get(SHARDS_REWARDED_LEVEL_KEY),
                        _current_level(stats) if level is None else level, least=1),
            _count_from(stats.get(CHESTS_OPENED_KEY), 0))


def _chest_fields_to_stats(session: Any) -> dict:
    """The session's check-in and chest fields for the profile's stats."""
    days = getattr(session, "checkin_days", None) or {}
    return {CHEST_SHARDS_KEY: int(getattr(session, "chest_shards", 0) or 0),
            CHESTS_READY_KEY: int(getattr(session, "chests_ready", 0) or 0),
            CHECKIN_DAYS_KEY: {day: dict(reward) for day, reward in days.items()},
            SHARDS_REWARDED_LEVEL_KEY: int(getattr(session, "shards_rewarded_level", 1) or 1),
            CHESTS_OPENED_KEY: int(getattr(session, "chests_opened", 0) or 0)}


def _page_ids(raw):
    """Saved page ids as a set of non-empty strings; anything else is dropped.

    An id no page has (any more) is kept: it does no harm, and a page given
    that id again gets its record back.
    """
    values = raw if isinstance(raw, (list, tuple, set, frozenset)) else ()
    return {value.strip() for value in values if isinstance(value, str) and value.strip()}


def _session_class():
    from vector_drift.scenes.base import Session

    return Session


def _apply_profile_stats(session: Any, stats: dict | None) -> None:
    # Every value here comes from a stored profile (local file or cloud row),
    # which may be damaged: each one is type-checked before use and a broken
    # entry is skipped, so the rest of the profile still applies.
    stats = dict(stats) if isinstance(stats, dict) else {}
    stats.pop(LEGACY_STORY_SEEN_KEY, None)
    saved_language = stats.pop(LANGUAGE_KEY, None)
    from .. import i18n
    matched = i18n.match_language(saved_language)
    if matched is not None:
        session.language = matched
        i18n.set_language(matched)
    else:
        # A legacy (missing) or unknown code must not overwrite the active
        # preference.  Mirror the preference into the session so the next
        # save writes the language actually in use, not a stale session copy.
        session.language = i18n.preferences().language
    rewarded = set()
    raw_rewarded = stats.pop(CLEAR_REWARDED_KEY, None)
    for lid in (raw_rewarded if isinstance(raw_rewarded, (list, tuple, set, frozenset)) else ()):
        try:
            rewarded.add(int(lid))
        except (TypeError, ValueError, OverflowError):
            continue
    session.clear_rewarded_levels = rewarded
    saved_intro = stats.pop(SEEN_INTRO_KEY, False) is True
    session.seen_intro = bool(getattr(session, "seen_intro", False)) or saved_intro
    session.blocks_lesson_cleared = (set(getattr(session, "blocks_lesson_cleared", None) or ())
                                     | _page_ids(stats.pop(BLOCKS_LESSON_CLEARED_KEY, None)))
    saved_tips = stats.pop(TIPS_SEEN_KEY, None)
    if isinstance(saved_tips, (list, tuple, set, frozenset)):
        current = getattr(session, "tips_seen", None)
        current = set(current) if isinstance(current, (list, tuple, set, frozenset)) else set()
        session.tips_seen = {tip for tip in current if isinstance(tip, str)} | {
            tip for tip in saved_tips if isinstance(tip, str)}
    saved_progress = stats.pop(TUTORIAL_PROGRESS_KEY, None)
    if isinstance(saved_progress, dict):
        from vector_drift.tutorial import migrate_basics_progress
        saved_progress = migrate_basics_progress(saved_progress)
        current = migrate_basics_progress(getattr(session, "tutorial_progress", None))
        for key, value in saved_progress.items():
            if (isinstance(key, str) and isinstance(value, int)
                    and not isinstance(value, bool) and value >= 0):
                saved = current.get(key)
                saved = saved if isinstance(saved, int) and not isinstance(saved, bool) else 0
                current[key] = max(saved, value)
        session.tutorial_progress = current
    saved_player_key = stats.pop(PLAYER_KEY_KEY, None)
    if saved_player_key:
        _set_quietly(session, "player_key", str(saved_player_key))
    try:
        session.next_custom_level_id = max(
            1000, int(stats.pop(NEXT_CUSTOM_LEVEL_ID_KEY, 1000) or 1000))
    except (TypeError, ValueError, OverflowError):
        session.next_custom_level_id = 1000
    _apply_achievements(session, stats.pop(ACHIEVEMENTS_KEY, None),
                         stats.pop(ACHIEVEMENT_PROGRESS_KEY, None))
    (session.xp_total, session.fixed_clear_counts,
     session.xp_achievements, session.xp_rewarded_level) = _xp_from_stats(stats)
    for key in XP_KEYS:
        stats.pop(key, None)
    # The callers set session.records before the stats.
    session.random_maps_cleared = _random_maps_cleared_from(
        stats, getattr(session, "records", None))
    stats.pop(RANDOM_MAPS_CLEARED_KEY, None)
    from ..daily_records import records_from_saved
    session.daily_records = records_from_saved(stats.pop(DAILY_RECORDS_KEY, None))
    (session.chest_shards, session.chests_ready, session.checkin_days,
     session.shards_rewarded_level, session.chests_opened) = _chest_fields_from_stats(
        stats, _level_of(session.xp_total))
    for key in CHEST_KEYS:
        stats.pop(key, None)
    # A save edited to hold a full set of shards gets its chests now, like any shards.
    from ..chests import settle_shards
    settle_shards(session)
    session.chests_ready = min(session.chests_ready, MAX_SAVED_CHESTS)
    _restore_custom_levels(session, stats.pop(CUSTOM_LEVELS_KEY, None))
    _restore_function_library(session, stats.pop(FUNCTION_LIBRARY_KEY, None))
    imported_id = stats.pop(IMPORTED_FUNCTION_KEY, None)
    session.imported_function_id = str(imported_id) if imported_id else None
    charges = stats.pop(ABILITY_CHARGES_KEY, None) or {}
    existing = getattr(session, "ability_charges", None)
    merged = dict(existing) if isinstance(existing, dict) else {}
    if isinstance(charges, dict):
        for key, value in charges.items():
            if isinstance(value, (int, float, str)):
                try:
                    merged[str(key)] = int(value)
                except (TypeError, ValueError, OverflowError):
                    continue
    # Keep any counts already present when the incoming profile omits them,
    # so an upload/download round trip never wipes the remaining uses.
    session.ability_charges = merged

    # Legacy migration: abilities used to be permanent unlocks tracked only via
    # purchased_items.  Convert any such id into a single charge so the skill
    # survives the move to the charge-based model, then drop it from
    # purchased_items so it is not mistaken for a permanent unlock.
    try:
        from ..abilities import ABILITIES
        purchased = getattr(session, "purchased_items", None)
        if isinstance(purchased, set):
            for aid, ability in ABILITIES.items():
                if getattr(ability, "consumable", True) and aid in purchased \
                        and aid not in session.ability_charges:
                    session.ability_charges[aid] = 1
            purchased.difference_update(
                aid for aid, ability in ABILITIES.items()
                if getattr(ability, "consumable", True))
            session.purchased_items = purchased
    except Exception:  # noqa: BLE001 - a bad legacy entry must not block the load
        log.warning("legacy ability migration skipped", exc_info=True)
    if stats:
        session.stats = stats
    elif getattr(session, "stats", None):
        # The applied profile carries no stats: do not let this run's stale
        # stats survive the apply and get re-uploaded on the next save.
        session.stats = {}


def _apply_achievements(session: Any, saved: Any, saved_progress: Any) -> None:
    """The applied profile's unlocks replace the session's.

    When the local and the cloud data differ, the player picks which copy to
    keep ("Use Local" / "Use Cloud"), and the achievements follow that choice
    like every other progress field -- they are not merged with the other side.
    A profile without the keys (saved before achievements existed) leaves the
    session's alone, and so does a damaged value that is not a mapping.
    """
    if isinstance(saved, dict):
        session.achievements = {aid: str(when) for aid, when in saved.items()
                                if isinstance(aid, str)}
    if isinstance(saved_progress, dict):
        progress = {}
        for key, value in saved_progress.items():
            if isinstance(value, bool):
                continue
            if isinstance(value, int):
                progress[key] = value
            elif isinstance(value, float):
                # Counters come back from JSON as floats sometimes; a best
                # time is a real float and keeps its fraction.
                if not math.isfinite(value):
                    continue
                progress[key] = int(value) if value.is_integer() else value
            elif isinstance(value, (list, tuple, set, frozenset)):
                items = set()
                for item in value:
                    try:
                        items.add(item)
                    except TypeError:      # a broken entry (a list in a list)
                        continue
                # Sorted by its text: the lists hold level ids (numbers) and
                # ability ids (names), and a mixed set cannot be sorted by value.
                progress[key] = sorted(items, key=str)
        session.achievement_progress = progress


def apply_profile_to_session(session: Any, profile: PlayerProfile, user_id: str, email: str | None = None) -> None:
    from vector_drift.money import Money

    previous_user = getattr(session, "user_id", None)
    if previous_user is not None and previous_user != user_id:
        # Another player's profile: do not inherit the remaining ability uses
        # (or the seen tips) of the account that was signed in before.
        session.ability_charges = {}
        session.tips_seen = set()
        session.tutorial_progress = {}
    session.money = Money(profile.money)
    session.owned_ships = set(profile.owned_ships) or {"ship01"}
    session.purchased_items = set(profile.purchased_items)
    session.records = dict(profile.records)
    session.replays = list(getattr(profile, "replays", None) or [])
    session.collected_money_pickups = set(profile.collected_money_pickups)
    _apply_profile_stats(session, profile.stats)
    session.display_name = profile.display_name
    session.user_id = user_id
    session.email = email
    session.auth_status = "authenticated"
    session.profile_loaded = True
    session.sync_status = "idle"
    session.last_sync_error = None
    _set_quietly(session, "cloud_save_pending", False)
    _backfill_xp(session)

def profiles_equal(a: Any, b: Any, *, include_preferences: bool = False) -> bool:
    """Return True when two profiles carry the same game data.

    Timestamps (``updated_at``) are ignored: only the actual progress matters
    for deciding whether the local and cloud copies disagree.  Preferences
    such as the language live in ``stats`` but are not progress: by default
    they are ignored, so a language-only difference never triggers a
    "local and cloud data differ" conflict.  Save deduplication passes
    ``include_preferences=True`` so a language change is still written.
    """
    if a is None or b is None:
        return False

    def _order(v):
        # A damaged save can mix types (an int and a str level id): compare a
        # stable text form instead, or the sorts below raise TypeError.
        return (type(v).__name__, repr(v))

    def _norm(v):
        if isinstance(v, set):
            return frozenset(v)
        if isinstance(v, dict):
            return tuple(sorted(((k, _norm(val)) for k, val in v.items()),
                                key=lambda item: _order(item[0])))
        if isinstance(v, (list, tuple)):
            return tuple(sorted((_norm(x) for x in v), key=_order))
        return v

    def _stats(profile):
        # seen_intro, the cleared lesson pages and the tips are merged (either
        # side), so they never need a choice; an upload check
        # (include_preferences) still sees the tips, or a tips-only change
        # would never reach the cloud.
        stats = dict(getattr(profile, "stats", {}) or {})
        stats.pop(SEEN_INTRO_KEY, None)
        stats.pop(BLOCKS_LESSON_CLEARED_KEY, None)
        if not include_preferences:
            # Language is an app preference, not progress.  Ignoring it here
            # prevents a false conflict when one device has a newer language
            # code than the other device's save.
            stats.pop(LANGUAGE_KEY, None)
            stats.pop(TIPS_SEEN_KEY, None)
            stats.pop(TUTORIAL_PROGRESS_KEY, None)
        # The player id is an installation detail, not game progress: two
        # devices signed into the same account each generate their own id and
        # must not be treated as a local/cloud conflict.
        stats.pop(PLAYER_KEY_KEY, None)
        # The achievements are progress like the rest: they are not merged
        # between the two copies, so a difference in them is a difference the
        # player is asked about ("Use Local" / "Use Cloud"). A profile saved
        # before the achievements existed counts as "none unlocked".
        stats.setdefault(ACHIEVEMENTS_KEY, {})
        stats.setdefault(ACHIEVEMENT_PROGRESS_KEY, {})
        # The XP fields are compared as they would load: a profile saved
        # before XP existed (or with broken values) counts as the defaults,
        # and the count map's keys are ints whether they came from JSON or not.
        total, counts, achievement_ids, rewarded = _xp_from_stats(stats)
        stats[XP_TOTAL_KEY] = total
        stats[FIXED_CLEAR_COUNTS_KEY] = counts
        stats[XP_ACHIEVEMENTS_KEY] = sorted(achievement_ids)
        stats[XP_REWARDED_LEVEL_KEY] = rewarded
        stats[RANDOM_MAPS_CLEARED_KEY] = _random_maps_cleared_from(
            stats, getattr(profile, "records", None))
        # Daily records compare as they would load: none saved means none.
        from ..daily_records import records_from_saved
        stats[DAILY_RECORDS_KEY] = records_from_saved(stats.get(DAILY_RECORDS_KEY))
        # The check-in and chest fields are progress too (the chosen copy
        # replaces the other, they are not merged), compared as they load.
        (stats[CHEST_SHARDS_KEY], stats[CHESTS_READY_KEY], stats[CHECKIN_DAYS_KEY],
         stats[SHARDS_REWARDED_LEVEL_KEY], stats[CHESTS_OPENED_KEY]) = _chest_fields_from_stats(stats)
        return stats

    return (
        getattr(a, "money", None) == getattr(b, "money", None)
        and _norm(getattr(a, "owned_ships", set())) == _norm(getattr(b, "owned_ships", set()))
        and _norm(getattr(a, "purchased_items", set())) == _norm(getattr(b, "purchased_items", set()))
        and _norm(getattr(a, "records", {})) == _norm(getattr(b, "records", {}))
    and _norm(getattr(a, "replays", [])) == _norm(getattr(b, "replays", []))
        and _norm(getattr(a, "collected_money_pickups", set())) == _norm(getattr(b, "collected_money_pickups", set()))
        and _norm(_stats(a)) == _norm(_stats(b))
        and getattr(a, "display_name", None) == getattr(b, "display_name", None)
    )




def apply_best_profile(session: Any, cloud_profile: Any, user_id: str, email: str | None = None) -> Any:
    """Apply the newest of the local guest profile vs. the cloud profile to ``session``.

    Local data is trusted: when timestamps are equal, or the local profile is newer,
    the local profile wins and is written to the session.  Returns the profile that
    was applied (or ``None`` when there is nothing to apply).
    """
    from .local_profile_manager import LocalProfileManager

    manager = LocalProfileManager()
    local = manager.load()
    state = _mirror_states.get(manager.path)
    if state is not None and state[0] is _MIRROR_UNTRUSTED:
        # The mirror could be read but not applied: its date cannot be
        # trusted, so it must not outrank the cloud profile.
        local = None
    chosen = cloud_profile
    if local is not None:
        if cloud_profile is None or _ts_gte(
            _profile_updated_at(local), _profile_updated_at(cloud_profile)
        ):
            chosen = local

    if chosen is None:
        return None
    apply_profile_to_session(session, chosen, user_id, email)
    return chosen


def session_to_profile(session: Any, user_id: str) -> PlayerProfile:
    from vector_drift.function_library import library_to_rows
    from vector_drift.daily_records import records_to_saved

    stats = {**(session.stats or {}),
             CLEAR_REWARDED_KEY: sorted(getattr(session, "clear_rewarded_levels", ()) or ()),
             SEEN_INTRO_KEY: bool(getattr(session, "seen_intro", False)),
             BLOCKS_LESSON_CLEARED_KEY: sorted(getattr(session, "blocks_lesson_cleared", None) or ()),
             TIPS_SEEN_KEY: sorted(tip for tip in (getattr(session, "tips_seen", ()) or ())
                                   if isinstance(tip, str)),
             TUTORIAL_PROGRESS_KEY: {
                 key: value for key, value in (getattr(session, "tutorial_progress", {}) or {}).items()
                 if (isinstance(key, str) and isinstance(value, int)
                     and not isinstance(value, bool) and value >= 0)},
             ACHIEVEMENTS_KEY: dict(getattr(session, "achievements", None) or {}),
             ACHIEVEMENT_PROGRESS_KEY: dict(getattr(session, "achievement_progress", None) or {}),
             XP_TOTAL_KEY: int(getattr(session, "xp_total", 0) or 0),
             FIXED_CLEAR_COUNTS_KEY: dict(getattr(session, "fixed_clear_counts", None) or {}),
             XP_ACHIEVEMENTS_KEY: sorted(getattr(session, "xp_achievements", None) or ()),
             XP_REWARDED_LEVEL_KEY: int(getattr(session, "xp_rewarded_level", 1) or 1),
             RANDOM_MAPS_CLEARED_KEY: dict(getattr(session, "random_maps_cleared", None) or {}),
             DAILY_RECORDS_KEY: records_to_saved(getattr(session, "daily_records", None) or {}),
             **_chest_fields_to_stats(session),
             CUSTOM_LEVELS_KEY: _custom_levels_to_rows(getattr(session, "custom_levels", ())),
             FUNCTION_LIBRARY_KEY: library_to_rows(getattr(session, "function_library", ())),
             IMPORTED_FUNCTION_KEY: getattr(session, "imported_function_id", None),
             ABILITY_CHARGES_KEY: {
                 **(session.stats.get(ABILITY_CHARGES_KEY, {}) if isinstance(getattr(session, "stats", None), dict) else {}),
                 **(getattr(session, "ability_charges", {}) or {}),
             }}
    language = getattr(session, "language", None)
    from .. import i18n
    matched = i18n.match_language(language)
    if matched is not None:
        stats[LANGUAGE_KEY] = matched
    player_key = getattr(session, "player_key", None)
    if player_key:
        stats[PLAYER_KEY_KEY] = str(player_key)
    try:
        stats[NEXT_CUSTOM_LEVEL_ID_KEY] = max(
            1000, int(getattr(session, "next_custom_level_id", 1000) or 1000))
    except (TypeError, ValueError, OverflowError):
        stats[NEXT_CUSTOM_LEVEL_ID_KEY] = 1000
    return PlayerProfile(
        user_id=user_id,
        display_name=session.display_name,
        money=int(session.money),
        owned_ships=set(session.owned_ships or {"ship01"}),
        purchased_items=set(session.purchased_items or set()) - _consumable_ability_ids(),
        records=dict(session.records or {}),
        replays=newest_records(getattr(session, "replays", None)
                              or getattr(session, "launch_records", None) or []),
        collected_money_pickups=set(session.collected_money_pickups or set()),
        stats=stats,
        updated_at=datetime.now(timezone.utc).isoformat(),
    )


def reset_session_to_guest(session: Any) -> None:
    from vector_drift.money import Money

    session.money = Money(0)
    session.owned_ships = {"ship01"}
    session.purchased_items = set()
    session.records = {}
    session.replays = []
    session.collected_money_pickups = set()
    session.stats = {}
    session.clear_rewarded_levels = set()
    session.ability_charges = {}
    session.seen_intro = False          # the next Start plays the intro again
    session.blocks_lesson_cleared = set()
    session.tips_seen = set()           # the one-time tips may show again
    session.tutorial_progress = {}      # the tutorial starts from the top again
    session.achievements = {}
    session.achievement_progress = {}
    session.xp_total = 0
    session.fixed_clear_counts = {}
    session.xp_achievements = set()
    session.xp_rewarded_level = 1
    session.random_maps_cleared = {}
    session.daily_records = {}
    session.chest_shards = 0
    session.chests_ready = 0
    session.checkin_days = {}
    session.shards_rewarded_level = 1
    session.chests_opened = 0
    # Delete player-created (local custom) levels together with the rest of
    # local data, so "Delete local data" removes them from memory and the
    # data registry (the guest profile file is already cleared by the caller).
    from vector_drift import data

    session.custom_levels = []
    session.custom_level_ids = set()
    session.next_custom_level_id = 1000
    # The Block Workshop's library is deleted with the rest of the local data.
    session.function_library = []
    session.imported_function_id = None
    # register_custom_level() never writes to LEVELS (built-ins are
    # immutable), so clearing the custom registry is enough.
    data.CUSTOM_LEVELS.clear()
    session.user_id = None
    session.email = None
    session.display_name = None
    session.auth_status = "guest"
    session.profile_loaded = False
    session.sync_status = "idle"
    session.last_sync_error = None
    _set_quietly(session, "cloud_save_pending", False)
    session.fx_text = ""
    session.fy_text = ""
    session.blocks = []
    session.random_seed = None
    session.level_id = 1
    session.ship_id = None
    session.hint_answer_confirmed = False
    # The local player id belongs to the deleted data: a fresh one is made
    # when the player plays a community level again.
    _set_quietly(session, "player_key", None)


def apply_guest_profile_to_session(session, profile):
    from vector_drift.money import Money

    session.money = Money(profile.money)
    session.owned_ships = set(profile.owned_ships) or {"ship01"}
    session.purchased_items = set(profile.purchased_items)
    session.records = dict(profile.records)
    session.replays = list(getattr(profile, "replays", None) or [])
    session.collected_money_pickups = set(profile.collected_money_pickups)
    _apply_profile_stats(session, profile.stats)
    session.display_name = profile.display_name
    session.user_id = None
    session.email = None
    session.auth_status = "guest"
    session.profile_loaded = False
    session.sync_status = "idle"
    session.last_sync_error = None
    _set_quietly(session, "cloud_save_pending", False)
    _backfill_xp(session, keep_timestamp=True)


def _backfill_xp(session: Any, keep_timestamp: bool = False) -> None:
    """Give a just-applied save the XP its older progress earned; save it if any.

    Only the local copy is written here: the cloud copy follows with the next
    save_progress, as for any other change.  When the applied save is the local
    mirror, its timestamp is kept: the backfill is a migration of old progress,
    not new progress.
    """
    try:
        from vector_drift.progression import backfill_xp
        if backfill_xp(session):
            save_guest_profile(session, keep_timestamp=keep_timestamp)
    except Exception:       # noqa: BLE001 - loading a save never fails over XP
        log.warning("XP backfill after loading a save failed", exc_info=True)


def session_to_guest_profile(session):
    return session_to_profile(session, "guest")


def _mirror_fingerprint(profile: Any) -> str:
    """The profile's game content (the timestamp is not content)."""
    from .local_profile_manager import _fingerprint

    return _fingerprint(profile.to_row())


# A mirror that was readable but could not be applied: its timestamp cannot
# be trusted, so the next save must lose to any cloud profile.
_MIRROR_UNTRUSTED = object()


def _remember_mirror(path: Any, profile: Any) -> None:
    _mirror_states[path] = (_mirror_fingerprint(profile), profile.updated_at)


def load_guest_profile_into_session(session):
    from .local_profile_manager import LocalProfileManager

    manager = LocalProfileManager()
    profile = manager.load()
    if profile is None:
        return False
    try:
        apply_guest_profile_to_session(session, profile)
        # The session now holds the mirror's content as the game reads it
        # (legacy keys dropped, defaults filled in, XP backfilled).  Remember
        # that content together with the mirror's own timestamp: saving it
        # back unchanged is not new progress and must not refresh the
        # timestamp.
        normalized = session_to_profile(session, "guest")
        normalized.updated_at = profile.updated_at
        _remember_mirror(manager.path, normalized)
    except Exception:
        # The mirror could be read but not applied: fail safe, the next save
        # must not stamp it with "now" and outrank the cloud profile.
        _mirror_states[manager.path] = (_MIRROR_UNTRUSTED, None)
        raise
    return True


def save_guest_profile(session, keep_timestamp=False):
    """Write the session to the local guest mirror.

    The mirror's timestamp is kept when the game content has not changed
    since it was loaded (or when ``keep_timestamp`` is set for a migration
    save).  Without a readable mirror there is no local data that could
    outrank the cloud: the save is written without a timestamp, so it loses
    to any cloud profile instead of clobbering it with an empty session.
    """
    from .local_profile_manager import LocalProfileManager

    manager = LocalProfileManager()
    profile = session_to_profile(session, "guest")
    state = _mirror_states.get(manager.path)
    if keep_timestamp:
        existing = manager.load()
        if existing is not None:
            profile.updated_at = existing.updated_at
    elif state is not None:
        if state[0] is _MIRROR_UNTRUSTED:
            profile.updated_at = None
        elif state[0] == _mirror_fingerprint(profile):
            profile.updated_at = state[1]
    elif manager.load() is None:
        profile.updated_at = None
    manager.save(profile)
    _remember_mirror(manager.path, profile)


def _mark_sync_error(session: Any, exc: Exception) -> None:
    session.sync_status = "error"
    session.last_sync_error = str(exc)


def _save_cloud_profile(account: Any, session: Any, local_error: Exception | None) -> None:
    is_authenticated = getattr(account, "is_authenticated", None)
    current_user = getattr(account, "current_user", None)
    if account is None or is_authenticated is None or not is_authenticated() or current_user is None:
        _set_quietly(session, "cloud_save_pending", False)
        if local_error is not None:
            _mark_sync_error(session, local_error)
        else:
            session.sync_status = "idle"
            session.last_sync_error = None
        return

    # Defer the upload when the account manager is busy instead of failing it.
    if getattr(account, "is_busy", False):
        _set_quietly(session, "cloud_save_pending", True)
        _set_quietly(session, "sync_status", "syncing")
        if local_error is not None:
            _mark_sync_error(session, local_error)
        return

    _set_quietly(session, "cloud_save_pending", False)
    profile = session_to_profile(session, current_user.id)
    if _last_uploaded_profiles.get(current_user.id) is not None and \
            profiles_equal(_last_uploaded_profiles[current_user.id], profile,
                           include_preferences=True):
        # Unchanged since the last upload: the cloud already has this data.
        return
    session.sync_status = "syncing"

    def _on_saved():
        _last_uploaded_profiles[current_user.id] = profile
        if local_error is not None:
            _mark_sync_error(session, local_error)
        else:
            session.sync_status = "idle"
            session.last_sync_error = None

    def _on_skipped(winning):
        # Nothing was uploaded: the cloud row was newer.  The dedupe cache
        # must not claim the local profile reached the cloud, otherwise the
        # next save of the same content would be skipped forever even though
        # the two copies still differ.
        _last_uploaded_profiles.pop(current_user.id, None)
        if local_error is not None:
            _mark_sync_error(session, local_error)
        elif profiles_equal(winning, profile, include_preferences=True):
            # The cloud already holds this content; only its timestamp was newer.
            session.sync_status = "idle"
            session.last_sync_error = None
        else:
            session.sync_status = "error"
            session.last_sync_error = (
                "Cloud profile is newer; local progress was not uploaded")

    def _on_error(exc):
        _mark_sync_error(session, exc)

    account.save_profile_async(
        profile, on_success=_on_saved, on_error=_on_error, on_skipped=_on_skipped)


def save_progress(account: Any, session: Any) -> None:
    """Write progress to local storage immediately and sync it to cloud if signed in."""
    local_error = None
    try:
        save_guest_profile(session)
    except Exception as exc:
        local_error = exc
    try:
        _save_cloud_profile(account, session, local_error)
    except Exception as exc:
        _mark_sync_error(session, exc)


def save_profile_if_authenticated(account: Any, session: Any) -> None:
    """Persist locally for everyone and sync to cloud when signed in."""
    save_progress(account, session)


def clear_guest_profile(session=None):
    from .local_profile_manager import LocalProfileManager

    manager = LocalProfileManager()
    manager.clear()
    _mirror_states.pop(manager.path, None)
    if session is not None:
        reset_session_to_guest(session)
