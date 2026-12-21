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
