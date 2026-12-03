"""The shockwave pickup's explosion effect.

The rules destroy the obstacles and report the blast radius; presentation
must make that blast obvious on the map and show how far it reached. These
tests cover the whole path (rule event -> scene effect -> drawn pixels) and
the sprite's safety on bad input.
"""
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, sprites
from vector_drift.data import SectionSpec, multi_section_level
from vector_drift.pickups import SHOCKWAVE_BLAST_RADIUS, PickupState, shockwave_effect
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")

CALM = multi_section_level(
    id=96, name="Blast", ship_id="ship01", lives=3,
    sections=(
        SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0), time_limit=10.0),
        SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0)),
    ),
)
WHERE = (2.0, 1.5)


@pytest.fixture(autouse=True)
def fake_levels(monkeypatch):
    real = game_module.get_level
    monkeypatch.setattr(game_module, "get_level",
                        lambda lid, seed=None: CALM if lid == CALM.id else real(lid, seed=seed))


def _scene():
    manager = SceneManager(SimpleNamespace(
        play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
        stop_loop=lambda *a, **k: None, toggle_mute=lambda: None))
    manager.session.level_id = CALM.id
    manager.session.fx_text, manager.session.fy_text = "0", "0"
    scene = GameScene(manager)
    manager.switch(scene)
    scene._try_launch()
    assert scene.state == FLIGHT
    return scene


class _Ctx:
    """Minimal ctx for shockwave_effect (no obstacles around)."""

    hull_radius = 0.0
    obstacle_specs = []
    obstacles = ()


def _take_real_shockwave(scene):
    event = shockwave_effect(PickupState(WHERE, 0.45, kind="shockwave"), _Ctx())
    scene.flight._apply_pickup_events([event])
    scene.flight.pickup_events.append(event)
    scene._drain_pickup_events()
    return event


def _plot_pixels(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene._draw_plot(surface)
    return pygame.surfarray.array3d(surface)


# --- the event -> effect path ------------------------------------------------

def test_shockwave_effect_carries_the_rules_blast_radius():
    scene = _scene()
    _take_real_shockwave(scene)
    assert len(scene.pickup_fx.effects) == 1        # still one effect: no lifecycle changes
    effect = scene.pickup_fx.effects[0]
    assert (effect.style, effect.kind) == ("burst", "shockwave")
    assert effect.center == WHERE
    assert effect.blast_radius == SHOCKWAVE_BLAST_RADIUS


def test_shockwave_without_a_radius_still_uses_the_rule_default():
    scene = _scene()
    event = {"kind": "shockwave", "center": WHERE, "destroyed": []}
    scene.flight.pickup_events.append(event)
    scene._drain_pickup_events()
    assert scene.pickup_fx.effects[0].blast_radius == SHOCKWAVE_BLAST_RADIUS


def test_other_pickups_do_not_get_a_blast():
    scene = _scene()
    event = {"kind": "shield", "center": WHERE}
    scene.flight.pickup_events.append(event)
    scene._drain_pickup_events()
    assert scene.pickup_fx.effects[0].blast_radius == 0.0


def test_blast_radius_in_a_bad_event_is_replaced_by_the_default():
    scene = _scene()
    for bad in (float("nan"), float("inf"), -3.0, "nope"):
        event = {"kind": "shockwave", "center": WHERE, "blast_radius": bad}
        scene.flight.pickup_events.append(event)
        scene._drain_pickup_events()
    assert len(scene.pickup_fx.effects) == 4
    assert all(e.blast_radius == SHOCKWAVE_BLAST_RADIUS for e in scene.pickup_fx.effects)


def test_blast_ends_with_the_burst():
    scene = _scene()
    _take_real_shockwave(scene)
    scene.pickup_fx.update(1.0)
    assert not scene.pickup_fx.effects


# --- the drawn blast --------------------------------------------------------

def test_blast_is_drawn_out_to_its_range_in_the_game():
    scene = _scene()
    bare = _plot_pixels(scene)
    _take_real_shockwave(scene)
    with_blast = _plot_pixels(scene)
    changed = (with_blast != bare).any(axis=2)
    sx, sy = (round(v) for v in scene.camera.to_screen(*WHERE))
    r = round(scene.camera.length(SHOCKWAVE_BLAST_RADIUS))
    assert changed[sx - 3:sx + 4, sy - 3:sy + 4].any()       # the flash at the centre
    assert changed[sx + r - 2:sx + r + 3, sy].any()          # the full blast range
    assert not changed[sx + r + 30, sy]                      # nothing beyond the range


def test_blast_front_expands_towards_the_full_range():
    def lit_at(progress, distance):
        surface = pygame.Surface((240, 240))
        surface.fill((0, 0, 0))
        sprites.draw_shockwave_blast(surface, (120, 120), 80.0, 0.0, progress)
        return surface.get_at((120 + distance, 120))[:3] != (0, 0, 0)

    assert not lit_at(0.1, 76)      # still a small blast early on
    assert lit_at(0.9, 76)          # nearly at the full 80 px range later


def test_blast_marks_the_full_range_from_the_start():
    surface = pygame.Surface((240, 240))
    surface.fill((0, 0, 0))
    sprites.draw_shockwave_blast(surface, (120, 120), 80.0, 0.0, 0.25)
    assert surface.get_at((200, 120))[:3] != (0, 0, 0)       # 80 px = the range
    assert surface.get_at((220, 120))[:3] == (0, 0, 0)       # 100 px = outside it


@pytest.mark.parametrize("center, radius, progress", [
    ((float("nan"), 120.0), 80.0, 0.5),
    ((120.0, 120.0), float("inf"), 0.5),
    ((120.0, 120.0), 80.0, float("nan")),
    (("x", 120.0), 80.0, 0.5),
    ((120.0, 120.0), -80.0, 0.5),
    ((120.0, 120.0), 80.0, 1.0),
])
def test_bad_blast_input_never_draws_or_raises(center, radius, progress):
    surface = pygame.Surface((240, 240))
    surface.fill((0, 0, 0))
    before = pygame.surfarray.array3d(surface).copy()
    sprites.draw_shockwave_blast(surface, center, radius, 0.0, progress)
    assert (pygame.surfarray.array3d(surface) == before).all()
