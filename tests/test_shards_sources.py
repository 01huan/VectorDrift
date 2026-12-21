"""Where chest shards do not come from: the tutorial, custom and community maps,
and the clear of a fixed level or a random map itself (only its level ups pay shards)."""

import pytest

from tests.test_progression import (_arrive, _manager, _plain_level, _reach, _scene,
                                    _win, no_achievements, no_solver)  # noqa: F401
from vector_drift import config

pytestmark = pytest.mark.usefixtures("pygame_display", "no_solver", "no_achievements")


def _no_shards(manager):
    session = manager.session
    assert session.chest_shards == 0
    assert session.chests_ready == 0
    assert "daily_shards" not in (session.stats or {})


def _no_level_ups(manager):
    """Level ups pay shards on their own: keep them out of the way."""
    manager.session.shards_rewarded_level = 999
    return manager


def test_a_tutorial_clear_pays_no_shards():
    from vector_drift.scenes.tutorial_basics import BasicsScene
    manager = _manager()
    scene = BasicsScene(manager, 0)
    manager.switch(scene)
    _reach(scene)
    assert scene.done
    _no_shards(manager)


def test_a_tutorial_demo_screen_clear_pays_no_shards():
    from vector_drift.scenes.tutorial_play import TutorialGameScene
    manager = _manager()
    scene = TutorialGameScene(manager, _plain_level(1))
    manager.switch(scene)
    _reach(scene)
    _no_shards(manager)


def test_a_custom_level_clear_pays_no_shards():
    from vector_drift import data
    manager = _manager()
    data.register_custom_level(_plain_level(1000))
    manager.session.custom_level_ids.add(1000)
    manager.session.level_source = "custom"
    _arrive(_scene(1000, manager))
    _no_shards(manager)


def test_a_community_level_clear_pays_no_shards():
    from vector_drift import data
    manager = _manager()
    level_id = data.community_level_id("row-for-shards")
    data.register_community_level(_plain_level(level_id))
    manager.session.level_source = "community"
    _arrive(_scene(level_id, manager))
    _no_shards(manager)


def test_a_fixed_level_clear_pays_shards_only_through_level_ups():
    manager = _no_level_ups(_manager())
    _win(_scene(1, manager))
    assert manager.session.xp_total > 0
    _no_shards(manager)


def test_a_random_map_clear_pays_shards_only_through_level_ups():
    from vector_drift.level_presets import RANDOM_LEVEL_ID
    manager = _no_level_ups(_manager())
    _arrive(_scene(RANDOM_LEVEL_ID, manager, seed=123))
    assert manager.session.xp_total == config.XP_RANDOM_MAP
    _no_shards(manager)


def test_the_same_fixed_clear_with_a_level_up_pays_its_level_shards():
    manager = _manager()
    _win(_scene(1, manager))                       # 100 XP: Lv 1 -> Lv 2
    assert manager.session.chest_shards == config.SHARDS_PER_LEVEL_UP
