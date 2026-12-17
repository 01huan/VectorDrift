"""Trajectory preview: the first 1.5 s of the next launch, exactly as it will fly."""

import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from vector_drift import config
from vector_drift.data import get_level, level_holes, section_level, SHIPS
from vector_drift.expr_parser import diagnose_expression
from vector_drift.physics import Flight, ForceField, Outcome
from vector_drift.pickups import PickupState
from vector_drift.scenes import game_preview
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, SETUP, GameScene
from vector_drift.trajectory_preview import TrajectoryPreview, compute_preview

pytestmark = pytest.mark.usefixtures("pygame_display")

STEPS = round(config.PREVIEW_SECONDS / config.DT)


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _scene(level_id, manager=None):
    manager = manager or _manager()
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _type(scene, fx, fy):
    scene.editor.set_lines([fx, fy])
    scene._on_text_change(scene.editor)
    scene.update(0.0)


def _fly_for_real(scene):
    """Launch; the ship at launch and after every physics step of the first 1.5 s.

    The scene records a replay frame at launch and after every step: those are the points.
    """
    seen = []
    scene._record_replay_frame = lambda flight: seen.append((flight.x, flight.y))
    scene._try_launch()
    flight = scene.flight
    while flight.running and flight.steps < STEPS:
        scene.update(1 / 60)
    return seen[:STEPS + 1], flight


# --- the pure function ------------------------------------------------------------------

def _flight(level_id, fx, fy, section=0):
    level = section_level(get_level(level_id), section)
    field = ForceField.from_exprs(diagnose_expression(fx, {})[0], diagnose_expression(fy, {})[0])
    ship = next(iter(SHIPS.values())) if isinstance(SHIPS, dict) else SHIPS[0]
    pickups = [PickupState.from_spec(s) for s in level.pickups]
    return Flight(field, ship, level, pickups=pickups, holes=level_holes(level))


def test_the_preview_time_is_one_and_a_half_seconds():
    assert config.PREVIEW_SECONDS == 1.5


def test_a_preview_has_a_point_per_step_from_the_launch_point():
    flight = _flight(1, "1", "0")
    start = (flight.x, flight.y)
    preview = compute_preview(flight)
    assert isinstance(preview, TrajectoryPreview)
    assert preview.points[0] == start
    assert len(preview.points) == STEPS + 1
    assert preview.outcome is Outcome.RUNNING
    assert preview.dt == config.DT


def test_the_preview_matches_a_flight_stepped_by_hand():
    preview = compute_preview(_flight(4, "5", "5"))
    by_hand = _flight(4, "5", "5")
    points = [(by_hand.x, by_hand.y)]
    for _ in range(STEPS):
        by_hand.step()
        points.append((by_hand.x, by_hand.y))
    assert list(preview.points) == points


def test_a_flight_that_ends_early_stops_the_preview_where_it_ended():
    flight = _flight(1, "-40", "0")             # straight out of the left edge
    preview = compute_preview(flight)
    assert preview.outcome is Outcome.OUT_OF_BOUNDS
    assert len(preview.points) < STEPS + 1
    assert preview.points[-1] == (flight.x, flight.y)


def test_a_flight_that_raises_ends_as_diverged():
    flight = _flight(1, "1", "0")

    def boom():
        raise OverflowError("too big")

    flight.step = boom
    preview = compute_preview(flight)
    assert preview.outcome is Outcome.DIVERGED and len(preview.points) == 1


def test_sampled_points_are_evenly_spaced_in_time():
    preview = compute_preview(_flight(1, "1", "0"))
    dots = preview.sampled(0.1)
    assert dots[0] == preview.points[0]
    assert len(dots) == 16                      # 0.0, 0.1, ... 1.5 s
    assert dots[1] == preview.points[12]        # 0.1 s = 12 steps of 1/120 s


def test_without_a_teleport_the_path_is_one_stroke():
    preview = compute_preview(_flight(1, "1", "0"))
    assert preview.breaks == ()
    assert preview.strokes(0.1) == (preview.sampled(0.1),)


def test_a_teleport_splits_the_path():
    preview = compute_preview(_flight(4, "5", "5"))     # through a wormhole
    assert preview.breaks
    strokes = preview.strokes(0.1)
    assert len(strokes) > 1
    assert tuple(p for stroke in strokes for p in stroke) == preview.sampled(0.1)


def test_a_blink_splits_the_path_too():
    flight = _flight(1, "1", "0")
    flight.set_ability_charges({"ability_blink": 1})
    real_step = flight.step

    def step_then_blink():
        outcome = real_step()
        flight.blink()
        return outcome

    flight.step = step_then_blink
    preview = compute_preview(flight)
    assert preview.breaks
    strokes = preview.strokes(0.1)
    assert len(strokes) > 1
    assert tuple(p for stroke in strokes for p in stroke) == preview.sampled(0.1)


def test_a_stroke_starts_again_where_the_ship_came_out():
    points = tuple((float(i), 2.0 * i) for i in range(30))
    preview = TrajectoryPreview(points, 0.1, Outcome.RUNNING, breaks=(13,))
    assert preview.strokes(0.1) == (points[:13], points[13:])


@pytest.mark.parametrize("breaks, split", [
    ((13,), 24),          # between samples 12 and 24: splits at the next sample
    ((24,), 24),          # exactly on a sample: that sample starts the new stroke
    ((25,), 36),
])
def test_a_break_splits_at_the_first_sample_after_it(breaks, split):
    points = tuple((float(i), 2.0 * i) for i in range(48))
    preview = TrajectoryPreview(points, 1 / 120, Outcome.RUNNING, breaks=breaks)
    strokes = preview.strokes(0.1)                  # stride 12: samples 0, 12, 24, 36
    assert tuple(p for stroke in strokes for p in stroke) == preview.sampled(0.1)
    assert strokes[0][-1] == points[split - 12] and strokes[1][0] == points[split]


def test_a_break_after_the_last_sample_does_not_split():
    points = tuple((float(i), 0.0) for i in range(30))
    preview = TrajectoryPreview(points, 0.1, Outcome.RUNNING, breaks=(31,))
    assert preview.strokes(0.1) == (points,)


@pytest.mark.parametrize("points", [(), ((1.0, 2.0),)])
def test_a_preview_too_short_to_split_is_one_stroke(points):
    assert TrajectoryPreview(points, 0.1, Outcome.RUNNING).strokes(0.1) == (
        (points,) if points else ())


def test_the_path_keeps_every_step():
    preview = compute_preview(_flight(1, "1", "0"))
    assert preview.strokes() == (preview.points,)
    assert len(preview.points) > 10 * len(preview.sampled(0.1))


def _off_chord(point, a, b):
    """Distance from point to the straight segment a-b."""
    (ax, ay), (bx, by), (px, py) = a, b, point
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(ax + t * dx - px, ay + t * dy - py)


def test_the_path_is_the_flown_curve_not_chords_between_the_dots():
    preview = compute_preview(_flight(1, "-y", "x"))    # a curving flight
    raw = preview.points
    stride = max(1, round(0.1 / preview.dt))
    off = 0.0
    for i in range(0, len(raw) - stride, stride):        # every pair of neighbouring dots
        a, b = raw[i], raw[i + stride]
        off = max(off, max(_off_chord(p, a, b) for p in raw[i + 1:i + stride]))
    assert off > 1e-3        # the ship really leaves the straight line between two dots
    assert set(preview.strokes()[0]) - set(preview.sampled(0.1))   # the path keeps the in-between points


# --- the game screen: same as the real flight -----------------------------------------------

@pytest.mark.parametrize("level_id, fx, fy, what", [
    (3, "10", "0", "bounce"),                   # into the bumper ring
    (4, "5", "5", "wormhole"),                  # through the black hole
    (3, "30", "10", "pickup"),                  # takes a Shockwave (rocks blasted mid-flight)
    (5, "5", "-10", "pickup"),                  # takes the Extratime
    (6, "5", "-20", "pickup"),                  # takes the Unbound
    (7, "-40", "-20", "pickup"),                # takes a Shield
])
def test_the_preview_is_the_real_flight_point_for_point(level_id, fx, fy, what):
    scene = _scene(level_id)
    _type(scene, fx, fy)
    preview = scene.preview
    assert preview is not None
    real, flight = _fly_for_real(scene)
    assert list(preview.points) == real
    if what == "bounce":
        assert flight.bounces > 0
    elif what == "wormhole":
        assert flight.teleports > 0
    else:                                       # the scene drains flight.pickup_events each frame
        assert any(p.consumed for p in scene.pickups)


def test_the_preview_ends_where_a_short_real_flight_ends():
    scene = _scene(1)
    _type(scene, "-40", "0")
    preview = scene.preview
    real, flight = _fly_for_real(scene)
    assert preview.outcome is Outcome.OUT_OF_BOUNDS
    assert list(preview.points) == real[:len(preview.points)]
    assert preview.points[-1] == (flight.x, flight.y)


def test_after_a_time_up_resume_the_preview_starts_at_the_launch_point():
    scene = _scene(1)
    scene.launch_pos = (-3.0, 1.0)              # where a timed-out flight stopped
    scene._validate()
    _type(scene, "1", "0")
    preview = scene.preview
    assert preview.points[0] == (-3.0, 1.0)
    real, _flight = _fly_for_real(scene)
    assert list(preview.points) == real


def test_rocks_already_blasted_stay_gone_in_the_preview():
    scene = _scene(3)
    _type(scene, "10", "0")
    with_ring = scene.preview
    scene.level = replace(scene.level, obstacles=())     # as if a Shockwave had blasted them all
    scene.update(0.0)
    preview = scene.preview
    assert preview is not None and preview is not with_ring
    real, flight = _fly_for_real(scene)
    assert flight.bounces == 0 and list(preview.points) == real


# --- nothing changes ----------------------------------------------------------------------

def test_computing_the_preview_changes_nothing_in_the_run():
    scene = _scene(5)
    consumed = [p.consumed for p in scene.pickups]
    rocks = list(scene.level.obstacles)
    launch, lives, attempts = tuple(scene.launch_pos), scene.lives, scene.attempts
    _type(scene, "5", "-10")                    # the preview takes the Extratime
    assert scene.preview is not None
    assert [p.consumed for p in scene.pickups] == consumed
    assert list(scene.level.obstacles) == rocks
    assert tuple(scene.launch_pos) == launch
    assert (scene.lives, scene.attempts, scene.state) == (lives, attempts, SETUP)


def test_the_shockwave_preview_leaves_the_rocks_of_the_run():
    scene = _scene(3)
    rocks = list(scene.level.obstacles)
    shockwave = next(p for p in scene.pickups if p.kind == "shockwave")
    scene.launch_pos = (shockwave.center[0] - 0.6, shockwave.center[1])
    scene._validate()
    _type(scene, "8", "0")                      # straight through the Shockwave
    assert scene.preview is not None
    assert list(scene.level.obstacles) == rocks
    assert not shockwave.consumed


# --- when there is no preview -------------------------------------------------------------

def test_a_formula_error_means_no_preview():
    scene = _scene(1)
    _type(scene, "1 +", "0")
    assert not scene.valid
    assert scene.preview is None


def test_a_field_undefined_at_the_launch_point_means_no_preview():
    scene = _scene(1)                           # launch point x = -7
    _type(scene, "log(x)", "0")
    assert not scene.valid
    assert scene.preview is None


def test_no_preview_in_flight_and_a_new_one_back_in_setup():
    scene = _scene(1)
    _type(scene, "-40", "0")
    scene._try_launch()
    assert scene.state == FLIGHT
    scene.update(1 / 60)
    assert scene.preview is None
    while scene.state == FLIGHT:
        scene.update(1 / 60)
    assert scene.state == SETUP
    scene.update(0.0)
    assert scene.preview is not None


def test_the_preview_is_computed_again_only_when_an_input_changes(monkeypatch):
    scene = _scene(1)
    _type(scene, "1", "0")
    calls = []
    real = game_preview.compute_preview
    monkeypatch.setattr(game_preview, "compute_preview",
                        lambda flight, *a, **k: calls.append(1) or real(flight, *a, **k))
    for _ in range(5):
        scene.update(1 / 60)
    assert calls == []
    _type(scene, "2", "0")
    assert calls == [1]
    scene.launch_pos = (-6.0, 0.0)
    scene.update(1 / 60)
    assert calls == [1, 1]


def test_the_tutorial_screens_have_no_preview(monkeypatch):
    from vector_drift.scenes.tutorial_play import TutorialGameScene
    from vector_drift.scenes.tutorial_basics import BasicsScene
    assert TutorialGameScene.show_preview is False
    monkeypatch.setattr(game_preview, "compute_preview",
                        lambda *a, **k: pytest.fail("computed a preview in the tutorial"))
    manager = _manager()
    scene = BasicsScene(manager, 0)
    manager.switch(scene)
    scene.editor.set_lines(["1", "0"])
    scene._on_text_change(scene.editor)
    scene.update(1 / 60)
    assert scene.preview is None
