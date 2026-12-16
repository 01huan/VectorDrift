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
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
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
