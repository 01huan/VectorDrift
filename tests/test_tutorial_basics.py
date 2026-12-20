"""Basics: the five tutorial steps on the real game screen and engine."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.physics import Outcome
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game_layout import ARRIVED, FLIGHT, SETUP
from vector_drift.scenes.levels import LevelSelectScene
from vector_drift.scenes.tutorial_basics import HOLD, BasicsScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)
    mgr = SceneManager(audio)
    mgr.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return mgr


def _open(index=0, mgr=None):
    mgr = mgr or _manager()
    scene = BasicsScene(mgr, index)
    mgr.switch(scene)
    return mgr, scene


def _type(scene, fx, fy):
    scene.editor.set_lines([fx, fy])
    scene._on_text_change(scene.editor)


def _run(scene, until, limit=40.0, dt=1 / 30):
    t = 0.0
    while not until() and t < limit:
        scene.update(dt)
        t += dt
    assert until(), f"timed out in state {scene.state}"


def _draw(scene):
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


# --- step 1: Fly home ---------------------------------------------------------------------
def test_step1_starts_empty_with_grey_placeholders():
    _, scene = _open(0)
    assert scene.editor.lines == ["", ""]
    assert scene.editor.placeholders == ("5", "0")
    assert scene.counter_text == "1 / 5"
    _draw(scene)


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_counter_line_translates_the_step_title(language, monkeypatch):
    """The counter and the title are composed, so the title must be translated first."""
    from vector_drift import i18n
    from vector_drift.scenes import tutorial_basics as tb
    i18n.preferences().set_language(language)
    try:
        title = i18n.translate("Fly home")
        assert title != "Fly home"
        drawn = []
        real = tb.draw_text
        monkeypatch.setattr(tb, "draw_text",
                            lambda s, text, *a, **k: drawn.append(text) or real(s, text, *a, **k))
        _, scene = _open(0)
        _draw(scene)
        assert f"1 / 5   {title}" in drawn
    finally:
        i18n.preferences().set_language("en")


def test_step1_marks_the_play_button_until_it_is_ready_to_launch(monkeypatch):
    from vector_drift.scenes import tutorial_basics as tb
    _, scene = _open(0)
    drawn, pointers = [], []
    real = tb.draw_text
    monkeypatch.setattr(tb, "draw_text",
                        lambda s, text, *a, **k: drawn.append(text) or real(s, text, *a, **k))
    monkeypatch.setattr(tb, "draw_pointer", lambda *a, **k: pointers.append(a))
    _draw(scene)
    assert "Play" in drawn and not pointers         # named, but not pointing at it yet
    _type(scene, "5", "0")
    _draw(scene)
    assert pointers                                   # ready: an arrow points at Play


def test_step1_play_is_off_while_a_line_is_empty():
    _, scene = _open(0)
    assert not scene.run_button.enabled
    scene._try_launch()
    assert scene.state == SETUP and scene.flight is None
    _type(scene, "5", "")
    assert not scene.run_button.enabled
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0,
                                          unicode="\r", scancode=0))
    assert scene.flight is None


def _problem_texts(scene, monkeypatch):
    """Every string the editor's PROBLEMS panel draws in one frame."""
    from vector_drift import ui_editor_draw
    drawn = []
    real = ui_editor_draw.draw_text
    monkeypatch.setattr(ui_editor_draw, "draw_text",
                        lambda s, text, *a, **k: drawn.append(text) or real(s, text, *a, **k))
    _draw(scene)
    return drawn


def test_step1_problems_explain_why_play_is_off(monkeypatch):
    """Never the contradiction of a disabled Play button and "No problems"."""
    _, scene = _open(0)
    texts = _problem_texts(scene, monkeypatch)
    assert "No problems" not in texts
    assert "Fx is empty - type a formula" in texts
    assert "Fy is empty - type a formula" in texts
    _type(scene, "5", "")
    texts = _problem_texts(scene, monkeypatch)
    assert "Fy is empty - type a formula" in texts
    assert "Fx is empty - type a formula" not in texts
    # A parser error and an empty line are listed together, each exactly once.
    _type(scene, "(", "")
    error = scene.editor.errors[0][0]
    texts = _problem_texts(scene, monkeypatch)
    assert texts.count(error) == 1
    assert texts.count("Fy is empty - type a formula") == 1
    _type(scene, "5", "0")
    assert "No problems" in _problem_texts(scene, monkeypatch)


def test_step1_fx5_fy0_reaches_the_planet():
    _, scene = _open(0)
    _type(scene, "5", "0")
    assert scene.run_button.enabled
    scene._try_launch()
    assert scene.state == FLIGHT
    _run(scene, lambda: scene.state == ARRIVED)
    assert scene.flight.outcome is Outcome.REACHED
    assert scene.flight.time == pytest.approx(2.3, abs=0.05)
    assert scene.done and scene.caption[0] == "Home! Reach the planet to clear a level."
    scene.update(5.0)                       # no Win screen follows
    assert scene.manager.scene is scene and scene.can_next
    _draw(scene)


def test_step1_a_miss_just_goes_back_without_lives():
    _, scene = _open(0)
    lives = scene.lives
    _type(scene, "0", "5")
    scene._try_launch()
    _run(scene, lambda: scene.state == SETUP)
    assert scene.lives == lives
    assert scene.launch_pos == scene.level.start
    assert "life" not in scene.banner[1] and "lives" not in scene.banner[1]


def test_step1_a_time_up_flies_on_from_where_it_stopped():
    _, scene = _open(0)
    _type(scene, "0.1", "0")
    scene._try_launch()
    _run(scene, lambda: scene.state == SETUP)
    assert scene.launch_pos[0] > scene.level.start[0]


def test_step1_next_opens_step2():
    mgr, scene = _open(0)
    _type(scene, "5", "0")
    scene._try_launch()
    _run(scene, lambda: scene.done)
    scene.advance()
    assert isinstance(mgr.scene, BasicsScene) and mgr.scene.index == 1


# --- step 2: Time's up ----------------------------------------------------------------------
def test_step2_is_a_read_only_demo():
    _, scene = _open(1)
    assert scene.editor.lines == ["1", "0"]
    assert not scene.editor.enabled and not scene.run_button.enabled
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="9"))
    assert scene.editor.lines == ["1", "0"]


def test_step2_timeout_costs_no_life_and_hides_the_lives_row():
    # Basics teaches flying and reaching the planet only; lives are left to the levels.
    _, scene = _open(1)
    assert not scene.show_lives
    lives = scene.lives
    _run(scene, lambda: scene.state == HOLD)
    assert scene.lives == lives
    caption = scene.caption[0].lower()
    assert "life" not in caption and "lives" not in caption
    scene.advance()
    assert scene.lives == lives
    _draw(scene)


def test_no_basics_step_shows_lives():
    for index in range(len(_open(0)[1].steps)):
        assert not _open(index)[1].show_lives


def test_step2_times_out_then_flies_on_and_reaches():
    mgr, scene = _open(1)
    _run(scene, lambda: scene.state == HOLD)
    assert scene.pending is Outcome.TIMEOUT
    assert scene.flight.time == pytest.approx(4.0)
    assert scene.flight.x == pytest.approx(1.02, abs=0.01)
    assert scene.caption[1] == "ship" and scene.caption[0].startswith("Time's up.")
    _draw(scene)
    scene.advance()
    assert scene.state == FLIGHT
    assert scene.flight.trail[0][0] == pytest.approx(1.02, abs=0.01)    # from where it stopped
    _run(scene, lambda: scene.state == HOLD)
    assert scene.pending is Outcome.REACHED
    assert scene.flight.time == pytest.approx(3.1, abs=0.05)
    assert scene.caption[0] == "It flew on from where it stopped."
    scene.advance()
    assert mgr.scene.index == 2


# --- step 3: Out of bounds -------------------------------------------------------------------
def test_step3_goes_out_of_bounds_and_back_to_start():
    mgr, scene = _open(2)
    assert scene.editor.lines == ["0", "5"]
    _run(scene, lambda: scene.state == HOLD)
    assert scene.pending is Outcome.OUT_OF_BOUNDS
    assert scene.flight.time == pytest.approx(1.73, abs=0.02)
    assert scene.flight.y > config.WORLD_HALF_H            # stopped on the frame it left
    assert scene.caption[0] == "Out of bounds. The ship left the map."
    scene.advance()
    assert scene.state == SETUP and scene.flight is None
    assert scene.launch_pos == scene.level.start
    assert scene.caption[1] == "start"
    _draw(scene)
    scene.advance()
    assert mgr.scene.index == 3


def test_escape_closes_the_autocomplete_before_leaving():
    # As on a level: with the editor's popup open, Esc closes the popup
    # first; only the next Esc leaves the tutorial.
    mgr, scene = _open(0)
    for ch in "si":
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    assert scene.editor.completion_open()
    _key(scene, pygame.K_ESCAPE)
    assert mgr.scene is scene
    assert not scene.editor.completion_open()
    _key(scene, pygame.K_ESCAPE)
    assert isinstance(mgr.scene, LevelSelectScene)


# --- steps 4 and 5: Blocks, Help --------------------------------------------------------------
def _key(scene, key):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0,
                                         unicode="", scancode=0))


def _press(scene, pos):
    scene._mouse_pos = pos
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0),
                                         buttons=(0, 0, 0)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1))


def _add_block(scene, kind="push"):
    """Pick a block in the + Add block menu (the operator group is row 0)."""
    from vector_drift.field_blocks import BLOCK_IDS

    scene._place_add_button()
    _press(scene, scene.add_button.rect.center)
    assert scene.add_menu_open
    _press(scene, scene.add_menu_item_rect(BLOCK_IDS.index(kind) + 1).center)


def test_the_blocks_step_falls_back_to_text_when_the_tabs_are_off(monkeypatch):
    monkeypatch.setattr(config, "BUILDER_TAB", False)
    _, scene = _open(3)
    assert not scene.builder_tabs_shown
    _type(scene, "5", "0")
    assert scene.run_button.enabled
    scene._try_launch()
    _run(scene, lambda: scene.done)


def test_step4_builds_the_field_on_the_blocks_tab():
    mgr, scene = _open(3)
    assert scene.step.title == "Blocks" and scene.step.blocks
    assert scene.builder_tabs_shown and scene.on_blocks_tab
    assert not scene.builder_tabs[0].enabled            # the Text tab is locked
    _press(scene, scene.builder_tabs[0].rect.center)
    assert scene.on_blocks_tab
    assert not scene.run_button.enabled                 # no block, no formula
    _add_block(scene, "push")
    assert len(scene.block_list.blocks) == 1
    assert scene.run_button.enabled
    _press(scene, scene.block_remove_rect(0).center)
    assert not scene.block_list.blocks and not scene.run_button.enabled
    _add_block(scene, "push")
    assert scene.run_button.enabled
    scene._try_launch()
    _run(scene, lambda: scene.done)
    assert scene.flight.outcome is Outcome.REACHED
    assert scene.caption[0] == "Home! The block wrote the formulas for you."
    _draw(scene)
    scene.advance()
    assert isinstance(mgr.scene, BasicsScene) and mgr.scene.index == 4


def test_step5_opens_a_demo_hint_and_starts_playing():
    mgr, scene = _open(4)
    assert scene.caption[1] == "hint"
    _draw(scene)
    assert scene.ai_button.enabled                         # this time it is usable
    click = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                               pos=scene.ai_button.rect.center)
    scene.handle_event(click)
    assert scene.hint_popup is not None
    _draw(scene)
    # The pages run to the note; Esc closes the popup, not the tutorial.
    _key(scene, pygame.K_RETURN)
    _key(scene, pygame.K_RETURN)
    assert scene.hint_popup.page == scene.hint_popup.answer_page
    _draw(scene)
    _key(scene, pygame.K_ESCAPE)
    assert scene.hint_popup is None and mgr.scene is scene
    pos = scene.card_button.rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos))
    assert isinstance(mgr.scene, LevelSelectScene)


# --- leaving and side effects ------------------------------------------------------------------
@pytest.mark.parametrize("index", [0, 1, 2, 3, 4])
def test_esc_leaves_to_level_select_and_gives_the_session_back(index):
    mgr = _manager()
    mgr.session.fx_text, mgr.session.fy_text = "x", "y"
    mgr.session.level_id = 4
    _, scene = _open(index, mgr)
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0,
                                          unicode="", scancode=0))
    assert isinstance(mgr.scene, LevelSelectScene)
    assert (mgr.session.fx_text, mgr.session.fy_text, mgr.session.level_id) == ("x", "y", 4)


def test_basics_changes_no_coins_progress_records_or_replays(monkeypatch):
    from vector_drift.account import integration
    saves = []
    monkeypatch.setattr(integration, "save_progress", lambda *a, **k: saves.append(a))
    mgr = _manager()
    session = mgr.session
    money, records, replays = session.money, dict(session.records), list(session.replays or [])
    unlocked, counters = dict(session.achievements), dict(session.achievement_progress)
    _, scene = _open(0, mgr)
    _type(scene, "0", "5")
    scene._try_launch()
    _run(scene, lambda: scene.state == SETUP)
    _type(scene, "5", "0")
    scene._try_launch()
    _run(scene, lambda: scene.done)
    for index in (1, 2):
        scene.advance()
        scene = mgr.scene
        _run(scene, lambda: scene.state == HOLD)
        scene.advance()
        _run(scene, lambda: scene.state in (HOLD, SETUP))
    assert session.money == money and session.records == records
    assert list(session.replays or []) == replays
    assert saves == []
    assert session.achievements == unlocked and session.achievement_progress == counters


def test_basics_hides_lives_and_assist_buttons():
    _, scene = _open(0)
    assert not scene.show_lives and not scene.show_assists and not scene.show_level_row
    pos = scene.ai_button.rect.center
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos))
    assert scene.hint_popup is None and not scene.ai_popup


def test_basics_keeps_its_buttons_hidden_and_shows_no_ability_slots():
    _, scene = _open(0)
    assert not scene.show_abilities                     # abilities do nothing in the tutorial
    assert not hasattr(scene, "inventory_button")
    assert not hasattr(scene, "prev_ship") and not hasattr(scene, "next_ship")
    hidden = scene._hidden_buttons()
    assert {scene.level_button, scene.ai_button} == set(hidden)
    for button in hidden:
        pos = button.rect.center
        scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))
    assert scene.manager.scene is scene                 # level button did not leave
    assert scene.hint_popup is None and not scene.ai_popup
    assert scene._hovered_ability() is None
    _draw(scene)
