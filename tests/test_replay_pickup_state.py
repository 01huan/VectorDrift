"""A replay replays the launch's own record: pickups taken and rocks blasted.

The frames are capped, so the re-simulated collision can miss a pickup the
live ship really touched. The record's pickup events are the truth of the
launch: they mark their pickup taken, remove the obstacles a shockwave
destroyed, and are saved as plain JSON.
"""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, data
from vector_drift.data import LevelSpec, ObstacleSpec, PickupSpec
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
        id=level_id, name="Replay state", start=(-6.0, 0.0), target_center=(6.0, 0.0),
        target_radius=1.0, ship_id="ship01", time_limit=30.0, lives=3)
    args.update(extra)
    return LevelSpec(**args)


def _scene(level, frames=None, snapshot=True, **record_extra):
    manager = SceneManager(_audio())
    record = {
        "level_id": level.id, "ship_id": "ship01", "fx_text": "0", "fy_text": "0",
        "outcome": "timeout", "frames": list(FRAMES if frames is None else frames),
    }
    if snapshot:
        record["level_snapshot"] = data.custom_level_to_snapshot(level)
    record.update(record_extra)
    manager.session.replays = [record]
    return ReplayScene(manager)


def _surface():
    return pygame.Surface((config.WINDOW_W, config.WINDOW_H))


def _seek(scene, index):
    scene.player.index = index
    scene._playback_time = scene._frame_times[index]
    scene._sync_pickups_to_current()


def test_a_recorded_shockwave_removes_its_obstacles_even_when_the_frames_miss_it():
    level = _level(98765, obstacles=(ObstacleSpec(center=(0.5, 0.0), radius=1.0),),
                   pickups=(PickupSpec(center=(0.0, 2.5), radius=0.6, kind="shockwave"),))
    data.register_custom_level(level)
    scene = _scene(level, obstacle_centers=[[0.5, 0.0]],
                   pickup_events=[{"kind": "shockwave", "center": [0.0, 2.5],
                                   "blast_radius": 3.0, "destroyed": []}])
    # The frames never pass the pickup, but the launch's own record says it
    # went off: the obstacle must not stay once playback reaches the blast.
    assert scene._obstacles == (ObstacleSpec(center=(0.5, 0.0), radius=1.0),)
    _seek(scene, 1)
    assert scene._obstacles == ()
    # Seeking back before the blast brings the pre-blast state back.
    scene._seek_time(0.0)
    assert scene._obstacles == (ObstacleSpec(center=(0.5, 0.0), radius=1.0),)


def test_the_recorded_blast_is_shown_when_the_ship_is_closest_to_it():
    level = _level(98766, pickups=(PickupSpec(center=(2.0, 3.0), radius=0.6,
                                              kind="shockwave"),))
    data.register_custom_level(level)
    scene = _scene(level, pickup_events=[{"kind": "shockwave", "center": [2.0, 3.0],
                                         "blast_radius": 3.0, "destroyed": []}])
    # Nothing yet at the start: the ship has not been near it.
    assert [e for e in scene._pickup_sync_events if e.get("kind") == "shockwave"] == []
    _seek(scene, 2)
    events = [e for e in scene._pickup_sync_events if e.get("kind") == "shockwave"]
    assert len(events) == 1
    # The segment (0, 0) -> (6, 0) comes closest to (2, 3): it passed (2, 0).
    assert events[0]["t"] == scene._frame_times[2]


def test_an_event_is_not_shown_at_the_start_just_because_the_ship_starts_near():
    """The ship starts 0.3 m from the pickup but only crosses the map later."""
    level = _level(98775, pickups=(PickupSpec(center=(0.3, 0.6), radius=0.45,
                                              kind="shockwave"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": 0.6, "y": 0.5, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 3.0, "y": -1.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 2.0, "x": -3.0, "y": 1.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames,
                   pickup_events=[{"kind": "shockwave", "center": [0.3, 0.6],
                                   "blast_radius": 3.0, "destroyed": []}])
    assert [e for e in scene._pickup_sync_events if e.get("kind") == "shockwave"] == []
    _seek(scene, 1)
    events = [e for e in scene._pickup_sync_events if e.get("kind") == "shockwave"]
    assert events and events[0]["t"] == scene._frame_times[1]


def test_one_pickup_is_replayed_once_even_if_the_frames_reproduce_it_later():
    """The record's event must not be guessed early when the frames hit it later."""
    level = _level(98776, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.45,
                                              kind="shield"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": 6.0, "y": 6.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 3.0, "y": 3.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 2.0, "x": 0.0, "y": 0.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames,
                   pickup_events=[{"kind": "shield", "center": [0.0, 0.0]}])
    _seek(scene, 1)
    assert [e for e in scene._pickup_sync_events if e.get("kind") == "shield"] == []
    _seek(scene, 2)
    events = [e for e in scene._pickup_sync_events if e.get("kind") == "shield"]
    assert [e["t"] for e in events] == [scene._frame_times[2]]


def test_a_teleport_is_not_flown_as_a_straight_chord():
    """The jump from the black hole to the white one must not touch pickups."""
    level = _level(98779,
                   obstacles=(ObstacleSpec(center=(5.0, 1.0), radius=0.5),),
                   pickups=(PickupSpec(center=(5.0, 0.0), radius=0.45,
                                       kind="shockwave"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": 0.0, "y": 0.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 10.0, "y": 0.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0,
         "warp": True},
        {"t": 2.0, "x": 12.0, "y": 0.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames)
    _seek(scene, 2)
    assert [e for e in scene._pickup_sync_events if e.get("kind") == "shockwave"] == []
    assert [tuple(o.center) for o in scene._obstacles] == [(5.0, 1.0)]
    assert not any(p.consumed for p in scene._pickups)


def test_a_malformed_event_center_does_not_hide_the_others():
    level = _level(98780, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.6,
                                              kind="money"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": -6.0, "y": 4.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 6.0, "y": 4.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames, pickup_events=[
        {"kind": "money", "center": {"x": 1}},              # unreadable
        {"kind": "money", "center": [0.0, 0.0], "amount": 2},
    ])
    _seek(scene, 1)
    events = [e for e in scene._pickup_sync_events if e.get("kind") == "money"]
    assert [e.get("amount") for e in events] == [2]


def test_the_timeline_is_rebuilt_when_another_record_is_shown():
    level = _level(98781, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.6,
                                              kind="money"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": -6.0, "y": 4.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 6.0, "y": 4.0, "vx": 12.0, "vy": 12.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames,
                   pickup_events=[{"kind": "money", "center": [0.0, 0.0]}])
    _seek(scene, 1)
    assert scene._pickup_sync_events
    scene.records.append({"level_id": level.id, "frames": list(frames)})
    scene._load(1)
    _seek(scene, 1)
    assert scene._pickup_sync_events == []


def test_repeated_frame_times_stay_on_the_playback_clock():
    """Time Freeze repeats the flight time; events must follow the replay clock."""
    level = _level(98782, pickups=(PickupSpec(center=(0.0, 0.0), radius=0.6,
                                              kind="shield"),))
    data.register_custom_level(level)
    frames = [
        {"t": 0.0, "x": -6.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 0.5, "x": -2.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 0.5, "x": 2.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
        {"t": 1.0, "x": 6.0, "y": 0.0, "vx": 8.0, "vy": 0.0, "fx": 0.0, "fy": 0.0},
    ]
    scene = _scene(level, frames=frames)
    # Repeated times cannot index the timeline, so playback uses its own clock.
    assert scene._frame_times != [f["t"] for f in frames]
    _seek(scene, 2)
    events = [e for e in scene._pickup_sync_events if e.get("kind") == "shield"]
    assert events and events[0]["t"] == scene._frame_times[2]


def test_a_recorded_blast_is_saved_as_plain_json():
    import json

    from vector_drift.replay import ReplayRecord

    record = ReplayRecord(pickup_events=[{
        "kind": "shockwave", "center": (0.0, 0.0), "blast_radius": 3.0,
        "destroyed": [ObstacleSpec(center=(0.5, 0.0), radius=1.0)],
    }])
    saved = record.to_dict()
    assert json.loads(json.dumps(saved))["pickup_events"][0]["destroyed"] == [[0.5, 0.0]]


def test_a_damaged_pickup_events_field_never_takes_the_game_down():
    level = _level(98777)
    data.register_custom_level(level)
    scene = _scene(level, pickup_events=5)          # not a list
    _seek(scene, 2)
    scene.draw(_surface())                          # must not raise
