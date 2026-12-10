"""Every ability sounds like itself: its own registered, generated sound."""

from vector_drift import config
from vector_drift.abilities import ABILITIES
from vector_drift.audio import SOUND_SLOTS


def test_no_two_abilities_share_a_sound():
    sounds = [ability.sound for ability in ABILITIES.values()]
    assert len(sounds) == len(set(sounds))


def test_every_ability_sound_is_a_slot_with_a_file():
    for ability in ABILITIES.values():
        assert ability.sound in SOUND_SLOTS, ability.id
        assert (config.ASSETS_DIR / "sounds" / f"{ability.sound}.wav").is_file(), ability.id
