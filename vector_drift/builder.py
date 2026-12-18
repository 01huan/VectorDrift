"""The Builder's blocks list: the logic behind the editor's Blocks tab.

The player builds a field from up to MAX_BLOCKS field blocks (or functions
saved in the Function Lab, each used as one entry); the Builder writes
compose(blocks) into the Fx / Fy editor. The formulas stay the only truth
(launch, preview, PROBLEMS, replays and records read the editor only), and
the sync goes one way, blocks to formulas: a formula edited by hand is never
parsed back into blocks. Whether the editor still says what the blocks say is
a plain comparison (sync_state), never a stored flag.

Pure Python: no pygame, so everything here is tested directly.
"""

from .field_blocks import MAX_BLOCKS, Block, BlockError, FunctionRef, compose, entry_from_dict

# What the editor holds next to the blocks (sync_state).
SYNCED = "synced"           # exactly compose(blocks)
EMPTY = "empty"             # no blocks, and no formula typed (blank lines or 0)
TYPED = "typed"             # no blocks, but a formula the player typed
DETACHED = "detached"       # blocks, but the formula was edited by hand

_NOTHING_TYPED = ("", "0")


def _saved_formula_fits(function):
    """Whether a saved function's text is short enough for the blocks model."""
    from .config import MAX_EXPR_TEXT_LEN

    return max(len(str(getattr(function, "fx", ""))),
               len(str(getattr(function, "fy", "")))) <= MAX_EXPR_TEXT_LEN


def _nested_function_ids(entries):
    """Every saved-function id nested in FunctionRef ``entries`` (the entry itself excluded)."""
    ids, stack = set(), list(entries or ())
    while stack:
        item = stack.pop()
        if isinstance(item, FunctionRef):
            if item.function_id:
                ids.add(item.function_id)
            stack.extend(item.entries)
    return ids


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
    def _fits(self, limit, entries):
        """Whether the formulas of ``entries`` stay within ``limit`` (with no limit: always).

        ``limit`` is the editor's line cap: a formula the editor would have to
        cut can never match the blocks again, so a change that would not fit
        is refused instead.
        """
        if limit is None:
            return True
        fx, fy = compose(entries)
        return max(len(fx), len(fy)) <= limit

    def add(self, kind, limit=None):
        """A ``kind`` block with its default values, last, and selected; False when
        full (or, with ``limit``, when the formulas would be longer than it)."""
        block = Block(kind)                 # an unknown kind raises BlockError (a ValueError)
        if not self.can_add or not self._fits(limit, self._blocks + [block]):
            return False
        self._blocks.append(block)
        self.selected = len(self._blocks) - 1
        return True

    def add_function(self, function, limit=None):
        """A saved Function Lab function (``name`` / ``fx`` / ``fy`` / ``id``) as one
        entry, last, and selected; False when full (or, with ``limit``, when
        the formulas would be longer than it)."""
        if not self.can_add or not _saved_formula_fits(function):
            return False
        entry = FunctionRef(str(function.name), str(function.fx), str(function.fy),
                            function_id=str(getattr(function, "id", "") or ""),
                            entries=getattr(function, "blocks", ()) or ())
        if not self._fits(limit, self._blocks + [entry]):
            return False
        self._blocks.append(entry)
        self.selected = len(self._blocks) - 1
        return True

    def refresh(self, functions):
        """Update the saved-function entries from ``functions`` (by id), in place.

        A function edited after it was used changes the blocks that use it:
        their name and formulas follow, and each use keeps its own parameter
        values (a variable that is gone is dropped, a new one starts at 1).
        A function that is no longer in the library keeps what it had, and a
        function that (directly or through another one) uses itself is never
        expanded into its own entry: that would grow the saved data every time.
        Returns True when an entry changed.
        """
        from .function_library import function_ids_in

        by_id = {getattr(f, "id", None): f for f in functions or ()}
        updated, changed = [], False
        for entry in self._blocks:
            fid = getattr(entry, "function_id", "")
            function = by_id.get(fid) if fid else None
            if function is not None and _saved_formula_fits(function) \
                    and fid not in _nested_function_ids(entry.entries) \
                    and fid not in function_ids_in(getattr(function, "blocks", ())):
                fresh = FunctionRef(str(function.name), str(function.fx),
                                    str(function.fy), params=dict(entry.params),
                                    function_id=fid,
                                    entries=getattr(function, "blocks", ()) or ())
                if fresh != entry:
                    changed, entry = True, fresh
            updated.append(entry)
        self._blocks = updated
        return changed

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

    def replace(self, index, block, limit=None):
        """Block ``index`` becomes ``block`` (its parameters or options changed).

        With ``limit``, nothing changes and False is returned when the
        formulas would be longer than it.
        """
        entries = self._blocks[:index] + [block] + self._blocks[index + 1:]
        if not self._fits(limit, entries):
            return False
        self._blocks[index] = block
        return True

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
        """The blocks Session.blocks holds; a broken entry is dropped, at most MAX_BLOCKS kept.

        An entry is a field block ({"kind": ...}) or a saved function
        ({"function": ...}). Data that is not iterable (None, a number, True)
        is read as no blocks, like an empty list.
        """
        try:
            entries = iter(data or ())
        except TypeError:
            entries = iter(())
        blocks = []
        for entry in entries:
            try:
                blocks.append(entry_from_dict(entry))
            except (BlockError, RecursionError, MemoryError):
                continue
        return cls(blocks)


__all__ = ["BlockList", "sync_state", "SYNCED", "EMPTY", "TYPED", "DETACHED", "MAX_BLOCKS"]
