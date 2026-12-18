"""The Function Lab: writing, naming and saving a force function."""

import pygame
import pytest

from types import SimpleNamespace

from vector_drift import config
from vector_drift.function_library import (
    SavedFunction,
    clean_name,
    find_function,
    library_from_rows,
    library_to_rows,
    make_function,
)
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.function_lab import FunctionLabScene, PROBE_START
from vector_drift.scenes.levels import LevelSelectScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def _click(scene, rect):
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=rect.center))
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=rect.center))


def _type(scene, text):
    for char in text:
        scene.editor.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=char))


def _type_in(scene, field, text):
    """Type `text` into one of the lab's text fields (replacing what is there)."""
    _click(scene, field.rect)
    field.set_text("")
    for char in text:
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=char))


# --- the data model -------------------------------------------------------------

def test_clean_name_never_returns_an_empty_name():
    assert clean_name("  ") == "Untitled"
    assert clean_name(None) == "Untitled"
    assert clean_name("  my  field ") == "my field"
    assert len(clean_name("x" * 100)) == 40


def test_library_rows_round_trip():
    function = make_function("vortex", "-y", "x")
    rows = library_to_rows([function])
    assert rows == [{"id": function.id, "name": "vortex", "fx": "-y", "fy": "x"}]
    restored = library_from_rows(rows)
    assert restored == [function]
    assert find_function(restored, function.id) == function
    assert find_function(restored, "nope") is None


def test_the_blocks_of_a_function_survive_the_profile():
    function = make_function("combo", "2", "0", blocks=[{"kind": "push"}])
    rows = library_to_rows([function])
    assert rows[0]["blocks"] == [{"kind": "push"}]
    assert library_from_rows(rows) == [function]
    # A broken entry is dropped, never a crash.
    restored = library_from_rows([{"id": "a", "fx": "x", "fy": "y",
                                   "blocks": ["junk", {"kind": "push"}]}])[0]
    assert restored.blocks == ({"kind": "push"},)


def test_broken_library_rows_are_skipped():
    rows = [{"name": "no formulas"}, {"fx": "x"}, "not a row", {"fx": "x", "fy": "y"}]
    restored = library_from_rows(rows)
    assert len(restored) == 1
    assert (restored[0].fx, restored[0].fy) == ("x", "y")


def test_duplicate_ids_get_a_new_one():
    restored = library_from_rows([{"id": "a", "fx": "x", "fy": "y"},
                                  {"id": "a", "fx": "z", "fy": "w"}])
    assert len({function.id for function in restored}) == 2
    # Every other field survives the id change.
    assert {(f.fx, f.fy) for f in restored} == {("x", "y"), ("z", "w")}


def test_library_rows_are_normalized_like_new_functions():
    restored = library_from_rows([{
        "id": "a", "name": "n", "fx": "x", "fy": "y",
        "description": "  first\n\nsecond  ",
        "source": "  community  ", "community_id": "   ",
    }])[0]
    assert restored.description == "first second"
    assert restored.source == "community"
    assert restored.community_id is None


def test_from_community_follows_the_source_or_the_row_id():
    base = dict(id="a", name="n", fx="x", fy="y")
    assert SavedFunction(**base, source="community").from_community
    assert SavedFunction(**base, community_id="row-1").from_community
    assert not SavedFunction(**base).from_community


def test_unique_name_never_exceeds_the_name_limit():
    from vector_drift.function_library import MAX_NAME_LEN, unique_name

    base = "x" * MAX_NAME_LEN
    taken = [SavedFunction(id=str(n), name=candidate, fx="0", fy="0")
             for n, candidate in enumerate(
                 [base] + [f"{'x' * (MAX_NAME_LEN - 5)} ({n})" for n in range(2, 100)])]
    name = unique_name(base, taken)
    assert len(name) <= MAX_NAME_LEN


def test_trace_probe_validates_its_inputs_and_keeps_the_start():
    from vector_drift.expr_parser import parse_expression
    from vector_drift.function_preview import trace_probe
    from vector_drift.physics import ForceField

    field = ForceField.from_exprs(parse_expression("0"), parse_expression("0"))
    assert trace_probe(field, mass=0) == []
    probe = trace_probe(field, start=(-6.0, 0.0), steps=3)
    assert probe[0] == (-6.0, 0.0)
    assert len(probe) == 4


# --- the level select ------------------------------------------------------------

def test_level_select_has_a_function_lab_button():
    manager = _manager()
    scene = LevelSelectScene(manager)
    manager.switch(scene)
    assert scene.lab_button.label == "Function Lab"
    _click(scene, scene.lab_button.rect)
    assert isinstance(manager.scene, FunctionLabScene)


# --- the lab ---------------------------------------------------------------------

def test_saving_stores_the_function_in_the_library():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _type(scene, "x")
    scene.editor.set_lines(["-y", "x"])
    scene.name_input.set_text("vortex")
    _click(scene, scene.save_button.rect)
    library = manager.session.function_library
    assert len(library) == 1
    assert (library[0].name, library[0].fx, library[0].fy) == ("vortex", "-y", "x")


def test_an_invalid_formula_is_not_saved():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["x +", "y"])
    assert not scene.valid
    _click(scene, scene.save_button.rect)
    assert manager.session.function_library == []
    assert "fix the formulas" in scene.message.lower()


def test_the_library_rows_offer_load_and_delete_only():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["-y", "x"])
    scene.name_input.set_text("vortex")
    _click(scene, scene.save_button.rect)
    assert set(scene.rows[0][2]) == {"load", "delete"}


def test_deleting_the_imported_function_clears_the_import():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["-y", "x"])
    scene.name_input.set_text("vortex")
    _click(scene, scene.save_button.rect)
    # An older profile may still name an imported function: deleting it clears it.
    manager.session.imported_function_id = manager.session.function_library[0].id
    _click(scene, scene.rows[0][2]["delete"].rect)
    assert manager.session.function_library == []
    assert manager.session.imported_function_id is None


def test_loading_a_function_puts_it_into_the_editor():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["-y", "x"])
    scene.name_input.set_text("vortex")
    _click(scene, scene.save_button.rect)
    scene.editor.set_lines(["", ""])
    _click(scene, scene.rows[0][2]["load"].rect)
    assert scene.editor.lines == ["-y", "x"]
    assert scene.name_input.text == "vortex"


def test_saving_twice_updates_the_same_function():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["-y", "x"])
    scene.name_input.set_text("vortex")
    _click(scene, scene.save_button.rect)
    scene.editor.set_lines(["y", "-x"])
    _click(scene, scene.save_button.rect)
    assert len(manager.session.function_library) == 1
    assert manager.session.function_library[0].fx == "y"


def test_the_lab_draws_without_a_display():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.editor.set_lines(["x", "y"])
    scene.draw(surface)
    scene.update(0.016)


def test_typing_in_the_name_field_stays_out_of_the_editor():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("text")          # the lab opens on the Blocks tab
    _click(scene, scene.name_input.rect)
    for char in "abc":
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=char))
    assert scene.name_input.text == "abc"
    assert scene.editor.lines == ["", ""]


def test_typing_in_the_editor_stays_out_of_the_name_field():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.set_editor_mode("text")          # the lab opens on the Blocks tab
    _click(scene, scene.editor.text_area(0))
    for char in "xy":
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=char))
    assert scene.editor.lines[0] == "xy"
    assert scene.name_input.text == ""


def test_the_new_button_empties_the_editor():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["x", "y"])
    scene.name_input.set_text("vortex")
    _click(scene, scene.new_button.rect)
    assert scene.editor.lines == ["", ""]
    assert scene.name_input.text == ""


def test_a_long_library_is_paged():
    manager = _manager()
    manager.session.function_library = [make_function(f"f{i}", "x", "y") for i in range(10)]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    assert scene.page_count == 2
    assert len(scene.rows) == 7
    assert scene.prev_button.enabled is False
    assert scene.next_button.enabled is True
    _click(scene, scene.next_button.rect)
    assert scene.page == 1
    assert len(scene.rows) == 3
    assert scene.prev_button.enabled is True
    _click(scene, scene.prev_button.rect)
    assert scene.page == 0


def test_a_formula_with_variables_is_valid():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["a*x", "b"])
    assert scene.valid
    assert scene.field is not None
    assert scene.probe


def test_many_variables_are_allowed():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["a*b*c*d*x", "b + e"])     # more than the game's 3 sliders
    assert scene.valid
    assert scene.editor.errors == [None, None]
    assert scene.field is not None


def test_a_function_with_a_variable_saves_as_typed():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["a*x", "0"])
    scene.name_input.set_text("scaled")
    _click(scene, scene.save_button.rect)
    assert manager.session.function_library[0].fx == "a*x"


def test_the_lab_previews_the_field():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["-y", "x"])
    assert scene.valid
    assert scene.field_layer is not None
    assert scene.max_force > 0
    assert scene.probe                       # the probe moved


# --- the probe's start point ----------------------------------------------------

def test_the_start_point_is_the_default_one():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    assert (scene.start_x, scene.start_y) == PROBE_START
    assert scene.start_x_input.text == "-6"
    assert scene.start_y_input.text == "0"
    assert scene.start_error == {}


def test_the_start_point_can_be_written_in():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["0", "0"])       # a field without force
    _type_in(scene, scene.start_x_input, "3")
    _type_in(scene, scene.start_y_input, "2.5")
    assert (scene.start_x, scene.start_y) == (3.0, 2.5)
    assert scene.start_error == {}
    assert scene.probe[0] == (3.0, 2.5)      # the probe starts there


def test_a_start_point_that_is_not_a_number_is_refused():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _type_in(scene, scene.start_x_input, "abc")
    assert scene.start_x == PROBE_START[0]    # the last good value is kept
    assert "x" in scene.start_error
    assert "number" in scene.message.lower()
    scene.start_x_input.set_text("-6")
    assert scene.start_error == {}
    assert scene.start_x == -6.0


def test_a_start_point_outside_the_preview_is_refused():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _type_in(scene, scene.start_y_input, "999")
    assert scene.start_y == PROBE_START[1]
    assert "y" in scene.start_error
    assert "inside the preview" in scene.message.lower()


def test_the_reset_button_puts_the_default_start_back():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _type_in(scene, scene.start_x_input, "3")
    _type_in(scene, scene.start_y_input, "2")
    _click(scene, scene.start_reset_button.rect)
    assert (scene.start_x, scene.start_y) == PROBE_START
    assert scene.start_x_input.text == "-6"
    assert scene.start_y_input.text == "0"
    assert scene.start_error == {}


def test_clicking_the_preview_moves_the_probe_start():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["0", "0"])
    _click(scene, scene.plot_rect)
    assert scene.start_x == pytest.approx(0.0, abs=0.05)
    assert scene.start_y == pytest.approx(0.0, abs=0.05)
    assert scene.start_error == {}


def test_typing_in_a_coordinate_field_stays_out_of_the_editor():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["x", "y"])
    _type_in(scene, scene.start_x_input, "5")
    assert scene.editor.lines == ["x", "y"]
    assert scene.name_input.text == ""


def test_the_lab_draws_with_a_start_point():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.editor.set_lines(["-y", "x"])
    _type_in(scene, scene.start_x_input, "1")
    scene.draw(surface)


def test_a_start_point_where_the_force_cannot_be_used_is_reported():
    manager = _manager()
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    scene.editor.set_lines(["1/x", "0"])      # a pole at the origin
    _type_in(scene, scene.start_x_input, "0")
    # The probe only holds its release point: it never moved.
    assert scene.probe == [(0.0, 0.0)]
    assert "cannot be used" in scene._no_probe_reason()


# --- using the function in a normal level ----------------------------------------

def test_the_imported_function_starts_the_level():
    manager = _manager()
    function = make_function("vortex", "-y", "x")
    manager.session.function_library = [function]
    manager.session.imported_function_id = function.id
    scene = LevelSelectScene(manager)
    manager.switch(scene)
    scene._start(1)
    assert manager.session.fx_text == "-y"
    assert manager.session.fy_text == "x"
    assert manager.scene.editor.lines == ["-y", "x"]


def test_without_an_imported_function_the_level_starts_empty():
    manager = _manager()
    scene = LevelSelectScene(manager)
    manager.switch(scene)
    scene._start(1)
    assert manager.session.fx_text == ""
    assert manager.session.fy_text == ""


# --- persistence ------------------------------------------------------------------

def test_the_library_is_saved_in_the_profile():
    from vector_drift.account.integration import (
        session_to_guest_profile,
        session_to_profile,
    )

    manager = _manager()
    function = make_function("vortex", "-y", "x")
    manager.session.function_library = [function]
    manager.session.imported_function_id = function.id
    profile = session_to_guest_profile(manager.session)
    assert profile.stats["function_library"] == library_to_rows([function])
    assert profile.stats["imported_function_id"] == function.id
    assert session_to_profile(manager.session, "guest").stats["function_library"]


def test_the_library_comes_back_with_the_profile():
    from vector_drift.account.integration import apply_profile_to_session, session_to_profile

    manager = _manager()
    function = make_function("vortex", "-y", "x")
    manager.session.function_library = [function]
    manager.session.imported_function_id = function.id
    profile = session_to_profile(manager.session, "guest")

    other = _manager()
    apply_profile_to_session(other.session, profile, "guest")
    assert other.session.function_library == [function]
    assert other.session.imported_function_id == function.id
    assert other.session.imported_function.name == "vortex"


def test_deleting_the_local_data_clears_the_library():
    from vector_drift.account.integration import reset_session_to_guest

    manager = _manager()
    manager.session.function_library = [make_function("vortex", "-y", "x")]
    manager.session.imported_function_id = "abc"
    reset_session_to_guest(manager.session)
    assert manager.session.function_library == []
    assert manager.session.imported_function_id is None


def test_a_replay_handoff_says_so_and_opens_the_text_tab():
    scene = FunctionLabScene(_manager(), fx_text="x - y", fy_text="sin(x)",
                             from_replay=True)
    assert scene.editor_mode == "text"
    assert "replay" in scene.message.lower()


def test_opening_with_formulas_prefills_the_editor_and_validates_them():
    scene = FunctionLabScene(_manager(), fx_text="x - y", fy_text="sin(x)")

    assert scene.editor.lines == ["x - y", "sin(x)"]
    assert scene.valid is True
    assert scene.field is not None


def test_a_formula_prefill_keeps_the_library_untouched():
    manager = _manager()
    scene = FunctionLabScene(manager, fx_text="x", fy_text="y")

    assert manager.session.function_library == []
    assert scene.editing_id is None


def test_an_invalid_prefill_is_shown_with_its_errors():
    scene = FunctionLabScene(_manager(), fx_text="x +", fy_text="y")

    assert scene.valid is False
    assert scene.editor.errors[0] is not None


def test_back_goes_to_the_level_select_by_default():
    manager = _manager()
    scene = FunctionLabScene(manager)
    assert scene.back_button.label == "Levels"

    scene._to_levels()

    assert isinstance(manager.scene, LevelSelectScene)


def test_the_community_keeps_the_lab_handoff():
    manager = _manager()
    target = SimpleNamespace(music=None)
    scene = FunctionLabScene(manager, fx_text="x - 2", fy_text="sin(y)",
                             back_to=lambda: target)
    scene.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1,
                                          pos=scene.community_button.rect.center))

    browser = manager.scene
    lab = browser.back_to(manager)        # what the Community's Back button does

    assert isinstance(lab, FunctionLabScene)
    assert lab.editor.lines == ["x - 2", "sin(y)"]
    assert lab.back_to() is target


def test_the_community_round_trip_keeps_the_editing_context():
    manager = _manager()
    manager.session.function_library = [make_function("foo", "-y", "x")]
    scene = FunctionLabScene(manager)
    manager.switch(scene)
    _click(scene, scene.rows[0][2]["load"].rect)       # edit "foo"
    scene.desc_input.set_text("spins the ship")
    scene.tags_input.set_text("orbit, spin")
    _click(scene, scene.community_button.rect)

    lab = manager.scene.back_to(manager)                # what the Community's Back does

    assert lab.editing_id == manager.session.function_library[0].id
    assert lab.name_input.text == "foo"
    assert lab.desc_input.text == "spins the ship"
    assert lab.tags_input.text == "orbit, spin"
    _click(lab, lab.save_button.rect)
    library = manager.session.function_library
    assert [function.name for function in library] == ["foo"]   # updated, not a new one
    assert library[0].description == "spins the ship"


def test_back_can_return_to_the_calling_scene():
    manager = _manager()
    target = SimpleNamespace(music=None)
    scene = FunctionLabScene(manager, back_to=lambda: target)
    assert scene.back_button.label == "Replays"

    scene._to_levels()

    assert manager.scene is target


def test_the_preview_shows_the_coordinate_under_the_mouse(monkeypatch):
    from vector_drift.scenes import function_lab as lab_module

    scene = FunctionLabScene(_manager())
    seen = []
    monkeypatch.setattr(lab_module, "canvas_mouse_position",
                        lambda _manager: scene.plot_rect.center)
    monkeypatch.setattr(lab_module, "draw_coordinate_readout",
                        lambda surface, pos, viewport: seen.append((pos, viewport)))
    scene._draw_plot(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert seen == [(scene.plot_rect.center, scene.viewport)]
