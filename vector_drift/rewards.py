"""Daily check-in and chest rewards: drawing one from a pool.

A pool is a table of (kind, amount, weight) entries in config.py
(CHECKIN_REWARDS, CHEST_REWARDS); the weights are whole percent. Every draw
takes an optional ``rng`` (a random.Random) so tests can fix the outcome.

No pygame and no scenes here: the screens only show what these return.
"""

import random
from dataclasses import dataclass

KINDS = ("coins", "shards", "abilities", "xp")


@dataclass(frozen=True)
class Reward:
    """One reward: ``amount`` of ``kind``."""
    kind: str
    amount: int


def _rng(rng):
    return rng if rng is not None else random


def pick_entry(table, rng=None):
    """One (kind, amount, weight) entry of ``table``, chosen by its weight."""
    total = sum(entry[2] for entry in table)
    if total <= 0:
        raise ValueError("a reward pool needs a positive total weight")
    roll = _rng(rng).randrange(total)
    for entry in table:
        roll -= entry[2]
        if roll < 0:
            return entry
    raise AssertionError("unreachable: the roll is below the total weight")


def roll_reward(table, rng=None):
    """Draw one Reward from ``table``."""
    kind, amount, _weight = pick_entry(table, rng)
    return Reward(kind, amount)
