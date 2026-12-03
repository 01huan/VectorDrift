"""Hover notes shown while playing: what is under the mouse, and what it does.

The rules live in ``object_guide`` (tested here without pygame); the scene
test checks that the same circles are resolved through its camera and that
drawing the note is harmless.  Tutorial scenes have their own element guide
and are deliberately not part of this feature.
"""

from dataclasses import replace

import pygame
import pytest

from vector_drift import config, i18n
from vector_drift.data_models import HoleSpec, LevelSpec, ObstacleSpec, PickupSpec
from vector_drift.object_guide import (
    CHECKPOINT_GUIDE, HOLE_GUIDE, LAUNCH_GUIDE, PICKUP_GUIDES, PLANET_GUIDE,
    ROCK_GUIDE, find_hover, hover_candidates,
)
from vector_drift.pickups import PickupState


def _level(**kwargs):
    fields = dict(id=1, name="Test", start=(-7.0, 0.0), target_center=(7.0, 0.0),
                  target_radius=1.0, ship_id="ship01")
    fields.update(kwargs)
    return LevelSpec(**fields)


# --- data ---------------------------------------------------------------------
def test_every_pickup_effect_has_a_hover_note():
    from vector_drift import pickups
    assert set(PICKUP_GUIDES) == set(pickups.EFFECTS)
    for entry in PICKUP_GUIDES.values():
        assert entry.name and entry.text


def test_notes_are_translated_like_the_rest_of_the_ui(monkeypatch):
    assert i18n.translate(PLANET_GUIDE.name) == PLANET_GUIDE.name   # English by default
    monkeypatch.setattr(i18n._preferences, "language", "zh-TW")
    assert i18n.translate(PLANET_GUIDE.name) == "星球"
    assert i18n.translate(PICKUP_GUIDES["shockwave"].name) == "震波"
    # The Rock text is the very one the tutorial's element guide uses.
    assert i18n.translate(ROCK_GUIDE.text) == "岩石會彈開飛船，反彈後會保持速率。"


# --- hit rules ----------------------------------------------------------------
def test_rocks_pickups_holes_target_and_launch_pad_are_hoverable():
    level = _level(obstacles=(ObstacleSpec((0.0, 0.0), 0.8),))
    pickups = [PickupState.from_spec(PickupSpec((3.0, 0.0), 0.45, "shield"))]
    holes = [HoleSpec.from_centers((-3.0, 0.0), (4.0, 0.0), 0.5)]
    candidates = hover_candidates(level, pickups, holes, launch=(-7.0, 0.0))

    for point, entry in (
        ((0.0, 0.0), ROCK_GUIDE),
        ((3.0, 0.0), PICKUP_GUIDES["shield"]),
        ((-3.0, 0.0), HOLE_GUIDE),
        ((4.0, 0.0), HOLE_GUIDE),
        ((7.0, 0.0), PLANET_GUIDE),
        ((-7.0, 0.0), LAUNCH_GUIDE),
    ):
        hit = find_hover(point, candidates)
        assert hit is not None and hit.entry is entry


def test_consumed_pickups_and_destroyed_rocks_are_not_hoverable():
    level = _level(obstacles=(ObstacleSpec((0.0, 0.0), 0.8),))
    pickup = PickupState.from_spec(PickupSpec((3.0, 0.0), 0.45, "money"))
    pickup.consumed = True
    candidates = hover_candidates(level, [pickup], (), launch=(-7.0, 0.0))
    assert find_hover((3.0, 0.0), candidates) is None
    cleared = hover_candidates(replace(level, obstacles=()), [], (), launch=(-7.0, 0.0))
    assert find_hover((0.0, 0.0), cleared) is None


def test_the_target_is_a_checkpoint_until_the_final_section():
    level = _level()
    assert find_hover((7.0, 0.0), hover_candidates(level, [], (), index=0, section_total=3)).entry \
        is CHECKPOINT_GUIDE
    assert find_hover((7.0, 0.0), hover_candidates(level, [], (), index=2, section_total=3)).entry \
        is PLANET_GUIDE


def test_section_start_checkpoint_uses_its_drawn_radius():
    level = _level()
    # From section 2 on, the pad is the checkpoint just reached: it is drawn
    # with the previous target's radius, not the small start-marker radius.
    candidates = hover_candidates(level, [], (), launch=(-7.0, 0.0), index=1,
                                  section_total=2, start_radius=0.45, checkpoint_radius=1.2)
    hit = find_hover((-5.9, 0.0), candidates)   # 1.1 m out: inside 1.2, outside 0.45
    assert hit is not None and hit.entry is LAUNCH_GUIDE

    # After a time-out resume the ship starts away from that checkpoint.
    resumed = hover_candidates(level, [], (), launch=(-4.0, 0.0), index=1,
                               section_total=2, start_radius=0.45, checkpoint_radius=1.2)
    assert find_hover((-7.0, 0.0), resumed).entry is CHECKPOINT_GUIDE
    assert find_hover((-4.0, 0.0), resumed).entry is LAUNCH_GUIDE


def test_tolerance_and_overlap_priority():
    candidates = hover_candidates(_level(obstacles=(ObstacleSpec((0.0, 0.0), 0.4),)), [], ())
    assert find_hover((0.44, 0.0), candidates) is None
    assert find_hover((0.44, 0.0), candidates, 0.1).entry is ROCK_GUIDE
    # A pickup is more specific than a rock if both circles contain the point.
    overlap = hover_candidates(
        _level(obstacles=(ObstacleSpec((0.0, 0.0), 1.0),)),
        [PickupState.from_spec(PickupSpec((0.0, 0.0), 0.45, "life"))], (),
    )
    assert find_hover((0.0, 0.0), overlap).entry is PICKUP_GUIDES["life"]


def test_bad_coordinates_are_ignored():
    candidates = hover_candidates(
        _level(obstacles=(ObstacleSpec((float("nan"), 0.0), 1.0),)), [], (),
        launch=(float("inf"), 0.0),
    )
    assert find_hover((0.0, 0.0), candidates) is None
    assert find_hover((float("nan"), 0.0), candidates) is None
    assert find_hover(None, candidates) is None


# --- the game scene -----------------------------------------------------------
pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    from types import SimpleNamespace
    from vector_drift.scenes.base import SceneManager
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _scene():
    from vector_drift.scenes.game import GameScene
    manager = _manager()
    manager.session.level_id = 1
    manager.session.fx_text = "0"
    manager.session.fy_text = "0"
    scene = GameScene(manager)
    scene.level = _level(
        obstacles=(ObstacleSpec((0.0, 0.0), 0.8),),
        pickups=(PickupSpec((3.0, 0.0), 0.45, "shockwave"),),
        holes=(HoleSpec.from_centers((-3.0, 0.0), (4.0, 0.0), 0.5),),
    )
    scene._load_section_props()
    scene.launch_pos = scene.level.start
    return scene


def _point_at(scene, world):
    scene._mouse_pos = tuple(round(v) for v in scene.camera.to_screen(*world))


def test_scene_resolves_the_object_under_the_mouse():
    scene = _scene()
    for world, name in (
        ((0.0, 0.0), "Rock"),
        ((3.0, 0.0), "Shockwave"),
        ((-3.0, 0.0), "Black / white hole"),
        ((7.0, 0.0), "Planet"),
        ((-7.0, 0.0), "Launch point"),
    ):
        _point_at(scene, world)
        hit = scene._hovered_object()
        assert hit is not None and hit.entry.name == name


def test_scene_ignores_the_panel_and_suppresses_notes_for_modals():
    scene = _scene()
    _point_at(scene, (0.0, 0.0))
    assert scene._hovered_object() is not None
    scene._mouse_pos = (10, config.WINDOW_H // 2)     # the left panel, not the map
    assert scene._hovered_object() is None

    _point_at(scene, (0.0, 0.0))
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    calls = []
    resolve = scene._hovered_object

    def counted():
        calls.append(1)
        return resolve()

    scene._hovered_object = counted
    scene.draw(surface)                               # the note is drawn on top
    assert calls
    for attr in ("pause_menu", "hint_popup", "ai_popup", "daily_popup", "lab_popup"):
        calls.clear()
        setattr(scene, attr, object())
        scene._draw_object_tooltip(surface)            # a modal owns the screen
        assert not calls, attr
        setattr(scene, attr, False if attr == "ai_popup" else None)


def test_scene_uses_the_real_checkpoint_radius_on_later_sections():
    from vector_drift.data_models import SectionSpec, multi_section_level, section_level
    scene = _scene()
    sections = (
        SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0), target_radius=1.2),
        SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0), target_radius=1.0),
    )
    scene.full_level = multi_section_level(1, "Test", "ship01", sections)
    scene.level = section_level(scene.full_level, 1)
    scene.section_index = 1
    scene._load_section_props()
    scene.launch_pos = scene.level.start
    _point_at(scene, (-5.9, 0.0))
    hit = scene._hovered_object()
    assert hit is not None and hit.entry is LAUNCH_GUIDE


def test_scene_handles_a_mouse_that_never_moved():
    scene = _scene()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)                               # _mouse_pos == (-1, -1)
    assert scene._hovered_object() is None
