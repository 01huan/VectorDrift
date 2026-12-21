"""Random levels restart the AI Solver only for a state the player can launch from.

Every restart starts a new solve with its own pool of worker processes (one
per CPU) while the cancelled one is still shutting down. Restarting on every
pickup taken in flight and on the pan to the next section stacked several
pools on the random level and ran the machine out of memory. The answer is only
usable in SETUP, so the solver restarts there, once per new state.
"""

from types import SimpleNamespace

import pytest

from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import FLIGHT, SETUP, GameScene
from vector_drift.level_presets import RANDOM_LEVEL_ID

pytestmark = pytest.mark.usefixtures("pygame_display")


def _scene(seed=123):
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = RANDOM_LEVEL_ID
    manager.session.random_seed = seed
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _launch(scene, fx="0.1", fy="0"):
    scene.editor.set_lines([fx, fy])
    scene._on_text_change(scene.editor)
    scene._try_launch()
    assert scene.state == FLIGHT


def test_taking_a_pickup_in_flight_does_not_restart_the_solver(no_solver):
    scene = _scene()
    scene.update(1 / 60)
    assert len(no_solver) == 1                  # the solve for the launch state
    assert scene.pickups
    _launch(scene)
    scene.pickups[0].consumed = True            # taken mid-flight
    for _ in range(5):
        scene.update(1 / 60)
    assert scene.state == FLIGHT
    assert len(no_solver) == 1


def test_the_solver_restarts_once_back_in_setup_on_a_new_state(no_solver):
    scene = _scene()
    scene.update(1 / 60)
    _launch(scene)
    scene.pickups[0].consumed = True
    scene.update(1 / 60)
    scene._abort()
    assert scene.state == SETUP
    changed = scene._state_key() != scene.ai_job_state_key
    for _ in range(5):
        scene.update(1 / 60)
    assert len(no_solver) == (2 if changed else 1)
    assert scene.ai_job_state_key == scene._state_key()


def _solved_levels(monkeypatch):
    """Capture the levels handed to the background solver from now on."""
    levels = []

    def fake_run(solver, level, **kwargs):
        levels.append(level)
        return SimpleNamespace(running=True, cancel=lambda: None,
                               error=None, result=None)

    from vector_drift.scenes import game as game_module
    monkeypatch.setattr(game_module, "run_solver_async", fake_run)
    return levels


def test_the_solver_is_given_only_the_pickups_still_in_play(no_solver, monkeypatch):
    """A consumed pickup is gone for the run: the solve must not fly with it.

    Flight starts from the level's pickup specs, so leaving a taken pickup in
    the level let the solver find formulas that rely on an object the real
    launch no longer has - applying them then failed in the actual game.
    """
    scene = _scene()
    scene.update(1 / 60)
    assert scene.pickups
    taken = next((p for p in scene.pickups if p.kind != "money"), scene.pickups[0])
    taken.consumed = True
    scene.launch_pos = (-3.0, 1.0)       # e.g. resumed after a timeout
    levels = _solved_levels(monkeypatch)
    scene._kick_ai_for_state()
    solved = levels[-1]
    assert tuple(solved.start) == (-3.0, 1.0)
    centers = {tuple(p.center) for p in solved.pickups}
    assert tuple(taken.center) not in centers
    assert len(solved.pickups) == len(scene.level.pickups) - 1


def test_the_solver_keeps_every_pickup_when_nothing_was_taken(no_solver, monkeypatch):
    scene = _scene()
    scene.ai_job = None                 # forget the solve __init__ already started
    levels = _solved_levels(monkeypatch)
    scene._kick_ai_for_state()
    assert tuple(levels[-1].pickups) == tuple(scene.level.pickups)
