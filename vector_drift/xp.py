"""Experience points and player levels: pure formulas.

Only numbers in, numbers out -- nothing here touches the Session, pygame or
the saves. The values live in config.py (XP_* and LEVEL_* constants).
"""

import math
from dataclasses import dataclass

from . import config


def xp_for_clear(base: int, k: int) -> int:
    """XP for the ``k``-th clear (k >= 1) of a source worth ``base`` the first time.

    Integer division on purpose: round() rounds halves to even, so the
    direction would change from one value to the next.
    """
    if k < 1:
        raise ValueError(f"clear count must be at least 1, got {k}")
    return max(1, base // k)


def daily_streak_bonus(streak: int) -> int:
    """Extra XP a day's first clear gets for a streak of ``streak`` days (today included)."""
    days = min(max(1, streak), config.XP_DAILY_STREAK_CAP)
    return config.XP_DAILY_STREAK_STEP * (days - 1)


def daily_clear_xp(k: int, streak: int) -> int:
    """XP for the ``k``-th clear (k >= 1) of one day's daily map.

    The first clear gets XP_DAILY plus the streak bonus (``streak``: days
    cleared in a row with that day included; below 1 counts as 1). Later
    clears that day decay like any other source and get no bonus.
    """
    if k < 1:
        raise ValueError(f"clear count must be at least 1, got {k}")
    if k == 1:
        return config.XP_DAILY + daily_streak_bonus(streak)
    return xp_for_clear(config.XP_DAILY, k)


@dataclass(frozen=True)
class LevelProgress:
    """Where a total XP puts the player."""
    level: int      # current level (starts at 1)
    into: int       # XP gathered inside this level
    needed: int     # XP this level needs to reach the next one


def xp_to_next(level: int) -> int:
    """XP needed to go from ``level`` to ``level + 1``."""
    if level < 1:
        raise ValueError(f"level must be at least 1, got {level}")
    return config.XP_LEVEL_FIRST + config.XP_LEVEL_STEP * (level - 1)


def _xp_to_reach(levels_reached: int) -> int:
    """XP needed to have reached ``levels_reached`` levels past level 1."""
    n = max(0, int(levels_reached))
    return n * config.XP_LEVEL_FIRST + config.XP_LEVEL_STEP * n * (n - 1) // 2


def level_progress(total_xp: int) -> LevelProgress:
    """The level reached with ``total_xp`` and the progress inside it."""
    if total_xp < 0:
        raise ValueError(f"total XP cannot be negative, got {total_xp}")
    first, step = config.XP_LEVEL_FIRST, config.XP_LEVEL_STEP
    if step <= 0:
        n = total_xp // first if first > 0 else 0
    else:
        # Largest n with _xp_to_reach(n) <= total, from the quadratic's
        # integer square root (exact for any total, O(1) even for a corrupt
        # cloud value of 1e18 that the old loop would have walked forever).
        b = 2 * first - step
        n = max(0, (math.isqrt(b * b + 8 * step * total_xp) - b) // (2 * step))
        while _xp_to_reach(n + 1) <= total_xp:
            n += 1
        while n > 0 and _xp_to_reach(n) > total_xp:
            n -= 1
    level = n + 1
    return LevelProgress(level, total_xp - _xp_to_reach(n), xp_to_next(level))


def coins_for_levels(from_level: int, to_level: int) -> int:
    """Coins for reaching every level after ``from_level`` up to ``to_level``.

    Each level from 2 up pays LEVEL_UP_COINS, and every multiple of
    LEVEL_MILESTONE_EVERY pays LEVEL_MILESTONE_COINS on top. Nothing when
    ``to_level <= from_level``.
    """
    start = max(from_level, 1) + 1
    if to_level < start:
        return 0
    count = to_level - start + 1
    coins = config.LEVEL_UP_COINS * count
    every = config.LEVEL_MILESTONE_EVERY
    if every > 0:
        coins += config.LEVEL_MILESTONE_COINS * (to_level // every - (start - 1) // every)
    return coins


def xp_for_achievement_key(key) -> int:
    """XP for one achievement unlock key: a single id or "<id>.<tier>".

    A key achievements.split_key does not know (a deleted achievement, the
    untiered form from before the tiers) is worth nothing.
    """
    from .achievements import split_key
    achievement, tier = split_key(key)
    if achievement is None:
        return 0
    if tier:
        return config.XP_ACHIEVEMENT_TIERS[tier - 1]
    return config.XP_ACHIEVEMENT_SINGLE
