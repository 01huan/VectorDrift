"""Launch flights are built in one place (GameScene._build_flight), shared with the preview."""

from types import SimpleNamespace

import pytest

from vector_drift.physics import Flight
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, GameScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _scene(level_id):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = level_id
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _type(scene, fx, fy):
    scene.editor.set_lines([fx, fy])
    scene._on_text_change(scene.editor)


def test_a_launch_flies_the_flight_build_flight_makes(monkeypatch):
    scene = _scene(3)                               # has pickups
    _type(scene, "1", "0")
    calls = []
    real = GameScene._build_flight

    def spy(self, pickups):
        calls.append(pickups)
        flight = real(self, pickups)
        calls.append(flight)
        return flight

    monkeypatch.setattr(GameScene, "_build_flight", spy)
    scene._try_launch()
    assert scene.state == FLIGHT
    assert calls[0] is scene.pickups                # the run's own pickups, shared
    assert scene.flight is calls[1]


def test_build_flight_starts_at_the_launch_point_with_the_level_and_holes():
    scene = _scene(4)                               # has a wormhole
    _type(scene, "1", "0")
    scene.launch_pos = (-5.0, 1.5)
    flight = scene._build_flight([])
    assert isinstance(flight, Flight)
    assert (flight.x, flight.y) == (-5.0, 1.5)
    assert flight.holes and flight.target == scene.level.target_center
    assert flight.field is scene.field
