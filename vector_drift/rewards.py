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
    """One reward: ``amount`` of ``kind``.

    An "abilities" reward also carries the ability id of each one drawn
    (``abilities``, ``amount`` of them; the same id may come up again).
    """
    kind: str
    amount: int
    abilities: tuple = ()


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


def ability_pool():
    """Ids of every consumable ability, in registry order.

    Read from abilities.ABILITIES on every call, so an ability added to or
    removed from the registry joins or leaves the draws by itself.
    """
    from .abilities import ABILITIES
    return [aid for aid, ability in ABILITIES.items() if ability.consumable]


def roll_abilities(count, rng=None, pool=None):
    """``count`` ability ids, each drawn on its own with every id equally likely.

    ``pool`` defaults to ability_pool(); an empty pool draws nothing.
    """
    pool = list(ability_pool() if pool is None else pool)
    if not pool:
        return ()
    rng = _rng(rng)
    return tuple(rng.choice(pool) for _ in range(max(0, int(count))))


def roll_reward(table, rng=None):
    """Draw one Reward from ``table``; an "abilities" reward also draws its abilities."""
    kind, amount, _weight = pick_entry(table, rng)
    if kind == "abilities":
        return Reward(kind, amount, roll_abilities(amount, rng))
    return Reward(kind, amount)
