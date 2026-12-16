"""The Builder's blocks list: the logic behind the editor's Blocks tab.

The player builds a field from up to MAX_BLOCKS field blocks; the Builder
writes compose(blocks) into the Fx / Fy editor. The formulas stay the only
truth (launch, preview, PROBLEMS, replays and records read the editor
only), and the sync goes one way, blocks to formulas: a formula edited by
hand is never parsed back into blocks. Whether the editor still says what
the blocks say is a plain comparison (sync_state), never a stored flag.

Pure Python: no pygame, so everything here is tested directly.
"""

from .field_blocks import MAX_BLOCKS, Block, BlockError, compose

# What the editor holds next to the blocks (sync_state).
SYNCED = "synced"           # exactly compose(blocks)
EMPTY = "empty"             # no blocks, and no formula typed (blank lines or 0)
TYPED = "typed"             # no blocks, but a formula the player typed
DETACHED = "detached"       # blocks, but the formula was edited by hand

_NOTHING_TYPED = ("", "0")


def sync_state(blocks, lines):
    """SYNCED, EMPTY, TYPED or DETACHED for ``blocks`` beside the editor's ``lines`` (Fx, Fy)."""
    lines = tuple(lines)
    if not blocks:
        if all(line.strip() in _NOTHING_TYPED for line in lines):
            return EMPTY
        return TYPED
    return SYNCED if lines == tuple(compose(blocks)) else DETACHED


class BlockList:
    """The player's blocks in order, at most MAX_BLOCKS, and the one selected (or none)."""

    def __init__(self, blocks=()):
        self._blocks = list(blocks)[:MAX_BLOCKS]
        self.selected = None

    # --- reading ---------------------------------------------------------------------------
    @property
    def blocks(self):
        return tuple(self._blocks)

    @property
    def selected_block(self):
        return None if self.selected is None else self._blocks[self.selected]

    @property
    def can_add(self):
        return len(self._blocks) < MAX_BLOCKS

    def formulas(self):
        """(Fx, Fy) the blocks write; "0" for a component no block touches (and both when empty)."""
        return compose(self._blocks)

    def state(self, lines):
        return sync_state(self._blocks, lines)

    # --- changing --------------------------------------------------------------------------
    def add(self, kind):
        """A ``kind`` block with its default values, last, and selected; False when full."""
        block = Block(kind)                 # an unknown kind raises BlockError (a ValueError)
        if not self.can_add:
            return False
        self._blocks.append(block)
        self.selected = len(self._blocks) - 1
        return True

    def remove(self, index):
        """Take block ``index`` away; the selection stays on its block (none if it was this one)."""
        del self._blocks[index]
        if self.selected == index:
            self.selected = None
        elif self.selected is not None and self.selected > index:
            self.selected -= 1

    def select(self, index):
        """Select block ``index``, or nothing with None."""
        if index is not None and not 0 <= index < len(self._blocks):
            raise IndexError(f"no block {index} (there are {len(self._blocks)})")
        self.selected = index

    def replace(self, index, block):
        """Block ``index`` becomes ``block`` (its parameters or options changed)."""
        self._blocks[index] = block

    def load(self, blocks):
        """Every block replaced by ``blocks`` (a Hint answer's), nothing selected."""
        blocks = list(blocks)
        if len(blocks) > MAX_BLOCKS:
            raise ValueError(f"at most {MAX_BLOCKS} blocks, not {len(blocks)}")
        self._blocks = blocks
        self.selected = None

    # --- the session keeps them as plain data (Session.blocks) ----------------------------
    def to_dicts(self):
        return [block.to_dict() for block in self._blocks]

    @classmethod
    def from_dicts(cls, data):
        """The blocks Session.blocks holds; a broken entry is dropped, at most MAX_BLOCKS kept."""
        blocks = []
        for entry in data or ():
            try:
                blocks.append(Block.from_dict(entry))
            except BlockError:
                continue
        return cls(blocks)


__all__ = ["BlockList", "sync_state", "SYNCED", "EMPTY", "TYPED", "DETACHED", "MAX_BLOCKS"]
