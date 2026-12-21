"""Daily check-in and chest rewards: drawing one from a pool.

A pool is a table of (kind, amount, weight) entries in config.py
(CHECKIN_REWARDS, CHEST_REWARDS); the weights are whole percent. Every draw
takes an optional ``rng`` (a random.Random) so tests can fix the outcome.

No pygame and no scenes here: the screens only show what these return.
Paying a reward out (apply_reward) changes the Session; saving it is the
caller's job.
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


@dataclass(frozen=True)
class RewardTotal:
    """Rewards added up: what several draws (or one) pay out, shown as one card.

    ``abilities`` holds (ability id, count) pairs, one per kind of ability,
    in registry order (ids no longer registered come last).
    """
    coins: int = 0
    shards: int = 0
    xp: int = 0
    abilities: tuple = ()


def total_of(draws):
    """The RewardTotal of ``draws`` (Reward objects): amounts added, abilities merged by kind."""
    sums = {"coins": 0, "shards": 0, "xp": 0}
    counts = {}
    for reward in draws:
        if reward.kind == "abilities":
            for aid in reward.abilities:
                counts[aid] = counts.get(aid, 0) + 1
        elif reward.kind in sums:
            sums[reward.kind] += reward.amount
    order = {aid: i for i, aid in enumerate(ability_pool())}
    merged = tuple(sorted(counts.items(), key=lambda item: order.get(item[0], len(order))))
    return RewardTotal(sums["coins"], sums["shards"], sums["xp"], merged)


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


def _count(value):
    """A stored count as a non-negative int (anything broken counts 0)."""
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def add_ability_charges(session, ability_ids):
    """One more use of each id in ``ability_ids`` (an id listed twice gets two)."""
    charges = getattr(session, "ability_charges", None)
    charges = charges if isinstance(charges, dict) else {}
    for aid in ability_ids:
        charges[aid] = _count(charges.get(aid, 0)) + 1
    session.ability_charges = charges


def apply_reward(session, reward):
    """Pay ``reward`` out to ``session``.

    Coins go to the balance, shards to the chest shards (a full set becomes
    a chest, see chests.add_shards), abilities to
    ability_charges, XP through progression like every other XP source (so it
    pays the coins of any level it reaches). Returns the progression.LevelUp
    that XP reached, else None; the caller announces it and saves.
    """
    if reward.kind == "coins":
        session.money.add(reward.amount)
    elif reward.kind == "shards":
        from .chests import add_shards
        add_shards(session, reward.amount)
    elif reward.kind == "abilities":
        add_ability_charges(session, reward.abilities)
    elif reward.kind == "xp":
        from . import progression
        progression.add_xp(session, reward.amount)
        return progression.pay_level_ups(session)
    else:
        raise ValueError(f"unknown reward kind {reward.kind!r}")
    return None


def reward_to_saved(reward):
    """``reward`` as a plain dict for the save (rewards.clean_saved_reward reads it back)."""
    saved = {"kind": reward.kind, "amount": reward.amount}
    if reward.kind == "abilities":
        saved["abilities"] = list(reward.abilities)
    return saved


def clean_saved_reward(raw):
    """A reward as saved (a dict), with every broken part dropped.

    Gives {} when nothing usable is left: the day it belongs to still counts
    as checked in, it just has no reward to show.
    """
    if not isinstance(raw, dict):
        return {}
    kind, amount = raw.get("kind"), raw.get("amount")
    if kind not in KINDS or isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return {}
    clean = {"kind": kind, "amount": amount}
    if kind == "abilities":
        ids = raw.get("abilities")
        clean["abilities"] = [aid for aid in (ids if isinstance(ids, list) else ())
                              if isinstance(aid, str)]
    return clean
