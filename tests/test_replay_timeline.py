"""Verify the replay timeline (scrubber) seeking works."""

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes import replay_timeline as timeline_module
from vector_drift.scenes.replay import ReplayScene
from vector_drift.scenes.base import SceneManager
from types import SimpleNamespace

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(
        play=lambda *a, **k: None,
        start_loop=lambda *a, **k: None,
        stop_loop=lambda *a, **k: None,
        toggle_mute=lambda: None,
    )
    return SceneManager(audio)


def _make_scene():
    mgr = _manager()
    mgr.session.replays = [
        {
            "level_id": 1,
            "ship_id": "ship01",
            "fx_text": "0",
            "fy_text": "0",
            "outcome": "timeout",
            "frames": [
                {"t": i * 0.5, "x": i, "y": 0, "vx": 0, "vy": 0, "fx": 0, "fy": 0}
                for i in range(10)
            ],
        }
    ]
    scene = ReplayScene(mgr)
    return scene


def test_timeline_seeks_to_fraction():
    scene = _make_scene()
    assert scene._frame_times
    t0 = scene._frame_times[0]
    t1 = scene._frame_times[-1]

    rect = scene.timeline_rect
    # click at fraction 0.6
    pos = (rect.x + int(rect.w * 0.6), rect.centery)
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    scene.handle_event(event)

    expected = t0 + (t1 - t0) * 0.6
    assert abs(scene._playback_time - expected) < 1e-6, scene._playback_time
    # paused after seek
    assert scene.paused is True


def test_timeline_clamp_edges():
    scene = _make_scene()
    t0 = scene._frame_times[0]
    t1 = scene._frame_times[-1]
    rect = scene.timeline_rect

    # click before the track (fraction < 0 -> clamp to start)
    pos = (rect.x - 10, rect.centery)
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    scene.handle_event(event)
    assert abs(scene._playback_time - t0) < 1e-6

    # click at the far right edge inside the track -> clamps to end
    pos = (rect.right - 1, rect.centery)
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    scene.handle_event(event)
    assert abs(scene._playback_time - t1) < (t1 - t0) / max(1, rect.w) + 1e-6

    # click far outside the track horizontally -> ignored, no change
    pos = (rect.right + 100, rect.centery)
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    scene.handle_event(event)
    assert abs(scene._playback_time - t1) < (t1 - t0) / max(1, rect.w) + 1e-6


def test_timeline_no_frames_does_not_crash():
    mgr = _manager()
    mgr.session.replays = [{"level_id": 1, "ship_id": "ship01", "fx_text": "0", "fy_text": "0", "outcome": "timeout", "frames": []}]
    scene = ReplayScene(mgr)
    rect = scene.timeline_rect
    pos = (rect.x + rect.w // 2, rect.centery)
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    # should not raise
    scene.handle_event(event)
    assert scene.paused is True


def test_draw_timeline_no_frames():
    scene = _make_scene()
    # clear frames to hit empty branch
    scene._frame_times = []
    surf = pygame.Surface((1280, 720))
    scene._draw_timeline(surf)  # should not raise


def test_draw_timeline_with_frames():
    scene = _make_scene()
    surf = pygame.Surface((1280, 720))
    scene._draw_timeline(surf)  # should not raise


def test_seek_time_public_api():
    scene = _make_scene()
    t0 = scene._frame_times[0]
    t1 = scene._frame_times[-1]
    scene.seek_time(0.5)
    expected = t0 + (t1 - t0) * 0.5
    assert abs(scene._playback_time - expected) < 1e-6


def test_timeline_fraction():
    scene = _make_scene()
    assert scene._timeline_fraction() == 0.0
    scene.seek_time(0.5)
    assert abs(scene._timeline_fraction() - 0.5) < 1e-6


def test_timeline_hit():
    scene = _make_scene()
    rect = scene.timeline_rect
    assert scene._timeline_hit((rect.x + rect.w // 2, rect.centery)) is True
    assert scene._timeline_hit((rect.x + rect.w // 2, rect.y - 100)) is False


def test_timeline_rect_aliases_exist():
    scene = _make_scene()
    assert scene.timeline_rect is not None
    assert scene.slider_rect is scene.timeline_rect
    assert scene.seekbar_rect is scene.timeline_rect
    assert scene.scrubber_rect is scene.timeline_rect
    assert scene.time_slider_rect is scene.timeline_rect


def test_the_track_sits_inside_its_card_under_the_plot():
    scene = _make_scene()
    card = scene.timeline_card_rect
    assert card.contains(scene.timeline_rect)
    assert card.left >= config.PANEL_W          # the card belongs to the plot, not the panel
    assert card.right <= config.WINDOW_W and card.bottom <= config.WINDOW_H


def test_a_flight_time_maps_to_its_track_position():
    scene = _make_scene()
    rect = scene.timeline_rect
    start, end = scene._frame_times[0], scene._frame_times[-1]

    assert scene._timeline_x(rect, start, end, start) == rect.x
    assert scene._timeline_x(rect, start, end, end) == rect.right
    assert scene._timeline_x(rect, start, end, (start + end) / 2) == rect.x + rect.w // 2
    # Outside the record, unreadable, or a zero-length record: no position.
    assert scene._timeline_x(rect, start, end, start - 1) is None
    assert scene._timeline_x(rect, start, end, end + 1) is None
    assert scene._timeline_x(rect, start, end, "not a time") is None
    assert scene._timeline_x(rect, end, end, end) is None


def test_the_marks_show_abilities_above_and_pickups_below():
    scene = _make_scene()
    # Deliberately out of order: the marks are merged by flight time.
    scene._ability_events = ({"t": 3.0},)
    scene._pickup_sync_events = ({"kind": "money", "t": 1.0},
                                 {"kind": "shockwave", "t": 2.0},
                                 {"kind": "shield", "t": 1.5})   # no mark of its own
    rect = scene.timeline_rect
    marks = scene._timeline_marks(rect, scene._frame_times[0], scene._frame_times[-1])

    assert [(color, above) for _, color, above in marks] == [
        (config.TRAIL, False), (config.WARNING, False), (config.ACCENT, True)]
    xs = [x for x, _, _ in marks]
    assert xs == sorted(xs)                                       # in flight order
    scene._draw_timeline_marks(pygame.Surface((1280, 720)), rect,
                               scene._frame_times[0], scene._frame_times[-1])


def test_a_mark_outside_the_record_is_skipped():
    scene = _make_scene()
    scene._ability_events = ({"t": -5.0}, {"t": 500.0})
    rect = scene.timeline_rect
    assert scene._timeline_marks(rect, scene._frame_times[0],
                                 scene._frame_times[-1]) == []


def test_ability_marks_follow_the_playback_clock_on_a_time_freeze_record():
    mgr = _manager()
    mgr.session.replays = [{
        "level_id": 1, "ship_id": "ship01", "fx_text": "0", "fy_text": "0",
        "outcome": "timeout",
        # Time Freeze repeats frame times: playback runs on the index clock.
        "frames": [
            {"t": 0.0, "x": -7, "y": 0, "vx": 0, "vy": 0, "fx": 0, "fy": 0},
            {"t": 0.0, "x": -6, "y": 0, "vx": 0, "vy": 0, "fx": 0, "fy": 0},
            {"t": config.DT, "x": -5, "y": 0, "vx": 0, "vy": 0, "fx": 0, "fy": 0},
        ],
        "ability_events": [{"kind": "ability", "ability": "ability_boost",
                            "name": "Boost", "key": "B", "t": 0.0, "x": -6, "y": 0}],
    }]
    scene = ReplayScene(mgr)
    assert scene._index_clock is True
    rect = scene.timeline_rect
    start, end = scene._frame_times[0], scene._frame_times[-1]

    (x, color, above), = scene._timeline_marks(rect, start, end)

    assert (color, above) == (config.ACCENT, True)
    mapped = scene._playback_time_of(0.0, (-6.0, 0.0))
    assert x == scene._timeline_x(rect, start, end, mapped)
    # The raw flight time would sit on the first of the repeated stamps.
    assert x != scene._timeline_x(rect, start, end, 0.0)


def test_hovering_the_bar_previews_its_time(monkeypatch):
    texts = []
    real = timeline_module.draw_text
    monkeypatch.setattr(timeline_module, "draw_text",
                        lambda surface, text, *a, **k:
                        (texts.append(text), real(surface, text, *a, **k))[1])
    scene = _make_scene()
    rect = scene.timeline_rect
    scene._mouse_pos = (rect.centerx, rect.centery)

    scene._draw_timeline(pygame.Surface((1280, 720)))

    # 10 frames, 0.5 s apart: the middle of the bar is 2.25 s.
    assert "2.25 s" in texts


def test_no_hover_preview_while_dragging(monkeypatch):
    texts = []
    real = timeline_module.draw_text
    monkeypatch.setattr(timeline_module, "draw_text",
                        lambda surface, text, *a, **k:
                        (texts.append(text), real(surface, text, *a, **k))[1])
    scene = _make_scene()
    rect = scene.timeline_rect
    scene._mouse_pos = (rect.centerx, rect.centery)
    scene._dragging_timeline = True

    scene._draw_timeline(pygame.Surface((1280, 720)))

    assert "2.25 s" not in texts
