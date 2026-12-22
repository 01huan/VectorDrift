"""Experience and player levels applied to the Session.

Every place that gives XP goes through here; the formulas themselves are in
xp.py. Each reward remembers what it already paid (clear counts, achievement
keys, the highest level whose coins were paid), so running the same code again
pays nothing twice.
"""

from dataclasses import dataclass

from . import config, daily_records, xp


@dataclass(frozen=True)
class LevelUp:
    """Levels reached at once and the coins and chest shards they paid."""
    from_level: int     # the highest level paid before
    to_level: int       # the level reached now
    coins: int          # coins paid for every level in between
    shards: int = 0     # chest shards paid for them (SHARDS_PER_LEVEL_UP each)

    def as_stats(self):
        """The form the win stats keep (session.stats["level_up"])."""
        return {"from": self.from_level, "to": self.to_level, "coins": self.coins,
                "shards": self.shards}


def add_xp(session, amount: int) -> int:
    """Add ``amount`` XP to the session's total; returns it."""
    amount = max(0, int(amount))
    session.xp_total = int(getattr(session, "xp_total", 0) or 0) + amount
    return amount


def grant_clear_xp(session, base: int, count: int) -> int:
    """XP for clear number ``count`` (1 = the first) of a source worth ``base``.

    The caller keeps the count: fixed levels save theirs, random maps keep
    theirs for this launch only.
    """
    return add_xp(session, xp.xp_for_clear(base, count))


def fixed_level_base_xp(level_id):
    """XP for the first clear of fixed level ``level_id``, None for any other level.

    It goes by the level's number (data.level_number, its place in LEVELS):
    XP_FIXED_LEVEL_FIRST for Level 1 and XP_FIXED_LEVEL_STEP more for each
    later one, so moving a level moves its XP with it.  The clear counts
    stay keyed by id.
    """
    from .data import LEVELS, level_number      # lazy: data pulls in a lot
    if isinstance(level_id, bool) or not any(level.id == level_id for level in LEVELS):
        return None
    return config.XP_FIXED_LEVEL_FIRST + config.XP_FIXED_LEVEL_STEP * (level_number(level_id) - 1)


def fixed_level_clear_xp(session, level_id: int) -> int:
    """A fixed (campaign) level was cleared: count it and give its XP.

    Anything that is not a fixed level gives nothing rather than break the
    clear.
    """
    base = fixed_level_base_xp(level_id)
    if base is None:
        return 0
    counts = session.fixed_clear_counts
    count = int(counts.get(level_id, 0)) + 1
    counts[level_id] = count
    return grant_clear_xp(session, base, count)


def random_map_clear_xp(session, level_id: int, seed) -> int:
    """A random map was cleared: count it for this launch and give its XP.

    The count is not saved (like clear_rewarded_maps): after a restart the
    same map counts from 1 again.  A map's first clear this launch also adds
    one to the saved count of its level (random_maps_cleared), so each
    difficulty keeps its own total.
    """
    counts = session.random_map_clears
    key = (level_id, seed)
    counts[key] = int(counts.get(key, 0)) + 1
    if counts[key] == 1:
        cleared = session.random_maps_cleared
        cleared[level_id] = int(cleared.get(level_id, 0)) + 1
    return grant_clear_xp(session, config.XP_RANDOM_MAP, counts[key])


def daily_clear_xp(session, day) -> int:
    """``day``'s daily map was cleared: count it in the day's record and give its XP.

    The record must already say cleared, so the streak counts ``day`` itself.
    The count is saved with the record: a restart does not make the next
    clear that day a first clear again.
    """
    record = daily_records.get_record(session, day, create=True)
    record["xp_clears"] = int(record.get("xp_clears", 0) or 0) + 1
    streak = daily_records.current_streak(session.daily_records, day)
    return add_xp(session, xp.daily_clear_xp(record["xp_clears"], streak))


def clear_xp(session, level_id: int, kind: str, seed=None) -> int:
    """XP for clearing a level of ``kind`` (see GameScene._level_kind).

    Campaign levels, random maps and the daily map (the day being played,
    session.daily_day) give XP here; the tutorial never gets this far, and
    custom and community maps give none.
    """
    if kind == "campaign":
        return fixed_level_clear_xp(session, level_id)
    if kind == "random":
        return random_map_clear_xp(session, level_id, seed)
    if kind == "daily":
        return daily_clear_xp(session, session.daily_day)
    return 0


def level_up_shards(session, level):
    """Pay the chest shards of every level up to ``level`` not paid yet; returns them.

    shards_rewarded_level remembers the payout on its own (apart from the
    coins' xp_rewarded_level), so calling again pays nothing twice.
    """
    paid = int(getattr(session, "shards_rewarded_level", 1) or 1)
    if level <= paid:
        return 0
    shards = config.SHARDS_PER_LEVEL_UP * (level - paid)
    from .chests import add_shards
    add_shards(session, shards)
    session.shards_rewarded_level = level
    return shards


def pay_level_ups(session):
    """Pay the coins and chest shards of every level reached but not paid yet.

    Returns a LevelUp, or None when the current level was already paid.
    Safe to call any number of times: xp_rewarded_level and
    shards_rewarded_level remember the payouts.
    """
    level = xp.level_progress(int(getattr(session, "xp_total", 0) or 0)).level
    paid = int(getattr(session, "xp_rewarded_level", 1) or 1)
    shards = level_up_shards(session, level)
    if level <= paid:
        return None
    coins = xp.coins_for_levels(paid, level)
    session.money.add(coins)
    session.xp_rewarded_level = level
    return LevelUp(paid, level, coins, shards)


def achievement_xp(session, key) -> int:
    """Give an unlock key's XP the first time; nothing for a key already paid."""
    paid = session.xp_achievements
    if key in paid:
        return 0
    amount = xp.xp_for_achievement_key(key)
    if amount <= 0:
        return 0
    paid.add(key)
    return add_xp(session, amount)


def _fixed_level_id(key):
    """A records key (an int, or digits saved as text) as a level id, else None."""
    if isinstance(key, bool):
        return None
    if isinstance(key, int):
        return key
    text = str(key)
    return int(text) if text.lstrip("-").isdigit() else None


def backfill_xp(session) -> bool:
    """Give the XP that progress from before XP existed has earned. True if any was given.

    A fixed level with a best time but no counted clear counts one clear and
    gives its first-clear XP; a cleared daily-challenge day with no XP-paid
    clear counts one and gives XP_DAILY (no streak bonus); every known unlock
    key not paid yet gives its XP; then the coins of every level reached are
    paid (the levels only this backfilled XP reached pay no chest shards:
    old progress is never paid in shards). Random maps are not
    backfilled (nobody knows how many there were). Nothing here pops up or
    touches the win stats, and running it again gives nothing more.
    """
    from .achievements import campaign_level_ids
    campaign = set(campaign_level_ids())
    before = int(getattr(session, "xp_total", 0) or 0)
    counts = session.fixed_clear_counts
    for key in list((getattr(session, "records", None) or {}).keys()):
        level_id = _fixed_level_id(key)
        base = fixed_level_base_xp(level_id)
        if level_id not in campaign or base is None or counts.get(level_id, 0) > 0:
            continue
        counts[level_id] = 1
        add_xp(session, base)
    for record in (getattr(session, "daily_records", None) or {}).values():
        if record.get("cleared") is True and not record.get("xp_clears"):
            record["xp_clears"] = 1
            add_xp(session, config.XP_DAILY)
    for key in list((getattr(session, "achievements", None) or {}).keys()):
        achievement_xp(session, key)
    _skip_backfilled_shards(session, before)
    paid = pay_level_ups(session) is not None
    return paid or session.xp_total != before


def _skip_backfilled_shards(session, before):
    """Levels that only the backfilled XP reached are old progress: no shards for them.

    Levels already reached with ``before`` XP keep their shards (paid by
    pay_level_ups as usual); the ones above are marked paid without any.
    """
    level_before = xp.level_progress(before).level
    level_now = xp.level_progress(int(getattr(session, "xp_total", 0) or 0)).level
    if level_now <= level_before:
        return
    level_up_shards(session, level_before)
    paid = int(getattr(session, "shards_rewarded_level", 1) or 1)
    session.shards_rewarded_level = max(paid, level_now)


def announce_level_up(manager, level_up):
    """Pop up a level up (with the achievement sound unless it joined a popup still up).

    The backfill never calls this: levels from old progress pop nothing.
    """
    if level_up is None:
        return
    toasts = getattr(manager, "toasts", None)
    if toasts is None or not toasts.push_level_up(level_up.to_level, level_up.coins,
                                                   getattr(level_up, "shards", 0)):
        return
    try:
        manager.audio.play("achievement")
    except Exception:           # noqa: BLE001 - sound is optional
        pass
