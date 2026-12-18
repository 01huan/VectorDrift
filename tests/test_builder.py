"""The Builder's blocks list: add, remove, select, at most 4, the formulas, matching the editor."""

import subprocess
import sys

import pytest

from vector_drift.builder import DETACHED, EMPTY, SYNCED, TYPED, BlockList, sync_state
from vector_drift.field_blocks import MAX_BLOCKS, Block, compose

PUSH = Block("push", params={"fx": 5, "fy": 0})
SWIRL = Block("swirl", params={"a": -6})


def test_the_module_never_imports_pygame():
    code = ("import sys; import vector_drift.builder; "
            "sys.exit(1 if 'pygame' in sys.modules else 0)")
    # stdin is not inherited: under pytest capture its handle is invalid on Windows.
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr or "builder imported pygame"


def test_a_new_list_is_empty_and_writes_zero():
    blocks = BlockList()
    assert blocks.blocks == () and blocks.selected is None
    assert blocks.formulas() == ("0", "0")


def test_add_puts_a_default_block_last_and_selects_it():
    blocks = BlockList([PUSH])
    assert blocks.add("swirl")
    assert blocks.blocks == (PUSH, Block("swirl"))
    assert blocks.selected == 1
    assert blocks.selected_block == Block("swirl")


def test_at_most_four_blocks():
    blocks = BlockList()
    for _ in range(MAX_BLOCKS):
        assert blocks.can_add and blocks.add("push")
    assert MAX_BLOCKS == 4
    assert not blocks.can_add
    assert not blocks.add("pull")
    assert len(blocks.blocks) == 4 and blocks.selected == 3


def test_an_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        BlockList().add("spin")


def test_select_and_clear_the_selection():
    blocks = BlockList([PUSH, SWIRL])
    blocks.select(0)
    assert blocks.selected == 0 and blocks.selected_block == PUSH
    blocks.select(None)
    assert blocks.selected is None and blocks.selected_block is None
    with pytest.raises(IndexError):
        blocks.select(2)


@pytest.mark.parametrize("selected, removed, after", [
    (1, 1, None),           # the selected block goes: nothing is selected
    (1, 0, 0),              # one before it goes: the selection follows its block
    (0, 1, 0),              # one after it goes: unchanged
    (None, 0, None),
])
def test_remove_keeps_the_selection_on_its_block(selected, removed, after):
    blocks = BlockList([PUSH, SWIRL])
    blocks.select(selected)
    kept = blocks.blocks[selected] if selected is not None and selected != removed else None
    blocks.remove(removed)
    assert len(blocks.blocks) == 1
    assert blocks.selected == after
    assert blocks.selected_block == kept


def test_removing_the_last_block_writes_zero_again():
    blocks = BlockList([PUSH])
    blocks.remove(0)
    assert blocks.blocks == () and blocks.formulas() == ("0", "0")


def test_replace_changes_one_block():
    blocks = BlockList([PUSH, SWIRL])
    moved = Block("swirl", params={"a": 3})
    blocks.replace(1, moved)
    assert blocks.blocks == (PUSH, moved)


def test_the_formulas_are_compose():
    blocks = BlockList([PUSH, SWIRL])
    assert blocks.formulas() == compose([PUSH, SWIRL])


def test_load_replaces_everything_and_selects_nothing():
    blocks = BlockList([PUSH])
    blocks.select(0)
    blocks.load([SWIRL, PUSH])
    assert blocks.blocks == (SWIRL, PUSH) and blocks.selected is None
    with pytest.raises(ValueError):
        blocks.load([PUSH] * 5)


def test_saving_and_restoring_through_the_session():
    blocks = BlockList([PUSH, SWIRL])
    saved = blocks.to_dicts()
    assert saved == [PUSH.to_dict(), SWIRL.to_dict()]
    assert BlockList.from_dicts(saved).blocks == (PUSH, SWIRL)
    # A broken entry is dropped, never a crash; never more than four are taken.
    assert BlockList.from_dicts([{"kind": "spin"}, PUSH.to_dict()]).blocks == (PUSH,)
    assert len(BlockList.from_dicts([PUSH.to_dict()] * 6).blocks) == MAX_BLOCKS
    assert BlockList.from_dicts(None).blocks == ()


# --- saved Function Lab functions as entries ----------------------------------------

def _saved(name="vortex", fx="-y", fy="x", fid=""):
    from types import SimpleNamespace
    return SimpleNamespace(id=fid, name=name, fx=fx, fy=fy)


def test_a_saved_function_is_one_entry_and_joins_the_formulas():
    from vector_drift.field_blocks import FunctionRef, describe_entry

    blocks = BlockList()
    assert blocks.add_function(_saved())
    assert blocks.blocks == (FunctionRef("vortex", "-y", "x"),)
    assert blocks.selected == 0
    assert blocks.formulas() == ("-y", "x")
    assert "vortex" in describe_entry(blocks.blocks[0])


def test_a_function_entry_counts_toward_the_limit():
    blocks = BlockList()
    for k in range(MAX_BLOCKS):
        assert blocks.add_function(_saved(f"f{k}"))
    assert not blocks.can_add
    assert not blocks.add_function(_saved("one more"))


def test_refresh_follows_the_function_and_keeps_its_values():
    from vector_drift.field_blocks import FunctionRef

    blocks = BlockList()
    blocks.add_function(_saved("base", "a*x + b", "0", fid="f1"))
    blocks.replace(0, FunctionRef("base", "a*x + b", "0",
                                  params={"a": 2.5, "b": 1.0}, function_id="f1"))
    assert blocks.refresh([_saved("renamed", "a*x + b + c", "0", fid="f1")])
    entry = blocks.blocks[0]
    assert entry.name == "renamed" and entry.fx == "a*x + b + c"
    # The use keeps its own values; a new variable starts at 1.
    assert dict(entry.params) == {"a": 2.5, "b": 1.0, "c": 1.0}
    assert not blocks.refresh([_saved("renamed", "a*x + b + c", "0", fid="f1")])
    # A function gone from the library keeps what it had.
    assert not blocks.refresh([])
    assert blocks.blocks[0] == entry


def test_an_overlong_saved_formula_is_dropped_and_never_added():
    from types import SimpleNamespace

    from vector_drift.config import MAX_EXPR_TEXT_LEN
    from vector_drift.field_blocks import FunctionRef

    huge = SimpleNamespace(id="h1", name="huge", fx="a" * (MAX_EXPR_TEXT_LEN + 1), fy="0")
    saved = [{"function": {"name": "huge", "fx": huge.fx, "fy": "0"}}]
    assert BlockList.from_dicts(saved).blocks == ()
    blocks = BlockList()
    assert not blocks.add_function(huge)                    # before: compose took seconds
    entry = FunctionRef("ok", "x", "0", function_id="h1")
    blocks = BlockList([entry])
    assert not blocks.refresh([huge])
    assert blocks.blocks[0] == entry


@pytest.mark.parametrize("data", [True, False, 0, 1.5, object()])
def test_non_iterable_saved_blocks_read_as_no_blocks(data):
    assert BlockList.from_dicts(data).blocks == ()


def test_deeply_nested_function_entries_are_cut_at_the_depth_cap():
    from vector_drift.field_blocks import MAX_ENTRY_DEPTH

    data = {"function": {"name": "f", "fx": "x", "fy": "0"}}
    for _ in range(250):
        data = {"function": {"name": "f", "fx": "x", "fy": "0", "entries": [data]}}
    blocks = BlockList.from_dicts([data])           # before the cap: RecursionError
    assert len(blocks.blocks) == 1

    def depth(entry):
        return 0 if not entry.entries else 1 + max(depth(e) for e in entry.entries)

    assert depth(blocks.blocks[0]) <= MAX_ENTRY_DEPTH


def test_refresh_never_expands_a_function_into_itself():
    from vector_drift.field_blocks import FunctionRef
    from vector_drift.function_library import SavedFunction

    entry = FunctionRef("f", "x", "0", function_id="f1")
    blocks = BlockList([entry])
    function = SavedFunction(id="f1", name="f", fx="x", fy="0",
                             blocks=(entry.to_dict(),))
    sizes = []
    for _ in range(6):                     # every Load + Save cycle
        blocks.refresh([function])
        saved = blocks.to_dicts()
        sizes.append(len(repr(saved)))
        blocks = BlockList.from_dicts(saved)
        function = SavedFunction(id="f1", name="f", fx="x", fy="0",
                                 blocks=(blocks.blocks[0].to_dict(),))
    assert len(set(sizes)) == 1             # before: 152, 228, ... 562


def test_a_function_entry_round_trips_through_the_session():
    from vector_drift.field_blocks import FunctionRef

    blocks = BlockList([PUSH])
    blocks.add_function(_saved())
    saved = blocks.to_dicts()
    assert BlockList.from_dicts(saved).blocks == (PUSH, FunctionRef("vortex", "-y", "x"))
    # A broken function entry is dropped like a broken block.
    assert BlockList.from_dicts([{"function": {"name": "no formulas"}}]).blocks == ()
    assert BlockList.from_dicts([{"function": "junk"}]).blocks == ()


def test_a_block_or_a_slider_that_would_overflow_the_editor_is_refused():
    from types import SimpleNamespace

    blocks = BlockList()
    assert blocks.add_function(SimpleNamespace(name="long", fx="x" * 996, fy="0"))
    assert blocks.add("push", limit=1000)                 # "x"*996 + " + 3" is exactly 1000
    assert blocks.formulas()[0] == "x" * 996 + " + 3"
    # One more character would be cut by the editor: the block is refused.
    assert not blocks.add("push", limit=1000)
    assert len(blocks.blocks) == 2
    # A slider that would grow the formula past the cap changes nothing either.
    wider = Block("push", params={"fx": -10, "fy": 0})
    assert not blocks.replace(1, wider, limit=1000)
    assert blocks.blocks[1] == Block("push")
    assert blocks.replace(1, Block("push", params={"fx": 1, "fy": 0}), limit=1000)


def test_a_function_the_editor_cannot_hold_is_refused():
    from types import SimpleNamespace

    blocks = BlockList()
    assert blocks.add_function(SimpleNamespace(name="long", fx="x" * 600, fy="0"), limit=1000)
    # 600 + " + (" + 600 + ")" is over the limit: refused, nothing changed.
    assert not blocks.add_function(SimpleNamespace(name="long2", fx="y" * 600, fy="0"),
                                   limit=1000)
    assert len(blocks.blocks) == 1


def test_a_function_entry_gives_each_variable_a_slider_value():
    from vector_drift.field_blocks import FunctionRef

    ref = FunctionRef("f", "a*x + b", "0")
    assert dict(ref.params) == {"a": 1.0, "b": 1.0}
    tuned = FunctionRef("f", "a*x + b", "0", params={"a": 2.5, "zzz": 4})
    assert dict(tuned.params) == {"a": 2.5, "b": 1.0}        # unknown names are dropped
    assert compose([tuned]) == ("(2.5)*x + (1)", "0")        # the values are written in
    assert FunctionRef.from_dict(tuned.to_dict()) == tuned   # and round-trip
    assert hash(tuned) == hash(FunctionRef("f", "a*x + b", "0", params={"a": 2.5}))


def test_a_function_entry_carries_what_the_function_is_made_of():
    from vector_drift.field_blocks import FunctionRef, entry_from_dict

    push = Block("push", params={"fx": 2})
    ref = FunctionRef("f", "2", "0", entries=[push.to_dict()])
    assert ref.entries == (push,)
    assert FunctionRef.from_dict(ref.to_dict()) == ref
    assert entry_from_dict(ref.to_dict()) == ref
    assert entry_from_dict(push.to_dict()) == push
    # Broken entries are dropped, never a crash.
    assert FunctionRef("f", "x", "y", entries=["junk", {"kind": "nope"}]).entries == ()


def test_a_function_joins_a_blocks_formula_as_its_own_group():
    from vector_drift.field_blocks import FunctionRef

    ref = FunctionRef("f", "x - 2", "0")
    push = Block("push", params={"fx": 1, "fy": 0})
    assert compose([push, ref]) == ("1 + (x - 2)", "0")
    assert compose([ref, push]) == ("x - 2 + 1", "0")


# --- does the editor still say what the blocks say? -------------------------------------------

def test_synced_when_the_editor_holds_the_blocks_formulas():
    fx, fy = compose([PUSH])
    assert sync_state([PUSH], [fx, fy]) == SYNCED
    assert BlockList([PUSH]).state([fx, fy]) == SYNCED


def test_detached_when_the_text_differs_at_all():
    fx, fy = compose([PUSH])
    assert sync_state([PUSH], [fx + " ", fy]) == DETACHED      # literal comparison
    assert sync_state([PUSH], ["6", fy]) == DETACHED


@pytest.mark.parametrize("lines", [["0", "0"], ["", ""], ["  ", ""], ["", "0"]])
def test_no_blocks_and_nothing_typed_is_empty(lines):
    assert sync_state([], lines) == EMPTY


@pytest.mark.parametrize("lines", [["5", "0"], ["", "x"], ["0", "-y"]])
def test_no_blocks_and_a_typed_formula_is_typed(lines):
    assert sync_state([], lines) == TYPED
