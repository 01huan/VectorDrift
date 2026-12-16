"""A replay draws the pickup effects the live game drew, at their moment.

Every effect is rebuilt from the playback position: the burst of a taken
pickup (with the shockwave's blast), its "+N" text, the floating life and
the Unbound map-edge flash. Seeking back and forth shows them again.
"""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, data, sprites
from vector_drift.data import LevelSpec, PickupSpec
from vector_drift.scenes import replay as replay_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.replay import ReplayScene

pytestmark = pytest.mark.usefixtures("pygame_display")

# The ship crosses (0, 0) on the first segment: a pickup there is taken at
# frame 1 (t = 1 s).
FRAMES = [
    {"t": 0.0, "x": -6.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
    {"t": 1.0, "x": 0.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
    {"t": 2.0, "x": 6.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
]


def _audio():
    return SimpleNamespace(
        play=lambda *a, **k: None, set_music=lambda *a, **k: None,
        start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None,
        toggle_mute=lambda: None)


def _level(level_id, **extra):
    args = dict(
        id=level_id, name="Replay fx", start=(-6.0, 0.0), target_center=(6.0, 0.0),
        target_radius=1.0, ship_id="ship01", time_limit=30.0, lives=3)
    args.update(extra)
    return LevelSpec(**args)


def _scene(level, frames=None, **record_extra):
    manager = SceneManager(_audio())
    record = {
        "level_id": level.id, "ship_id": "ship01", "fx_text": "0", "fy_text": "0",
        "outcome": "timeout", "frames": list(FRAMES if frames is None else frames),
        "level_snapshot": data.custom_level_to_snapshot(level),
    }
    record.update(record_extra)
    manager.session.replays = [record]
    return ReplayScene(manager)


def _surface():
    return pygame.Surface((config.WINDOW_W, config.WINDOW_H))


def _seek(scene, index):
    scene.player.index = index
    scene._playback_time = scene._frame_times[index]
    scene._sync_pickups_to_current()


def _crossing(kind, level_id, center=(0.0, 0.0)):
    level = _level(level_id, pickups=(PickupSpec(center=center, radius=0.6, kind=kind),))
    data.register_custom_level(level)
    return _scene(level)


def test_the_recorded_blast_draws_at_its_time(monkeypatch):
    level = _level(98767, pickups=(PickupSpec(center=(2.0, 3.0), radius=0.6,
                                              kind="shockwave"),))
    data.register_custom_level(level)
    scene = _scene(level, pickup_events=[{"kind": "shockwave", "center": [2.0, 3.0],
                                         "blast_radius": 3.0, "destroyed": []}])
    seen = []
    real = sprites.draw_shockwave_blast

    def spy(surface, center, radius, t, progress):
        seen.append((center, radius, progress))
        return real(surface, center, radius, t, progress)

    monkeypatch.setattr(sprites, "draw_shockwave_blast", spy)
    scene.player.index = 2
    scene._playback_time = scene._frame_times[2]
    scene.draw(_surface())
    assert seen

    seen.clear()
    scene.player.index = 0
    scene._playback_time = scene._frame_times[0]
    scene.draw(_surface())
    assert not seen                      # before it happened: nothing yet


def test_a_recorded_money_event_the_frames_missed_still_shows(monkeypatch):
    level = _level(98778, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.6,
                                              kind="money"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": -6.0, "y": 4.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 6.0, "y": 4.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames,
                   pickup_events=[{"kind": "money", "center": [0.0, 0.0], "amount": 1}])
    _seek(scene, 1)
    texts = []
    real = replay_module.draw_text
    monkeypatch.setattr(replay_module, "draw_text",
                        lambda surface, value, *a, **k:
                        (texts.append(str(value)), real(surface, value, *a, **k))[1])
    scene.draw(_surface())
    assert "+1" in texts


def test_the_effects_age_by_the_playback_clock():
    """Time Freeze repeats the flight time; effects must still fade on time."""
    level = _level(98783, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.6,
                                              kind="shield"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": -6.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 0.5, "x": -2.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 0.5, "x": 2.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 6.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames)
    _seek(scene, 2)
    assert scene._pickup_effects(scene._current_frame() or {}).effects
    # One second of playback later the burst is over, even though the raw
    # frame time barely moved (the freeze).
    scene._playback_time = scene._frame_times[2] + 1.0
    assert scene._pickup_effects(scene._current_frame() or {}).effects == []


def test_a_shield_pickup_bursts_when_it_is_taken(monkeypatch):
    scene = _crossing("shield", 98768)
    _seek(scene, 1)
    seen = []
    monkeypatch.setattr(sprites, "draw_pickup_burst",
                        lambda surface, center, radius, t, kind, progress, grow=2.0:
                        seen.append((kind, progress)))
    scene.draw(_surface())
    assert seen and seen[0][0] == "shield"


def test_a_shockwave_pickup_bursts_and_blasts(monkeypatch):
    scene = _crossing("shockwave", 98769)
    _seek(scene, 1)
    bursts, blasts = [], []
    monkeypatch.setattr(sprites, "draw_pickup_burst",
                        lambda *a, **k: bursts.append(a[4]))
    monkeypatch.setattr(sprites, "draw_shockwave_blast",
                        lambda *a, **k: blasts.append(a[2]))
    scene.draw(_surface())
    assert bursts == ["shockwave"]
    assert blasts and blasts[0] > 0


@pytest.mark.parametrize("kind,text", [("money", "+1"), ("extratime", "+3")])
def test_a_taken_pickup_shows_its_short_text(monkeypatch, kind, text):
    scene = _crossing(kind, 98770 if kind == "money" else 98771)
    _seek(scene, 1)
    texts = []
    real = replay_module.draw_text
    monkeypatch.setattr(replay_module, "draw_text",
                        lambda surface, value, *a, **k:
                        (texts.append(str(value)), real(surface, value, *a, **k))[1])
    scene.draw(_surface())
    assert text in texts


def test_a_taken_life_shows_the_floating_ship(monkeypatch):
    scene = _crossing("life", 98772)
    _seek(scene, 1)
    seen = []
    monkeypatch.setattr(sprites, "draw_checkpoint_life",
                        lambda *a, **k: seen.append(k.get("fade")))
    scene.draw(_surface())
    assert seen


def test_unbound_flashes_the_map_edge():
    scene = _crossing("unbound", 98773)
    _seek(scene, 1)
    effects = scene._pickup_effects(scene._current_frame() or {})
    assert [e.style for e in effects.effects] == ["edge"]
    surface = _surface()
    _seek(scene, 0)                        # before the pickup: no flash
    scene.draw(surface)
    before = pygame.surfarray.array3d(surface)
    _seek(scene, 1)                        # at the pickup: the flash is drawn
    scene.draw(surface)
    after = pygame.surfarray.array3d(surface)
    changed = (before != after).any(axis=2)
    plot = pygame.Rect(scene._viewport.rect)
    # The frame's top edge sits EDGE_FLASH_IN inside the plot.
    assert changed[plot.left + 20:plot.right - 20, plot.top + 20:plot.top + 40].any()


def test_the_shield_bubble_shows_while_the_shield_is_active(monkeypatch):
    scene = _crossing("shield", 98784)
    seen = []
    monkeypatch.setattr(sprites, "draw_shield", lambda *a, **k: seen.append(a[1]))
    _seek(scene, 1)
    scene.draw(_surface())
    assert seen                                   # a bubble around the ship
    seen.clear()
    scene._playback_time = scene._frame_times[1] + 1.0
    scene.draw(_surface())
    assert seen                                   # still protected
    seen.clear()
    scene._playback_time = scene._frame_times[1] + 5.0
    scene.draw(_surface())
    assert not seen                               # the 3 s are over
    seen.clear()
    _seek(scene, 1)                               # seek back: shown again
    scene.draw(_surface())
    assert seen


def test_a_shield_break_ends_the_bubble(monkeypatch):
    level = _level(98785, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.6,
                                              kind="shield"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": -6.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 0.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 2.0, "x": 3.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 3.0, "x": 6.0, "y": 0.0, "vx": 6.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames,
                   pickup_events=[{"kind": "shield_used", "center": [3.0, 0.0]}])
    seen = []
    monkeypatch.setattr(sprites, "draw_shield", lambda *a, **k: seen.append(a[1]))
    scene._playback_time = scene._frame_times[1] + 0.5     # taken, not hit yet
    scene.draw(_surface())
    assert seen
    seen.clear()
    scene._playback_time = scene._frame_times[2]           # the bumper used it up
    scene.draw(_surface())
    assert not seen


def test_a_shield_pulse_ability_shows_the_bubble(monkeypatch):
    level = _level(98786)
    data.register_custom_level(level)
    scene = _scene(level, ability_events=[{
        "kind": "ability", "ability": "ability_shield_pulse", "name": "Shield Pulse",
        "key": "V", "t": 1.0, "x": 0.0, "y": 0.0}])
    seen = []
    monkeypatch.setattr(sprites, "draw_shield", lambda *a, **k: seen.append(a[1]))
    scene._playback_time = 1.5
    scene.draw(_surface())
    assert seen
    seen.clear()
    scene._playback_time = 5.0
    scene.draw(_surface())
    assert not seen


def test_the_effects_fade_and_show_again_on_seek(monkeypatch):
    scene = _crossing("shield", 98774)
    _seek(scene, 1)
    at_take = len(scene._pickup_effects(scene._current_frame() or {}).effects)
    scene._playback_time = scene._frame_times[1] + 2.0  # long after the burst
    later = len(scene._pickup_effects(scene._current_frame() or {}).effects)
    scene._playback_time = scene._frame_times[1]        # seek back
    again = len(scene._pickup_effects(scene._current_frame() or {}).effects)
    assert at_take == 1 and later == 0 and again == 1
