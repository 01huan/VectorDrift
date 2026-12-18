"""Formula parameters: a*(5 - x) gets a slider for a on the game screen."""

import math
from types import SimpleNamespace

import pygame
import pytest

from vector_drift.expr_parser import ParseError, diagnose_expression, parse_expression
from vector_drift.formula_params import (
    PARAM_MAX, PARAM_MIN, clamp, find_params, format_value, is_param_name, substitute,
)
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game import ARRIVED, FLIGHT, SETUP, GameScene


# --- the parser --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "text, params, x, expected",
    [
        ("a*(5 - x)", {"a": 2}, 1, 8),
        ("a(x + 1)", {"a": 3}, 1, 6),
        ("2a", {"a": 1.5}, 0, 3),
        ("-a^2", {"a": 3}, 0, -9),
        ("a + b", {"a": 1, "b": 2}, 0, 3),
        ("A*x", {"a": 4}, 2, 8),
    ],
)
def test_a_parameter_reads_as_its_value(text, params, x, expected):
    assert parse_expression(text, params).evaluate(x, 0) == pytest.approx(expected)


def test_without_a_value_a_parameter_is_still_an_unknown_symbol():
    with pytest.raises(ParseError) as exc_info:
        parse_expression("a*x")
    assert exc_info.value.message == "Unknown symbol 'a'"
    expr, error, pos = diagnose_expression("2*b", {"a": 1})
    assert expr is None and error == "Unknown symbol 'b'" and pos == 2


def test_values_are_part_of_the_parse_cache_key():
    assert parse_expression("a", {"a": 1}).evaluate() == 1
    assert parse_expression("a", {"a": 2}).evaluate() == 2


# --- names, values and substitution ------------------------------------------------------
@pytest.mark.parametrize("name, ok", [("a", True), ("k", True), ("A", True), ("x", False),
                                      ("y", False), ("e", False), ("ab", False), ("pi", False),
                                      ("é", False)])
def test_parameter_names_are_single_letters_other_than_x_y_and_e(name, ok):
    assert is_param_name(name) is ok


def test_find_params_lists_names_in_order_of_first_use():
    assert find_params("b*x + a", "a*y + c + B") == ["b", "a", "c"]
    assert find_params("sin(x) + e + pi*y") == []
    assert find_params("a +* (", "k") == ["a", "k"]       # a syntax error still shows its letters
    assert find_params("1.2.3 + a") == []                   # text that does not tokenize: none
    assert find_params("ax + by", "2kxy") == ["a", "b", "k"]


@pytest.mark.parametrize("value, expected", [(1.0, 1.0), (2.345, 2.3), (-0.06, -0.1),
                                             (99, PARAM_MAX), (-99, PARAM_MIN), ("x", 1.0),
                                             (float("nan"), 1.0)])
def test_clamp_keeps_values_on_the_slider(value, expected):
    assert clamp(value) == pytest.approx(expected)


def test_a_huge_saved_value_is_dropped_instead_of_overflowing():
    # A saved or community function can carry an int too large for float():
    # the Lab documentedly drops broken data, so clamp falls back to the default.
    assert clamp(10**400) == 1.0
    assert clamp(-(10**400)) == 1.0


@pytest.mark.parametrize("value, text", [(1.0, "1"), (-2.5, "-2.5"), (0.1, "0.1"), (0.0, "0"),
                                         (-0.0, "0"), (10, "10"), (0.30000000000000004, "0.3")])
def test_values_are_written_as_typed(value, text):
    assert format_value(value) == text
    assert "e" not in format_value(value)


@pytest.mark.parametrize(
    "text, values, typed",
    [
        ("a*(5 - x)", {"a": 1.5}, "(1.5)*(5 - x)"),
        ("2a", {"a": -2}, "2(-2)"),
        ("-a^2 + b", {"a": 3, "b": 0.5}, "-(3)^2 + (0.5)"),
        ("a + q", {"a": 1}, "(1) + q"),
        ("1.2.3 a", {"a": 1}, "1.2.3 a"),
        ("ax + by", {"a": 2, "b": 0.5}, "(2)x + (0.5)y"),
        ("asin(x)", {"a": 3}, "(3)sin(x)"),
    ],
)
def test_substitute_writes_each_value_in_brackets(text, values, typed):
    assert substitute(text, values) == typed


@pytest.mark.parametrize("text", ["2a", "-a^2", "a(x + 1)", "x^a", "a/b - b*a", "A*x", "ax + by",
                                  "2abx", "asin(x)", "bcos^2(x)"])
def test_substituted_text_means_the_same_as_the_parameters(text):
    values = {"a": -1.5, "b": 2}
    with_params = parse_expression(text, values).evaluate(1.25, 0.5)
    typed = parse_expression(substitute(text, values)).evaluate(1.25, 0.5)
    assert typed == pytest.approx(with_params)


# --- the game screen ---------------------------------------------------------------------
pytestmark_scene = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _scene(fx, fy, level_id=1, manager=None):
    manager = manager or _manager()
    manager.session.level_id = level_id
    manager.session.fx_text, manager.session.fy_text = fx, fy
    scene = GameScene(manager)
    manager.switch(scene)
    return scene


def _click(scene, pos, button=1):
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=button, pos=pos))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=button, pos=pos))


def _fly(scene):
    scene._try_launch()
    while scene.state == FLIGHT:
        scene.update(0.05)


@pytestmark_scene
def test_a_letter_in_the_formulas_becomes_a_slider():
    scene = _scene("a*(5 - x)", "0")
    assert scene.valid and not any(scene.editor.errors)
    assert scene.param_panel.names == ["a"]
    assert scene.editor.footer_title == "PARAMETERS"
    assert scene.field.at(1, 0)[0] == pytest.approx(4)        # a starts at 1


@pytestmark_scene
def test_asin_in_the_game_is_a_times_sin():
    scene = _scene("asin(x)", "0")
    assert scene.valid and scene.param_panel.names == ["a"]
    assert scene.field.at(1, 0)[0] == pytest.approx(math.sin(1))


@pytestmark_scene
def test_without_letters_the_footer_is_telemetry():
    scene = _scene("5 - x", "0")
    assert scene.param_panel.names == []
    assert scene.editor.footer_title == "TELEMETRY"


@pytestmark_scene
def test_clicking_a_track_sets_the_value_and_redraws_the_field():
    scene = _scene("a*(5 - x)", "0")
    area = scene.editor.footer_body
    left, right, y = scene.param_panel.track(area, 0)
    _click(scene, (right, y))
    assert scene.session.param_values["a"] == PARAM_MAX
    assert scene.field.at(1, 0)[0] == pytest.approx(PARAM_MAX * 4)
    _click(scene, ((left + right) // 2, y))
    assert abs(scene.session.param_values["a"]) <= 0.1


@pytestmark_scene
def test_dragging_and_the_wheel_change_the_value(monkeypatch):
    scene = _scene("a*x", "b*y")
    area = scene.editor.footer_body
    left, right, y = scene.param_panel.track(area, 1)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(left, y)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(right, y), rel=(1, 0), buttons=(1, 0, 0)))
    assert scene.session.param_values["b"] == PARAM_MAX
    assert scene.field.at(0, 1)[1] == pytest.approx(PARAM_MIN)     # the click, not the move yet...
    scene.update(0.016)
    assert scene.field.at(0, 1)[1] == pytest.approx(PARAM_MAX)     # ...in the next update
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(right, y)))
    assert scene.session.param_values["b"] == PARAM_MAX
    assert scene.session.param_values["a"] == 1.0                  # only the dragged row moved

    row = scene.param_panel.row_rect(area, 0)
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: row.center)
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=3))
    assert scene.session.param_values["a"] == pytest.approx(1.3)
    assert scene.field.at(2, 0)[0] == pytest.approx(2.6)


@pytestmark_scene
def test_the_wheel_finds_the_row_under_the_mouse_in_a_scaled_window(monkeypatch):
    # A resized window shows the canvas at another scale: the wheel must use
    # the mouse in canvas coordinates (manager.map_display_point), not the
    # window's own pixels, or it changes the wrong row.
    manager = _manager()
    manager.map_display_point = lambda pos: (pos[0] // 2, pos[1] // 2)
    scene = _scene("a*x", "b*y", manager=manager)
    area = scene.editor.footer_body
    row = scene.param_panel.row_rect(area, 1)
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: (row.centerx * 2, row.centery * 2))
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=3))
    assert scene.session.param_values["b"] == pytest.approx(1.3)
    assert scene.session.param_values["a"] == 1.0


@pytestmark_scene
def test_the_pause_menu_ends_a_slider_drag():
    # The button is released over the pause menu, so the panel never sees
    # it: after Resume a plain mouse move must not keep dragging the slider.
    scene = _scene("a*x", "0")
    area = scene.editor.footer_body
    left, right, y = scene.param_panel.track(area, 0)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(left, y)))
    escape = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="")
    scene.handle_event(escape)
    assert scene.pause_menu is not None
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(left, y)))
    scene.handle_event(escape)
    assert scene.pause_menu is None
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(right, y), rel=(1, 0), buttons=(0, 0, 0)))
    assert scene.session.param_values["a"] == pytest.approx(PARAM_MIN)


@pytestmark_scene
def test_more_than_three_parameters_scroll_into_view(monkeypatch):
    scene = _scene("a + b + c + d", "0")
    assert scene.param_panel.names == ["a", "b", "c", "d"]
    assert scene.valid
    area = scene.editor.footer_body
    assert scene.param_panel.visible_count(area) == 3
    assert scene.param_panel.max_scroll(area) == 1
    row = scene.param_panel.row_rect(area, 0)
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: row.center)
    scene.handle_event(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1))
    assert scene.param_panel.scroll == 1
    # The fourth row is on screen now, and its slider works.
    left, right, y = scene.param_panel.track(area, 3)
    assert area.top <= y < area.bottom
    _click(scene, (right, y))
    assert scene.session.param_values["d"] == PARAM_MAX


@pytestmark_scene
def test_the_hidden_parameter_panel_takes_nothing_on_the_blocks_tab():
    scene = _scene("a + b", "0")
    area = scene.editor.footer_body
    _left, right, y = scene.param_panel.track(area, 0)
    scene.set_editor_mode("blocks")
    before = dict(scene.session.param_values)
    _click(scene, (right, y))                 # where the slider was, now Builder space
    assert dict(scene.session.param_values) == before


@pytestmark_scene
def test_the_sliders_are_only_there_while_setting_up():
    scene = _scene("a", "0")
    scene._try_launch()
    assert scene.state == FLIGHT
    assert scene.editor.footer_title == "TELEMETRY"
    area = scene.editor.footer_body
    _left, right, y = scene.param_panel.track(area, 0)
    _click(scene, (right, y))
    assert scene.session.param_values["a"] == 1.0                  # in flight the slider is gone


@pytestmark_scene
def test_the_replay_keeps_the_formula_with_the_values_written_in():
    manager = _manager()
    manager.session.param_values["a"] = -2.0
    scene = _scene("a*(x + 7)", "0", manager=manager)
    _fly(scene)
    rec = manager.session.replays[0]
    assert rec["fx_text"] == "(-2)*(x + 7)"
    assert parse_expression(rec["fx_text"]).evaluate(1, 0) == pytest.approx(-16)


@pytestmark_scene
def test_a_clear_keeps_the_formula_with_the_values_written_in():
    from vector_drift.scenes.win import WinScene

    manager = _manager()
    manager.session.param_values["a"] = 5.0
    scene = _scene("a", "0", manager=manager)
    _fly(scene)
    assert scene.state == ARRIVED
    while manager.session.stats.get("fx") is None:
        scene.update(0.1)
    assert manager.session.stats["fx"] == "(5)"
    assert WinScene(manager)._current_formulas() == ("(5)", "0")


@pytestmark_scene
def test_slider_values_last_for_the_session():
    manager = _manager()
    scene = _scene("a*x", "0", manager=manager)
    scene.session.param_values["a"] = 3.0
    again = _scene("a*x", "0", manager=manager)                    # a retry builds a new scene
    assert again.field.at(2, 0)[0] == pytest.approx(6)
    assert again.state == SETUP


@pytestmark_scene
def test_the_tutorial_has_no_parameters():
    from vector_drift.scenes.tutorial_play import TutorialGameScene
    from vector_drift.tutorial import TutorialMap

    manager = _manager()
    level = TutorialMap(start=(0.0, 0.0), target=None).level("t")
    scene = TutorialGameScene(manager, level, "a*x", "0")
    manager.switch(scene)
    assert scene.param_panel is None
    assert scene.editor.errors[0] == ("Unknown symbol 'a'", 0)
    assert scene.editor.footer_title == "TELEMETRY"


def test_math_is_unchanged_for_formulas_without_letters():
    assert parse_expression("2pi*x", {}).evaluate(1, 0) == pytest.approx(2 * math.pi)


@pytestmark_scene
def test_launching_mid_drag_flies_the_value_dragged_to():
    manager = _manager()
    scene = _scene("a*(x + 7)", "0", manager=manager)
    area = scene.editor.footer_body
    left, right, y = scene.param_panel.track(area, 0)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(left, y)))
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(right, y), rel=(1, 0), buttons=(1, 0, 0)))
    scene._try_launch()
    assert scene.state == FLIGHT
    assert scene.field.at(-6, 0)[0] == pytest.approx(PARAM_MAX)
