"""The Builder's blocks list: add, remove, select, at most 4, the formulas, matching the editor."""

import subprocess
import sys

import pytest

from vector_drift.builder import DETACHED, EMPTY, SYNCED, TYPED, BlockList, sync_state
from vector_drift.field_blocks import (MAX_BLOCKS, Block, BlockError, Group, compose,
                                       with_operator)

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


def test_each_block_after_the_first_has_an_operator():
    blocks = BlockList([PUSH, SWIRL])
    assert blocks.operator(0) == "+" and blocks.operator(1) == "+"
    assert [blocks.cycle_operator(1) for _ in range(4)]
    assert blocks.operator(1) == "+"          # + -> - -> * -> / -> +
    assert not blocks.cycle_operator(0)       # nothing before the first
    assert blocks.blocks[0] == PUSH


def test_an_operator_changes_the_formulas_and_is_saved():
    blocks = BlockList([PUSH, SWIRL])
    assert blocks.set_operator(1, "*")
    assert blocks.formulas() == compose([PUSH, with_operator(SWIRL, "*")])
    saved = blocks.to_dicts()
    assert saved[1]["op"] == "*"
    assert BlockList.from_dicts(saved).blocks == (PUSH, with_operator(SWIRL, "*"))
    with pytest.raises(BlockError, match="unknown operator"):
        blocks.set_operator(1, "^")
    assert blocks.blocks[1] == with_operator(SWIRL, "*")     # nothing changed


def test_a_group_is_one_entry_with_two_slots():
    blocks = BlockList([PUSH])
    assert blocks.add_group("*")
    group = blocks.blocks[1]
    assert isinstance(group, Group) and group.combine == "*"
    assert blocks.selected_path == (1,)
    assert blocks.at((1, "left")) is None
    assert blocks.set_at((1, "left"), SWIRL)
    assert blocks.at((1, "left")) == SWIRL
    assert blocks.formulas() == compose([PUSH, Group(combine="*", left=SWIRL)])


def test_a_slot_can_be_selected_and_replaced():
    blocks = BlockList([Group(combine="*", left=PUSH, right=SWIRL)])
    blocks.select(0, ("right",))
    assert blocks.selected_path == (0, "right") and blocks.selected_block == SWIRL
    assert blocks.set_at(blocks.selected_path, PUSH)
    assert blocks.at((0, "right")) == PUSH
    with pytest.raises(IndexError):
        blocks.select(1)
    with pytest.raises(KeyError):
        blocks.select(0, ("left", "left"))


def test_moving_entries_into_slots_and_back():
    blocks = BlockList([PUSH, SWIRL])
    assert blocks.add_group("*")
    assert blocks.move_to_slot((1,), (2, "left"))
    assert blocks.blocks == (PUSH, Group(combine="*", left=SWIRL))
    assert blocks.selected_path == (1, "left")
    assert blocks.move_to_index((1, "left"), 0)
    assert blocks.blocks == (SWIRL, PUSH, Group(combine="*"))
    assert blocks.selected_path == (0,)


def test_a_path_goes_through_a_functions_entries():
    from vector_drift.field_blocks import FunctionRef

    ref = FunctionRef("f", "2", "0", entries=(Block("push"), Group(left=Block("swirl"))))
    blocks = BlockList([ref])
    assert blocks.at((0, 1, "left")) == Block("swirl")
    assert blocks.set_at((0, 0), Block("ramp", params={"k": 2}))
    assert blocks.blocks[0].entries[0] == Block("ramp", params={"k": 2})
    assert blocks.blocks[0].fx == compose(blocks.blocks[0].entries)[0]
    taken = blocks.take((0, 1))
    assert isinstance(taken, Group)
    assert blocks.blocks[0].entries == (Block("ramp", params={"k": 2}),)


def test_moving_into_a_later_function_entry_swaps_correctly():
    from vector_drift.field_blocks import FunctionRef

    a, b, c = (Block("push", params={"fx": n}) for n in (1, 2, 3))
    blocks = BlockList([FunctionRef("f", "6", "0", entries=(a, b, c))])
    assert blocks.move_to_slot((0, 1), (0, 2))
    ref, out = blocks.blocks
    assert ref.entries == (a, b) and out == c

    group = Group(left=Block("swirl"))
    blocks = BlockList([FunctionRef("f", "0", "0", entries=(a, group))])
    assert blocks.move_to_slot((0, 0), (0, 1, "left"))
    ref, out = blocks.blocks
    assert ref.entries[0].left == a and out == Block("swirl")


def test_same_entries_handles_very_deep_data():
    from vector_drift.builder import same_entries

    data = {"kind": "push"}
    for _ in range(2000):
        data = {"group": {"left": data}}
    restored = BlockList.from_dicts([data]).blocks
    assert same_entries([data], restored) is False      # truncated at the depth cap


def test_taking_a_row_keeps_the_selection_on_its_block():
    blocks = BlockList([Block("push"), Block("pull")])
    blocks.select(1)
    blocks.take((0,))
    assert blocks.selected_path == (0,)
    assert blocks.selected_block == Block("pull")


def test_taking_an_earlier_sibling_moves_the_selected_entry_down():
    from vector_drift.field_blocks import FunctionRef

    ref = FunctionRef("f", "x", "0",
                      entries=(Block("push"), Block("pull"), Block("swirl")))
    blocks = BlockList([ref])
    blocks.select(0, (2,))
    blocks.take((0, 1))
    assert blocks.selected_path == (0, 1)
    assert blocks.selected_block == Block("swirl")


def test_replace_drops_a_selection_it_replaced():
    blocks = BlockList([Group(left=Block("push"))])
    blocks.select(0, ("left",))
    assert blocks.replace(0, Block("swirl"))
    assert blocks.selected_path is None


def test_refresh_drops_a_selection_it_removed():
    from types import SimpleNamespace

    from vector_drift.field_blocks import FunctionRef

    blocks = BlockList([FunctionRef("f", "x", "0", function_id="f1",
                                    entries=(Block("push"), Block("pull")))])
    blocks.select(0, (1,))
    function = SimpleNamespace(id="f1", name="f", fx="x", fy="0", blocks=())
    assert blocks.refresh([function])
    assert blocks.selected_path is None


def test_replacing_one_slot_keeps_a_selection_in_the_other():
    blocks = BlockList([Group(left=Block("push"), right=Block("swirl"))])
    blocks.select(0, ("right",))
    assert blocks.set_at((0, "left"), Block("pull"))
    assert blocks.selected_path == (0, "right")


def test_replacing_an_ancestor_slot_drops_a_selection_inside_it():
    blocks = BlockList([Group(left=Group(left=Block("push")))])
    blocks.select(0, ("left", "left"))
    assert blocks.set_at((0, "left"), Block("push"))
    assert blocks.selected_path is None


def test_an_out_of_range_index_is_a_key_error():
    blocks = BlockList([Block("push")])
    with pytest.raises(KeyError):
        blocks.at((5,))


def test_a_negative_step_is_not_a_path():
    from vector_drift.field_blocks import FunctionRef

    blocks = BlockList([FunctionRef("f", "x", "0", entries=(Block("push"),))])
    with pytest.raises(KeyError):
        blocks.at((0, -1))


def test_combining_two_rows_makes_one_group_and_cycles_its_operator():
    blocks = BlockList([PUSH, SWIRL])
    assert blocks.combine_into((1,), 0, combine="*")
    assert blocks.blocks == (Group(combine="*", left=PUSH, right=SWIRL),)
    for op in ("/", "+", "-", "*"):
        assert blocks.cycle_combine(0)
        assert blocks.blocks[0].combine == op
    assert not BlockList([PUSH]).cycle_combine(0)


def test_a_group_too_deep_is_refused_and_nothing_changes():
    from vector_drift.field_blocks import MAX_GROUP_DEPTH

    entry = Block("push")
    for _ in range(MAX_GROUP_DEPTH):
        entry = Group(left=entry)
    blocks = BlockList([entry, Block("ramp")])
    before = blocks.blocks
    assert not blocks.combine_into((1,), 0)
    assert blocks.blocks == before


def test_combining_keeps_the_target_rows_operator():
    a, b, c = (Block("push", params={"fx": n}) for n in (1, 2, 3))
    blocks = BlockList([a, with_operator(b, "*"), c])
    assert blocks.combine_into((2,), 1)
    assert blocks.blocks[1].op == "*"
    assert blocks.formulas() == compose([a, Group(combine="+", left=with_operator(b, "*"),
                                                  right=c, op="*")])


def test_a_slot_refuses_a_group_too_deep():
    from vector_drift.field_blocks import MAX_GROUP_DEPTH

    entry = Block("push")
    for _ in range(MAX_GROUP_DEPTH - 1):
        entry = Group(left=entry)
    blocks = BlockList([Group(left=entry)])
    deep_slot = (0, *("left",) * MAX_GROUP_DEPTH)
    assert not blocks.set_at(deep_slot, Group(left=Block("push")))
    assert blocks.blocks == (Group(left=entry),)


def test_combining_an_invalid_target_changes_nothing():
    blocks = BlockList([PUSH, SWIRL])
    assert not blocks.combine_into((0,), 99)
    assert blocks.blocks == (PUSH, SWIRL)


def test_a_slot_inside_the_entry_is_refused():
    inner = Group(left=Block("push", params={"fx": 0}),
                  right=Block("push", params={"fx": 1}))
    outer = Group(left=inner, right=Block("push", params={"fx": 2}))
    blocks = BlockList([outer])
    assert not blocks.move_to_slot((0, "left", "left"), (0, "left"))
    assert blocks.blocks == (outer,)


def test_a_full_list_still_takes_a_row_into_an_occupied_slot():
    a, b, c, d = (Block("push", params={"fx": n}) for n in range(4))
    blocks = BlockList([a, b, c, Group(left=d)])
    assert blocks.move_to_slot((0,), (3, "left"))
    assert blocks.at((2, "left")) == a
    assert blocks.blocks[-1] == d


def test_dropping_into_a_full_slot_pushes_what_was_there_out():
    ramp = Block("ramp")
    blocks = BlockList([PUSH, SWIRL, Group(combine="*", left=ramp)])
    assert blocks.move_to_slot((1,), (2, "left"))
    assert blocks.at((1, "left")) == SWIRL
    assert blocks.blocks[-1] == ramp


def test_a_group_cannot_be_dropped_into_itself():
    outer = Group(combine="*", left=Group(combine="+", left=PUSH))
    blocks = BlockList([outer])
    assert not blocks.move_to_slot((0,), (0, "left", "left"))
    assert blocks.blocks == (outer,)


def test_groups_round_trip_through_the_session():
    group = Group(combine="/", left=PUSH, right=Group(combine="*", left=SWIRL))
    blocks = BlockList([group, Block("ramp")])
    assert BlockList.from_dicts(blocks.to_dicts()).blocks == blocks.blocks


def test_an_operator_that_would_not_fit_the_editor_is_refused():
    blocks = BlockList([PUSH, SWIRL])
    before = blocks.blocks
    assert not blocks.set_operator(1, "*", limit=1)
    assert blocks.blocks == before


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


# --- saved Block Workshop functions as entries ----------------------------------------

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


def test_refresh_keeps_the_operator():
    from vector_drift.field_blocks import FunctionRef

    blocks = BlockList([FunctionRef("base", "2", "0", function_id="f1", op="*")])
    assert blocks.refresh([_saved("base", "3", "0", fid="f1")])
    assert blocks.blocks[0].fx == "3" and blocks.blocks[0].op == "*"


def test_refresh_reaches_functions_inside_a_group():
    from vector_drift.field_blocks import FunctionRef

    blocks = BlockList([Group(combine="*", left=FunctionRef("base", "2", "0",
                                                           function_id="f1"))])
    assert blocks.refresh([_saved("base", "3", "0", fid="f1")])
    assert blocks.at((0, "left")).fx == "3"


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
