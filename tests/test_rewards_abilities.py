"""Drawing the abilities of an "abilities" reward (rewards.roll_abilities)."""

import random
from collections import Counter

import pygame

from vector_drift import abilities, config, rewards
from vector_drift.abilities import Ability


def test_pool_is_every_consumable_ability_in_the_registry():
    assert rewards.ability_pool() == [aid for aid, ability in abilities.ABILITIES.items()
                                      if ability.consumable]
    assert len(rewards.ability_pool()) == len(abilities.ABILITIES) > 0


def test_pool_follows_the_registry(monkeypatch):
    extra = Ability(id="ability_test_extra", name="Extra", key="J", key_code=pygame.K_j,
                    description="", price=1)
    passive = Ability(id="ability_test_passive", name="Passive", key="K", key_code=pygame.K_k,
                      description="", price=1, consumable=False)
    monkeypatch.setitem(abilities.ABILITIES, extra.id, extra)
    monkeypatch.setitem(abilities.ABILITIES, passive.id, passive)
    pool = rewards.ability_pool()
    assert extra.id in pool
    assert passive.id not in pool
    monkeypatch.delitem(abilities.ABILITIES, "ability_blink")
    assert "ability_blink" not in rewards.ability_pool()


def test_count_abilities_drawn_each_from_the_pool():
    drawn = rewards.roll_abilities(5, random.Random(3))
    assert len(drawn) == 5
    assert set(drawn) <= set(rewards.ability_pool())


def test_draws_are_independent_and_can_repeat():
    rng = random.Random(7)
    assert any(len(set(rewards.roll_abilities(3, rng))) < 3 for _ in range(200))


def test_every_ability_equally_likely():
    rng = random.Random(42)
    pool = rewards.ability_pool()
    n = 70_000
    counts = Counter(rewards.roll_abilities(n, rng))
    for aid in pool:
        assert abs(counts[aid] / n - 1 / len(pool)) < 0.01, aid


def test_empty_pool_draws_nothing():
    assert rewards.roll_abilities(3, random.Random(1), pool=[]) == ()


def test_abilities_reward_carries_its_draws():
    rng = random.Random(11)
    for _ in range(300):
        reward = rewards.roll_reward(config.CHEST_REWARDS, rng)
        if reward.kind == "abilities":
            assert len(reward.abilities) == reward.amount
        else:
            assert reward.abilities == ()
