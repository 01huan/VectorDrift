"""The replay viewer replays the shockwave's explosion, not just its result.

The live game draws an expanding blast when a shockwave destroys obstacles;
the replay rebuilds it from the re-simulated, time-stamped pickup events so
the same blast is visible while playing (and again when seeking back).
"""
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.pickups import SHOCKWAVE_BLAST_RADIUS
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.replay import ReplayScene

pytestmark = pytest.mark.usefixtures("pygame_display")

WHERE = (2.0, 1.0)


def _scene():
    audio = SimpleNamespace(
        play=lambda *a, **k: None, set_music=lambda *a, **k: None,
        start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None,
        toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.session.replays = [{
        "level_id": 1, "ship_id": "ship01", "fx_text": "0", "fy_text": "0",
        "outcome": "timeout", "seed": 123,
        "frames": [
            {"t": 0.0, "x": -7.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
            {"t": 2.0, "x": -6.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        ],
    }]
    scene = ReplayScene(manager)
    # Keep the manually supplied events stable across draw(); the sync itself
    # is covered by the replay data tests, this file covers presentation.
    scene._sync_pickups_to_current = lambda: None
    scene.player.index = 0
    scene._playback_time = 0.6
    return scene


def _pixels(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return pygame.surfarray.array3d(surface)


def _event(t=0.5, radius=SHOCKWAVE_BLAST_RADIUS, **extra):
    return {"kind": "shockwave", "center": WHERE, "blast_radius": radius,
            "destroyed": [], "t": t, **extra}


def test_replay_draws_the_blast_at_its_range():
    scene = _scene()
    baseline = _pixels(scene)
    scene._pickup_sync_events = (_event(),)
    with_blast = _pixels(scene)
    changed = (with_blast != baseline).any(axis=2)
    sx, sy = (round(v) for v in scene._viewport.to_screen(*WHERE))
    r = round(scene._viewport.length(SHOCKWAVE_BLAST_RADIUS))
    assert changed[sx - 3:sx + 4, sy - 3:sy + 4].any()       # central flash
    assert changed[sx + r - 2:sx + r + 3, sy].any()          # blast range
    assert not changed[sx + r + 30, sy]                      # nothing beyond it


def test_replay_blast_shows_only_during_its_lifetime_and_again_on_seek():
    scene = _scene()
    scene._pickup_sync_events = (_event(),)
    during = _pixels(scene)
    scene._playback_time = 1.2                               # 0.7 s after the blast
    after = _pixels(scene)
    assert (after != during).any()                           # the blast is gone
    scene._playback_time = 0.6                               # seek back
    again = _pixels(scene)
    assert (again == during).all()


def test_replay_blast_uses_the_events_own_radius():
    scene = _scene()
    baseline = _pixels(scene)
    scene._pickup_sync_events = (_event(radius=1.5),)
    small = _pixels(scene)
    changed = (small != baseline).any(axis=2)
    sx, sy = (round(v) for v in scene._viewport.to_screen(*WHERE))
    r_small = round(scene._viewport.length(1.5))
    r_rule = round(scene._viewport.length(SHOCKWAVE_BLAST_RADIUS))
    assert changed[sx + r_small - 2:sx + r_small + 3, sy].any()
    assert not changed[sx + r_rule + 20, sy]


def test_a_real_replay_recreates_the_blast_from_recorded_frames():
    """Level 3's shockwave pickup, replayed from real frames, still explodes."""
    audio = SimpleNamespace(
        play=lambda *a, **k: None, set_music=lambda *a, **k: None,
        start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None,
        toggle_mute=lambda: None)
    manager = SceneManager(audio)
    manager.session.replays = [{
        "level_id": 3, "ship_id": "ship01", "fx_text": "0", "fy_text": "0",
        "outcome": "timeout",
        "frames": [
            {"t": 0.0, "x": -7.0, "y": 0.0, "vx": 0.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
            {"t": 1.0, "x": 3.2, "y": 3.6, "vx": 0.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
            {"t": 2.0, "x": 3.2, "y": 4.0, "vx": 0.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        ],
    }]
    scene = ReplayScene(manager)
    scene.player.index = 1
    scene._playback_time = 1.1
    scene._sync_pickups_to_current()

    shocks = [e for e in scene._pickup_sync_events if e.get("kind") == "shockwave"]
    assert len(shocks) == 1
    assert tuple(shocks[0]["center"]) == (3.2, 3.6)
    assert shocks[0]["blast_radius"] == SHOCKWAVE_BLAST_RADIUS
    assert shocks[0]["t"] == 1.0

    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    surface.fill(config.BG)
    surface.set_clip(pygame.Rect(scene._viewport.rect))
    scene._draw_pickup_fx(surface, {"t": 1.1}, kinds=("shockwave",))
    sx, sy = (round(v) for v in scene._viewport.to_screen(3.2, 3.6))
    r = round(scene._viewport.length(SHOCKWAVE_BLAST_RADIUS))
    assert surface.get_at((sx, sy))[:3] != config.BG
    assert surface.get_at((sx + r, sy))[:3] != config.BG
    assert surface.get_at((sx + r + 30, sy))[:3] == config.BG


@pytest.mark.parametrize("event", [
    {"kind": "shockwave", "center": WHERE},
    {"kind": "shockwave", "center": WHERE, "t": "bad", "blast_radius": 2.0},
    {"kind": "shockwave", "center": (float("nan"), 0.0), "t": 0.5, "blast_radius": 2.0},
    {"kind": "shockwave", "center": WHERE, "t": 0.5, "blast_radius": float("nan")},
    "not a dict",
])
def test_malformed_replay_events_never_break_drawing(event):
    scene = _scene()
    scene._pickup_sync_events = (event,)
    assert _pixels(scene).shape[:2] == (config.WINDOW_W, config.WINDOW_H)
