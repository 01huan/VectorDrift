"""The block editor panel: sliders and option toggles for one field block.

The panel only knows its Block and which of the block's names it may change;
the lesson's block pages and the coming Builder both use it.
"""

import subprocess
import sys

import pygame
import pytest

from vector_drift import config
from vector_drift.field_blocks import Block, block_spec
from vector_drift.scenes.block_editor import BlockEditor, Slider

pytestmark = pytest.mark.usefixtures("pygame_display")

AREA = pygame.Rect(40, 300, 460, 200)


def _editor(block=None, editable=("a", "b", "direction"), **kwargs):
    block = block if block is not None else Block("swirl")
    return BlockEditor(block, editable, AREA, **kwargs)


def _down(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)


def _move(pos):
    return pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(1, 0, 0))


def _up(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos)


def _key(key):
    return pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0)


def _at_share(slider, share):
    """The screen point ``share`` of the way along ``slider``'s track."""
    left, right, y = slider.track()
    return (round(left + share * (right - left)), y)


def _spec(kind, name):
    return next(p for p in block_spec(kind).params if p.name == name)


# --- what it shows ----------------------------------------------------------------------------
def test_only_the_editable_names_get_a_row_in_the_given_order():
    editor = _editor(editable=("b", "direction"))
    assert [row.name for row in editor.rows] == ["b", "direction"]
    assert [row.kind for row in editor.rows] == ["param", "option"]
    assert _editor(editable=("sx",)).sliders()[0].name == "sx"


def test_a_name_the_block_does_not_have_is_refused():
    with pytest.raises(ValueError, match="'k' is not a parameter or option of swirl"):
        _editor(editable=("a", "k"))


def test_the_rows_are_stacked_inside_the_area_and_say_their_height():
    editor = _editor()
    rects = [row.rect for row in editor.rows]
    assert all(AREA.contains(r) for r in rects)
    assert all(a.bottom <= b.top for a, b in zip(rects, rects[1:]))
    assert editor.height == rects[-1].bottom - AREA.top


def test_a_slider_takes_its_range_and_step_from_the_toml():
    slider = _editor(Block("pull"), ("k",)).sliders()[0]
    spec = _spec("pull", "k")
    assert (slider.min, slider.max, slider.step) == (spec.min, spec.max, spec.step)
    assert slider.label == spec.label and slider.value == 1.0


def test_an_option_row_has_one_toggle_per_value_with_the_toml_labels():
    editor = _editor(editable=("direction",))
    (row,) = editor.rows
    assert [b.label for b in row.buttons] == ["Counterclockwise", "Clockwise"]
    assert [b.style for b in row.buttons] == ["primary", "plain"]        # the current one is lit
    assert row.label == "Direction"


def test_it_draws_without_error_and_dims_while_locked():
    editor = _editor()
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    editor.draw(surface)
    editor.enabled = False
    editor.draw(surface)
    assert all(not b.enabled for row in editor.rows if row.kind == "option" for b in row.buttons)


# --- sliders ----------------------------------------------------------------------------------
def test_clicking_the_track_jumps_there_on_the_step_grid():
    editor = _editor()
    a = editor.sliders()[0]
    editor.handle_event(_down(_at_share(a, 0.7349)))      # -10 + 0.7349 * 20 = 4.698
    assert a.value == 4.7 and editor.block.params["a"] == 4.7


def test_dragging_follows_the_mouse_clamped_to_the_range():
    editor = _editor()
    a = editor.sliders()[0]
    left, right, y = a.track()
    editor.handle_event(_down(_at_share(a, 0.5)))
    assert a.value == 0.0
    editor.handle_event(_move((right + 300, y + 80)))     # past the end, off the row: still dragging
    assert a.value == 10.0
    editor.handle_event(_move((left - 300, y)))
    assert a.value == -10.0
    editor.handle_event(_up((left - 300, y)))
    editor.handle_event(_move(_at_share(a, 0.5)))         # released: moving does nothing
    assert a.value == -10.0 and editor.block.params["a"] == -10.0


def test_a_drag_snaps_to_steps_of_its_own_param():
    editor = _editor(Block("pull"), ("m",))
    m = editor.sliders()[0]
    editor.handle_event(_down(_at_share(m, 0.5 + 0.03 / 10)))     # about 0.03: a 0.05 step
    steps = m.value / 0.05
    assert m.value in (0.0, 0.05) and abs(steps - round(steps)) < 1e-9


def test_arrow_keys_move_the_focused_slider_one_step():
    editor = _editor(Block("pull"), ("m", "k"))
    m, k = editor.sliders()
    editor.handle_event(_key(pygame.K_RIGHT))
    assert (m.value, k.value) == (0.0, 1.0)                      # nothing focused yet
    editor.handle_event(_down(_at_share(m, 0.5)))
    editor.handle_event(_up(_at_share(m, 0.5)))
    assert editor.focused is m
    editor.handle_event(_key(pygame.K_RIGHT))
    editor.handle_event(_key(pygame.K_RIGHT))
    assert m.value == 0.1
    editor.handle_event(_key(pygame.K_LEFT))
    assert m.value == 0.05 and editor.block.params["m"] == 0.05


def test_arrow_keys_stop_at_the_ends():
    editor = _editor(Block("pull", params={"k": 9.95}), ("k",))
    k = editor.sliders()[0]
    editor.handle_event(_down(_at_share(k, 1.0)))
    editor.handle_event(_up(_at_share(k, 1.0)))
    for _ in range(3):
        editor.handle_event(_key(pygame.K_RIGHT))
    assert k.value == 10.0
    for _ in range(300):
        editor.handle_event(_key(pygame.K_LEFT))
    assert k.value == 0.05


def test_clicking_elsewhere_drops_the_focus():
    editor = _editor()
    a = editor.sliders()[0]
    editor.handle_event(_down(_at_share(a, 0.5)))
    editor.handle_event(_up(_at_share(a, 0.5)))
    editor.handle_event(_down((5, 5)))
    assert editor.focused is None


# --- the function editor's layers -----------------------------------------------------------------
def test_at_the_depth_cap_a_link_says_it_cannot_go_deeper():
    from vector_drift.field_blocks import FunctionRef
    from vector_drift.scenes.block_editor import FunctionEditor

    entry = Block("push")
    for k in range(FunctionEditor.MAX_DEPTH):
        entry = FunctionRef(f"layer{k}", "2", "0", entries=(entry,))
    editor = FunctionEditor(entry, AREA)
    for _ in range(FunctionEditor.MAX_DEPTH - 1):
        assert editor.handle_event(_down(editor._links[0][1].center))
    assert len(editor.stack) == FunctionEditor.MAX_DEPTH
    assert editor.handle_event(_down(editor._links[0][1].center))
    assert len(editor.stack) == FunctionEditor.MAX_DEPTH       # nothing opened
    assert "maximum depth" in editor.title.lower()             # but it was said
    editor.handle_event(_down(editor._back.center))            # climbing out clears it
    assert "maximum depth" not in editor.title.lower()


# --- options and the Block ----------------------------------------------------------------------
def test_a_toggle_makes_a_new_block_with_that_option():
    changes = []
    editor = _editor(on_change=changes.append)
    before = editor.block
    (row,) = [r for r in editor.rows if r.kind == "option"]
    editor.handle_event(_down(row.buttons[1].rect.center))
    assert editor.block.options["direction"] == "cw"
    assert before.options["direction"] == "ccw"                   # frozen: a new Block
    assert changes == [editor.block]
    assert [b.style for b in row.buttons] == ["plain", "primary"]
    editor.handle_event(_down(row.buttons[1].rect.center))        # the same one again: no change
    assert len(changes) == 1


def test_every_change_reports_the_new_block_once():
    changes = []
    editor = _editor(on_change=changes.append)
    a = editor.sliders()[0]
    editor.handle_event(_down(_at_share(a, 0.75)))
    editor.handle_event(_move(_at_share(a, 0.75)))                # the same value: no report
    editor.handle_event(_move(_at_share(a, 0.8)))
    assert [b.params["a"] for b in changes] == [5.0, 6.0]
    assert all(isinstance(b, Block) for b in changes)


def test_the_rest_of_the_block_is_kept():
    block = Block("swirl", options={"direction": "cw"}, params={"a": -6, "b": 2, "sx": 2, "sy": 0.5})
    editor = _editor(block, ("sx",))
    sx = editor.sliders()[0]
    editor.handle_event(_down(_at_share(sx, 0.0)))
    assert editor.block == Block("swirl", options={"direction": "cw"},
                                 params={"a": -6, "b": 2, "sx": 0.05, "sy": 0.5})


def test_set_block_puts_every_row_back():
    editor = _editor()
    a = editor.sliders()[0]
    editor.handle_event(_down(_at_share(a, 1.0)))
    editor.set_block(Block("swirl", params={"a": -4}))
    assert a.value == -4.0 and editor.block.params["a"] == -4.0
    assert editor.focused is None


def test_a_locked_editor_ignores_everything():
    changes = []
    editor = _editor(on_change=changes.append)
    editor.enabled = False
    a = editor.sliders()[0]
    assert not editor.handle_event(_down(_at_share(a, 1.0)))
    (row,) = [r for r in editor.rows if r.kind == "option"]
    assert not editor.handle_event(_down(row.buttons[1].rect.center))
    assert changes == [] and editor.block == Block("swirl")


def test_events_outside_the_panel_are_not_taken():
    editor = _editor()
    assert not editor.handle_event(_down((5, 5)))
    assert not editor.handle_event(_key(pygame.K_SPACE))


def test_a_slider_on_its_own():
    slider = Slider(_spec("swirl", "b"), 0.0, pygame.Rect(0, 0, 300, 30))
    assert slider.set_value(3.333) and slider.value == 3.3
    assert not slider.set_value(3.31)                             # snaps to the same value
    assert slider.set_value(99) and slider.value == 10.0
    m = Slider(_spec("pull", "m"), 0.0, pygame.Rect(0, 0, 300, 30))
    assert m.set_value(0.03) and m.value == 0.05                  # pull m steps by 0.05


def test_the_panel_does_not_know_which_screen_it_is_on():
    """No scene imports: the Builder can use it as it is."""
    source = (config.__file__.replace("config.py", "scenes/block_editor.py"))
    text = open(source, encoding="utf-8").read()
    assert "from .lesson" not in text and "from .game" not in text and "tutorial" not in text


def test_the_module_imports_on_its_own():
    code = "import vector_drift.scenes.block_editor"
    subprocess.run([sys.executable, "-c", code], check=True)
