"""Chest shards and chests: collecting shards, turning them into chests, opening chests.

Every SHARDS_PER_CHEST shards become one chest waiting on the level select
(session.chests_ready); the shards left over stay in session.chest_shards.
Opening a chest draws from CHEST_REWARDS. Pure rules on the Session: no
pygame, no scenes.
"""

from . import config


def _count(value):
    """A stored count as a non-negative int (anything broken counts 0)."""
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def daily_clear_shards(session, day):
    """``day``'s daily map was cleared: its first clear pays SHARDS_DAILY_FIRST_CLEAR shards.

    Kept in the day's record (shards_paid), so clearing the day again, even
    after a restart, pays nothing more. A clear after paying for the day's
    answer pays like any other. Returns the shards paid (0 when already paid).
    """
    from .daily_records import get_record
    record = get_record(session, day, create=True)
    if record.get("shards_paid"):
        return 0
    record["shards_paid"] = True
    add_shards(session, config.SHARDS_DAILY_FIRST_CLEAR)
    return config.SHARDS_DAILY_FIRST_CLEAR


def settle_shards(session):
    """Turn every full set of SHARDS_PER_CHEST shards into a waiting chest.

    Returns how many chests that made (0 when the shards are short of one).
    """
    chests, left = divmod(_count(getattr(session, "chest_shards", 0)), config.SHARDS_PER_CHEST)
    session.chest_shards = left
    session.chests_ready = _count(getattr(session, "chests_ready", 0)) + chests
    return chests


def add_shards(session, amount):
    """Add ``amount`` shards; returns the chests they completed."""
    session.chest_shards = _count(getattr(session, "chest_shards", 0)) + max(0, int(amount))
    return settle_shards(session)


def open_chest(session, rng=None, save=None):
    """Open one waiting chest: draw from CHEST_REWARDS, pay it out, save.

    The draw happens here, when the chest is opened, never earlier. ``save``
    (called with no arguments) writes the session once the reward is paid.
    Returns the rewards.Reward, or None when no chest is waiting.
    """
    from . import rewards
    if _count(getattr(session, "chests_ready", 0)) <= 0:
        return None
    reward = rewards.roll_reward(config.CHEST_REWARDS, rng)
    rewards.apply_reward(session, reward)
    session.chests_ready = _count(session.chests_ready) - 1
    session.chests_opened = _count(getattr(session, "chests_opened", 0)) + 1
    if save is not None:
        save()
    return reward


def open_all(session, rng=None, save=None):
    """Open every waiting chest, one draw each, and save once at the end.

    Returns (the rewards.Reward of each chest, their rewards.RewardTotal);
    with no chest waiting, ([], an empty total) and nothing is saved.
    """
    from .rewards import total_of
    draws = []
    while _count(getattr(session, "chests_ready", 0)) > 0:
        draws.append(open_chest(session, rng))
    if draws and save is not None:
        save()
    return draws, total_of(draws)
