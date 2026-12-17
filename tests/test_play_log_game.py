"""What the level screen writes to the play log (task: record visits, launches and help)."""

import json
from pathlib import Path

import pygame
import pytest

from vector_drift import config
from vector_drift.data import LevelSpec, SectionSpec, multi_section_level
from vector_drift.play_log import PlayLog
from vector_drift.scenes import game as game_module
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.fail import FailScene
from vector_drift.scenes.game import FLIGHT, SETUP, GameScene
from vector_drift.scenes.tutorial_play import TutorialGameScene
from vector_drift.tutorial import tutorial

pytestmark = pytest.mark.usefixtures("pygame_display")

# Fx = 5, Fy = 0 reaches the target; Fx = -5 leaves the map to the left.
ONE = LevelSpec(id=92, name="One Screen", start=(-7.0, 0.0), target_center=(7.0, 0.0),
                target_radius=0.8, ship_id="ship01", lives=2)
TWO = multi_section_level(
    id=93, name="Two Screens", ship_id="ship01", lives=3,
    sections=(SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0)),
              SectionSpec(start=(-7.0, 0.0), target_center=(7.0, 0.0))),
)
FAKES = {ONE.id: ONE, TWO.id: TWO}
SHARED = ("visit", "level", "kind", "section")


class Audio:
    def play(self, *a, **k):
        pass

    def start_loop(self, *a, **k):
        pass

    def stop_loop(self, *a, **k):
        pass

    def toggle_mute(self):
        pass


@pytest.fixture(autouse=True)
def fake_levels(monkeypatch):
    real = game_module.get_level
    monkeypatch.setattr(game_module, "get_level",
                        lambda lid, seed=None: FAKES[lid] if lid in FAKES else real(lid, seed=seed))


@pytest.fixture
def log_path(tmp_path):
    return tmp_path / "play_log.jsonl"


def _entries(path):
    """The level screen's events (those of a visit), in order."""
    if not path.exists():
        return []
    entries = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [e for e in entries if "visit" in e]


def _manager(path):
    return SceneManager(Audio(), play_log=PlayLog(path))


def _scene(manager, level=ONE, fx="5", fy="0"):
    manager.session.level_id = level.id
    manager.session.fx_text, manager.session.fy_text = fx, fy
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _key(manager, key):
    manager.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))


def _click(manager, rect):
    manager.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))


def _set_field(scene, fx, fy):
    scene.editor.set_lines([fx, fy])
    scene._on_text_change(scene.editor)


def _run(scene, seconds=60.0):
    """Update until the flight ends (or the screen changes)."""
    for _ in range(int(seconds / 0.05)):
        if scene.state != FLIGHT or scene.manager.scene is not scene:
            return
        scene.update(0.05)
    raise AssertionError("flight never ended")


def _pause_action(manager, scene, action):
    _key(manager, pygame.K_ESCAPE)
    buttons = {name: button for button, name in scene.pause_menu.buttons()}
    _click(manager, buttons[action].rect)


def _events(entries, visit=None):
    return [e["event"] for e in entries if visit is None or e.get("visit") == visit]


# --- a launch that reaches the target -----------------------------------------------------

def test_enter_launch_and_reach_are_recorded_in_order(log_path):
    manager = _manager(log_path)
    scene = _scene(manager)
    _key(manager, pygame.K_RETURN)
    assert scene.state == FLIGHT
    _run(scene)
    for _ in range(int(config.WIN_DELAY / 0.05) + 5):     # on to the win screen
        if manager.scene is not scene:
            break
        scene.update(0.05)
    assert manager.scene is not scene
    entries = _entries(log_path)
    assert _events(entries) == ["level_enter", "launch", "flight_end", "level_leave"]
    enter, launch, end, leave = entries
    visit = enter["visit"]
    assert isinstance(visit, str) and len(visit) == 8
    for entry in entries:
        assert {key: entry[key] for key in SHARED} == {"visit": visit, "level": 92,
                                                         "kind": "campaign", "section": 0}
    assert enter["tab"] == "text" and enter["level_number"] == 92
    assert (launch["fx"], launch["fy"], launch["tab"], launch["preview"]) == ("5", "0", "text", True)
    assert end["result"] == "REACHED" and end["final"] is True and end["time"] > 0
    assert leave["duration"] >= 0


def test_the_launch_records_the_formulas_as_they_fly(log_path):
    manager = _manager(log_path)
    manager.preferences.trajectory_preview = False
    scene = _scene(manager, fx="a", fy="0")
    scene.param_panel.values["a"] = 5.0
    scene._validate()
    _key(manager, pygame.K_RETURN)
    launch = next(e for e in _entries(log_path) if e["event"] == "launch")
    assert launch["fx"] != "a" and "5" in launch["fx"]
    assert (launch["fx"], launch["fy"]) == scene._typed_formulas()
    assert launch["preview"] is False


def test_a_checkpoint_is_not_final_and_records_its_section(log_path):
    manager = _manager(log_path)
    scene = _scene(manager, level=TWO)
    _key(manager, pygame.K_RETURN)
    _run(scene)
    (end,) = [e for e in _entries(log_path) if e["event"] == "flight_end"]
    assert (end["result"], end["final"], end["section"]) == ("REACHED", False, 0)


# --- launches the formulas block --------------------------------------------------------

def test_the_disabled_button_and_enter_each_record_a_blocked_launch(log_path):
    manager = _manager(log_path)
    scene = _scene(manager, fx="x +", fy="0")
    assert not scene.valid
    _click(manager, scene.run_button.rect)
    _key(manager, pygame.K_RETURN)
    assert scene.state == SETUP
    blocked = [e for e in _entries(log_path) if e["event"] == "launch_blocked"]
    assert len(blocked) == 2
    for entry in blocked:
        assert (entry["fx"], entry["fy"], entry["tab"]) == ("x +", "0", "text")
        first, second = entry["errors"]
        assert isinstance(first, str) and first and second is None
    assert not any(e["event"] == "launch" for e in _entries(log_path))


def test_the_disabled_button_outside_set_up_is_not_a_blocked_launch(log_path):
    manager = _manager(log_path)
    scene = _scene(manager)
    _key(manager, pygame.K_RETURN)
    scene.run_button.enabled = False            # e.g. while panning or arrived
    _click(manager, scene.run_button.rect)
    assert not any(e["event"] == "launch_blocked" for e in _entries(log_path))


def test_the_error_text_is_the_parsers_english(log_path, monkeypatch):
    from vector_drift import i18n
    monkeypatch.setattr(i18n, "current_language", lambda: "zh-TW")
    manager = _manager(log_path)
    scene = _scene(manager, fx="x +", fy="0")
    _key(manager, pygame.K_RETURN)
    (blocked,) = [e for e in _entries(log_path) if e["event"] == "launch_blocked"]
    assert blocked["errors"][0] == scene.editor.errors[0][0]
    assert blocked["errors"][0].isascii()


# --- leaving ---------------------------------------------------------------------------

def test_restart_mid_flight_leaves_without_a_flight_end(log_path):
    manager = _manager(log_path)
    old = _scene(manager)
    _key(manager, pygame.K_RETURN)
    old.update(0.05)
    assert old.state == FLIGHT
    _pause_action(manager, old, "restart")
    new = manager.scene
    assert new is not old
    entries = _entries(log_path)
    old_visit, new_visit = [e["visit"] for e in entries if e["event"] == "level_enter"]
    assert old_visit != new_visit
    assert _events(entries, old_visit) == ["level_enter", "launch", "level_leave"]
    assert _events(entries, new_visit) == ["level_enter"]
    # The new screen is built before the old one leaves.
    assert _events(entries)[-2:] == ["level_enter", "level_leave"]


def test_running_out_of_lives_still_records_the_flight_end(log_path):
    manager = _manager(log_path)
    scene = _scene(manager, fx="-5", fy="0")
    for _ in range(ONE.lives):
        _key(manager, pygame.K_RETURN)
        _run(scene)
    assert isinstance(manager.scene, FailScene)
    entries = _entries(log_path)
    ends = [e for e in entries if e["event"] == "flight_end"]
    assert len(ends) == ONE.lives
    assert all(e["result"] != "REACHED" for e in ends)
    assert _events(entries)[-2:] == ["flight_end", "level_leave"]


# --- help -------------------------------------------------------------------------------

def test_hint_answer_and_formula_help_are_recorded(log_path):
    manager = _manager(log_path)
    scene = _scene(manager, level=game_module.get_level(1), fx="", fy="")
    assert scene.hint is not None
    _click(manager, scene.ai_button.rect)
    assert scene.hint_popup is not None
    scene._reveal_solution()
    scene.hint_popup = None
    _pause_action(manager, scene, "help")
    assert scene.pause_help is not None
    events = _events(_entries(log_path))
    assert events == ["level_enter", "hint_open", "answer_seen", "formula_help_open"]


def test_the_level_still_records_while_a_block_lesson_is_open_over_it(log_path):
    manager = _manager(log_path)
    scene = _scene(manager)
    _pause_action(manager, scene, "help")
    block_id = tutorial().blocks_lesson.pages[0].id
    scene._open_block_lesson(block_id)
    assert scene.pause_lesson is not None and scene.counts_for_progress is False
    scene._log_event("hint_open")
    scene._close_block_lesson()
    events = _events(_entries(log_path))
    assert events == ["level_enter", "formula_help_open", "hint_open"]


# --- screens that never record ------------------------------------------------------------

def test_tutorial_screens_write_nothing(log_path):
    manager = _manager(log_path)
    scene = TutorialGameScene(manager, ONE, fx="5", fy="0")
    manager.switch(scene)
    _key(manager, pygame.K_RETURN)
    _run(scene)
    _set_field(scene, "x +", "0")
    _key(manager, pygame.K_RETURN)
    from vector_drift.scenes.menu import MenuScene
    manager.switch(MenuScene(manager))
    assert not any(e.get("event") in ("level_enter", "launch", "launch_blocked", "flight_end",
                                      "level_leave") for e in _entries(log_path))


def test_a_log_that_cannot_be_written_never_stops_a_launch(tmp_path):
    folder = tmp_path / "play_log.jsonl"
    folder.mkdir()
    manager = _manager(folder)
    scene = _scene(manager)
    _key(manager, pygame.K_RETURN)
    assert scene.state == FLIGHT
    _run(scene)
    assert scene.flight.outcome.name == "REACHED"


def test_no_play_log_writes_no_file(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    manager = SceneManager(Audio())
    scene = _scene(manager)
    _key(manager, pygame.K_RETURN)
    _run(scene)
    assert not list(tmp_path.rglob("play_log*"))
