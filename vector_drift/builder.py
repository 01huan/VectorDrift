"""The Builder's blocks list: the logic behind the editor's Blocks tab.

The player builds a field from up to MAX_BLOCKS field blocks (or functions
saved in the Block Workshop, each used as one entry); the Builder writes
compose(blocks) into the Fx / Fy editor. The formulas stay the only truth
(launch, preview, PROBLEMS, replays and records read the editor only), and
the sync goes one way, blocks to formulas: a formula edited by hand is never
parsed back into blocks. Whether the editor still says what the blocks say is
a plain comparison (sync_state), never a stored flag.

Pure Python: no pygame, so everything here is tested directly.
"""

from dataclasses import replace as _replace

from .field_blocks import (MAX_BLOCKS, OPERATORS, Block, BlockError, FunctionRef, Group,
                           compose, entry_from_dict, with_operator)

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
        elif isinstance(item, Group):
            stack.extend(side for side in (item.left, item.right) if side is not None)
    return ids


def sync_state(blocks, lines):
    """SYNCED, EMPTY, TYPED or DETACHED for ``blocks`` beside the editor's ``lines`` (Fx, Fy)."""
    lines = tuple(lines)
    if not blocks:
        if all(line.strip() in _NOTHING_TYPED for line in lines):
            return EMPTY
        return TYPED
    return SYNCED if lines == tuple(compose(blocks)) else DETACHED


def _data_nodes(data):
    """How many entries saved entry data holds (groups and functions included).

    Walked with an explicit stack: a profile's data may be nested far deeper than
    Python's recursion limit. A value that is not a table counts as one piece:
    the reader drops it, and the counts must then differ.
    """
    count, stack = 0, [data]
    while stack:
        item = stack.pop()
        if item is None:
            continue
        if not isinstance(item, dict):
            count += 1
            continue
        group = item.get("group")
        if isinstance(group, dict):
            count += 1
            stack.extend((group.get("left"), group.get("right")))
            continue
        function = item.get("function")
        if isinstance(function, dict):
            count += 1
            entries = function.get("entries")
            if isinstance(entries, list):
                stack.extend(entries)
            continue
        count += 1
    return count


def _entry_nodes(entry):
    if entry is None:
        return 0
    if isinstance(entry, Group):
        return 1 + _entry_nodes(entry.left) + _entry_nodes(entry.right)
    if isinstance(entry, FunctionRef):
        return 1 + sum(_entry_nodes(e) for e in entry.entries)
    return 1


def same_entries(data, entries):
    """Whether saved entry data and what was read from it hold the same pieces.

    A value the reader normalises (a clamped number, a filled default) is the
    same piece; an entry or slot it dropped is not.
    """
    return (sum(_data_nodes(e) for e in data or ())
            == sum(_entry_nodes(e) for e in entries or ()))


class BlockList:
    """The player's blocks in order, at most MAX_BLOCKS, and the one selected (or none)."""

    def __init__(self, blocks=()):
        self._blocks = list(blocks)[:MAX_BLOCKS]
        self.selected = None
        self.selected_slot = ()      # steps into the selected entry (() is the entry itself)

    # --- reading ---------------------------------------------------------------------------
    @property
    def blocks(self):
        return tuple(self._blocks)

    @property
    def selected_path(self):
        """Where the selection is: (top-level index, then "left"/"right" steps), or None."""
        return None if self.selected is None else (self.selected, *self.selected_slot)

    @property
    def selected_block(self):
        """The selected entry (None: nothing selected, or an empty slot)."""
        return None if self.selected is None else self.at(self.selected_path)

    def at(self, path):
        """The entry at ``path``, or None when a slot on the way is empty.

        ``path`` is a top-level index, then a step per entry entered: an int
        for a saved function's entry, "left" or "right" for a group's slot.
        A path that names no such entry raises KeyError.
        """
        index, *steps = path
        try:
            entry = self._blocks[index]
        except IndexError:
            raise KeyError(f"no block {index}") from None
        for step in steps:
            if isinstance(step, int):
                if not isinstance(entry, FunctionRef) or step < 0:
                    raise KeyError(f"{step!r} is not an entry of {entry!r}")
                try:
                    entry = entry.entries[step]
                except IndexError:
                    raise KeyError(f"no entry {step}") from None
            elif step in ("left", "right") and isinstance(entry, Group):
                entry = getattr(entry, step)
            else:
                raise KeyError(f"{step!r} is not a slot of {entry!r}")
            if entry is None:
                return None
        return entry

    @property
    def can_add(self):
        return len(self._blocks) < MAX_BLOCKS

    def formulas(self):
        """(Fx, Fy) the blocks write; "0" for a component no block touches (and both when empty)."""
        return compose(self._blocks)

    def state(self, lines):
        return sync_state(self._blocks, lines)

    def operator(self, index):
        """How block ``index`` joins the one before it (the first block's is unused)."""
        return self._blocks[index].op

    # --- changing --------------------------------------------------------------------------
    def set_operator(self, index, op, limit=None):
        """Block ``index`` joins with ``op``; False for the first block or when it would
        not fit ``limit``."""
        if index == 0:
            return False        # nothing before it to combine with
        return self.replace(index, with_operator(self._blocks[index], op), limit=limit)

    def cycle_operator(self, index, limit=None):
        """Block ``index``'s operator one step on (+ -> - -> * -> / -> +); as set_operator."""
        if index == 0:
            return False
        op = self._blocks[index].op
        return self.set_operator(index, OPERATORS[(OPERATORS.index(op) + 1) % len(OPERATORS)],
                                 limit=limit)

    # --- operator groups: the brackets of a field -------------------------------------------
    def cycle_combine(self, index, limit=None):
        """Group ``index``'s inner operator one step on (+ -> - -> * -> / -> +)."""
        entry = self._blocks[index]
        if not isinstance(entry, Group):
            return False
        combine = OPERATORS[(OPERATORS.index(entry.combine) + 1) % len(OPERATORS)]
        return self.replace(index, _replace(entry, combine=combine), limit=limit)

    def combine_into(self, source, index, combine="+", limit=None):
        """Make top-level ``index`` a Group of itself (left) and the entry at
        ``source`` (right); False when that would not fit."""
        entry = self.at(source)
        if entry is None or source[0] == index or not 0 <= index < len(self._blocks):
            return False
        backup, selected = list(self._blocks), (self.selected, self.selected_slot)
        target = self._blocks[index]        # keeps how it joined the row before it
        self.take(source)
        if len(source) == 1 and source[0] < index:
            index -= 1
        try:
            group = Group(combine=combine, left=target, right=entry, op=target.op)
        except BlockError:
            self._blocks = backup
            self.selected, self.selected_slot = selected
            return False
        self._blocks[index] = group
        if not self._fits(limit, self._blocks):
            self._blocks = backup
            self.selected, self.selected_slot = selected
            return False
        self.selected, self.selected_slot = index, ()
        return True

    def add_group(self, combine="+", limit=None):
        """An empty operator group (two slots), last, and selected; False when full or
        when the formulas would be longer than ``limit``."""
        return self.append(Group(combine=combine), limit=limit)

    def set_at(self, path, entry, limit=None):
        """Put ``entry`` at ``path`` (a slot must already exist); False when too long."""
        if len(path) == 1:
            entries = list(self._blocks)
            entries[path[0]] = entry
        else:
            parent, step = self.at(path[:-1]), path[-1]
            if isinstance(parent, Group) and step in ("left", "right"):
                try:
                    updated = _replace(parent, **{step: entry})
                except BlockError:
                    return False        # nested too deep
            elif isinstance(parent, FunctionRef) and isinstance(step, int):
                entries = list(parent.entries)
                if not 0 <= step < len(entries) or entry is None:
                    raise KeyError(f"no entry {step} to replace")
                entries[step] = entry
                fx, fy = compose(entries)
                updated = _replace(parent, entries=entries, fx=fx, fy=fy, function_id="")
            else:
                raise KeyError(f"{step!r} is not a slot of {parent!r}")
            return self.set_at(path[:-1], updated, limit=limit)
        if not self._fits(limit, entries):
            return False
        self._blocks = entries
        self._reconcile_selection()
        return True

    def take(self, path):
        """Remove and return the entry at ``path`` (a slot becomes empty)."""
        path = tuple(path)
        selected = self.selected_path
        entry = self.at(path)
        if entry is None:
            raise KeyError(f"nothing at {path}")
        if len(path) == 1:
            self.remove(path[0])
        else:
            parent, step = self.at(path[:-1]), path[-1]
            if isinstance(parent, Group) and step in ("left", "right"):
                self.set_at(path[:-1], _replace(parent, **{step: None}))
            elif isinstance(parent, FunctionRef) and isinstance(step, int):
                entries = list(parent.entries)
                del entries[step]
                fx, fy = compose(entries)
                self.set_at(path[:-1], _replace(parent, entries=entries, fx=fx, fy=fy,
                                                function_id=""))
            else:
                raise KeyError(f"{step!r} is not a slot of {parent!r}")
        self._follow_take(selected, path)
        return entry

    def _follow_take(self, selected, path):
        """Keep the selection on its entry after ``path`` was taken."""
        if selected is None:
            return
        if selected[:len(path)] == path:
            self.selected, self.selected_slot = None, ()
        elif (len(path) > 1 and len(selected) >= len(path)
              and selected[:len(path) - 1] == path[:-1]
              and isinstance(path[-1], int) and isinstance(selected[len(path) - 1], int)
              and selected[len(path) - 1] > path[-1]):
            # An earlier sibling of the selected entry went: its index moves down.
            slot = list(selected[1:])
            slot[len(path) - 2] -= 1
            self.selected, self.selected_slot = selected[0], tuple(slot)

    def move_to_index(self, source, index, limit=None):
        """Move the entry at ``source`` to list position ``index``; False (nothing changed)
        when the formulas would not fit or the list would grow past MAX_BLOCKS."""
        entry = self.at(source)
        if entry is None or (len(source) > 1 and len(self._blocks) >= MAX_BLOCKS):
            return False
        backup, selected = list(self._blocks), (self.selected, self.selected_slot)
        if len(source) == 1 and source[0] < index:
            index -= 1                  # the entry leaves before the gap
        self.take(source)
        index = max(0, min(index, len(self._blocks)))
        self._blocks.insert(index, entry)
        if not self._fits(limit, self._blocks):
            self._blocks = backup
            self.selected, self.selected_slot = selected
            return False
        self.selected, self.selected_slot = index, ()
        return True

    def move_to_slot(self, source, target, limit=None):
        """Move the entry at ``source`` into the slot at ``target``.

        What the slot held goes to the end of the list (when there is room).
        False (nothing changed) for a group dropped into itself, a full list
        or formulas that would not fit.
        """
        source, target = tuple(source), tuple(target)
        if len(target) < 2:
            raise ValueError("the target must be a slot path")
        if source == target:
            return False                # nothing to move
        if target[:len(source)] == source and len(target) > len(source):
            return False                # a group cannot hold itself
        if source[:len(target)] == target and len(source) > len(target):
            return False                # the slot is inside the entry: what it held would be stale
        entry, held = self.at(source), self.at(target)
        if entry is None or (held is not None and len(source) > 1
                             and len(self._blocks) >= MAX_BLOCKS):
            return False
        backup, selected = list(self._blocks), (self.selected, self.selected_slot)
        adjusted = list(target)
        if len(source) == 1:
            if source[0] < adjusted[0]:
                adjusted[0] -= 1                    # the entry left before the target
        else:
            # A saved function's entry before the target's step shifts it down too.
            step = len(source) - 1
            if (len(adjusted) > step and adjusted[:step] == list(source[:step])
                    and isinstance(source[step], int) and isinstance(adjusted[step], int)
                    and adjusted[step] > source[step]):
                adjusted[step] -= 1
        adjusted = tuple(adjusted)
        self.take(source)
        if held is not None:
            self._blocks.append(held)
        try:
            ok = self.set_at(adjusted, entry, limit=limit)
        except (BlockError, KeyError, IndexError):
            ok = False
        if not ok:
            self._blocks = backup
            self.selected, self.selected_slot = selected
            return False
        self.selected, self.selected_slot = adjusted[0], adjusted[1:]
        return True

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

    def _reconcile_selection(self):
        """Drop the selection when what it named is gone (a replaced or refreshed ancestor)."""
        if self.selected_path is None:
            return
        try:
            still_there = self.at(self.selected_path) is not None
        except KeyError:
            still_there = False
        if not still_there:
            self.selected, self.selected_slot = None, ()

    def append(self, entry, limit=None):
        """``entry`` last and selected; False when full (or, with ``limit``, when
        the formulas would be longer than it)."""
        if not self.can_add or not self._fits(limit, self._blocks + [entry]):
            return False
        self._blocks.append(entry)
        self.selected, self.selected_slot = len(self._blocks) - 1, ()
        return True

    def add(self, kind, limit=None):
        """A ``kind`` block with its default values, last, and selected; False when
        full (or, with ``limit``, when the formulas would be longer than it)."""
        return self.append(Block(kind), limit=limit)     # an unknown kind raises BlockError

    @staticmethod
    def function_entry(function):
        """The FunctionRef of a saved function, or None when its formulas are too long."""
        if not _saved_formula_fits(function):
            return None
        return FunctionRef(str(function.name), str(function.fx), str(function.fy),
                           function_id=str(getattr(function, "id", "") or ""),
                           entries=getattr(function, "blocks", ()) or ())

    def add_function(self, function, limit=None):
        """A saved Block Workshop function (``name`` / ``fx`` / ``fy`` / ``id``) as one
        entry, last, and selected; False when full (or, with ``limit``, when
        the formulas would be longer than it)."""
        entry = self.function_entry(function)
        return False if entry is None else self.append(entry, limit=limit)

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

        def refresh_one(entry):
            """(entry, changed): a saved function follows the library, groups recurse."""
            fid = getattr(entry, "function_id", "")
            function = by_id.get(fid) if fid else None
            if function is not None and _saved_formula_fits(function) \
                    and fid not in _nested_function_ids(
                        entry.entries if isinstance(entry, FunctionRef) else (entry,)) \
                    and fid not in function_ids_in(getattr(function, "blocks", ())):
                fresh = FunctionRef(str(function.name), str(function.fx),
                                    str(function.fy), params=dict(entry.params),
                                    function_id=fid,
                                    entries=getattr(function, "blocks", ()) or (),
                                    op=entry.op)
                if fresh != entry:
                    return fresh, True
                return entry, False
            if isinstance(entry, Group):
                left, a = refresh_one(entry.left) if entry.left is not None else (None, False)
                right, b = refresh_one(entry.right) if entry.right is not None else (None, False)
                if a or b:
                    return _replace(entry, left=left, right=right), True
            return entry, False

        updated, changed = [], False
        for entry in self._blocks:
            fresh, one = refresh_one(entry)
            updated.append(fresh)
            changed = changed or one
        self._blocks = updated
        self._reconcile_selection()
        return changed

    def remove(self, index):
        """Take block ``index`` away; the selection stays on its block (none if it was this one)."""
        del self._blocks[index]
        if self.selected == index:
            self.selected, self.selected_slot = None, ()
        elif self.selected is not None and self.selected > index:
            self.selected -= 1

    def select(self, index, slot=()):
        """Select block ``index``, a slot inside it, or nothing with None."""
        if index is None:
            self.selected, self.selected_slot = None, ()
            return
        if not 0 <= index < len(self._blocks):
            raise IndexError(f"no block {index} (there are {len(self._blocks)})")
        if slot and self.at((index, *slot)) is None:
            raise KeyError(f"no entry at {(index, *slot)}")
        self.selected, self.selected_slot = index, tuple(slot)

    def replace(self, index, block, limit=None):
        """Block ``index`` becomes ``block`` (its parameters or options changed).

        With ``limit``, nothing changes and False is returned when the
        formulas would be longer than it.
        """
        entries = self._blocks[:index] + [block] + self._blocks[index + 1:]
        if not self._fits(limit, entries):
            return False
        self._blocks[index] = block
        self._reconcile_selection()
        return True

    def load(self, blocks):
        """Every block replaced by ``blocks`` (a Hint answer's), nothing selected."""
        blocks = list(blocks)
        if len(blocks) > MAX_BLOCKS:
            raise ValueError(f"at most {MAX_BLOCKS} blocks, not {len(blocks)}")
        self._blocks = blocks
        self.selected, self.selected_slot = None, ()

    # --- the session keeps them as plain data (Session.blocks) ----------------------------
    def to_dicts(self):
        return [block.to_dict() for block in self._blocks]

    @classmethod
    def from_dicts(cls, data):
        """The blocks Session.blocks holds; a broken entry is dropped, at most MAX_BLOCKS kept.

        An entry is a field block ({"kind": ...}), a saved function
        ({"function": ...}) or an operator group ({"group": ...}). Data that
        is not iterable (None, a number, True) is read as no blocks, like an
        empty list.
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


__all__ = ["BlockList", "sync_state", "same_entries", "SYNCED", "EMPTY", "TYPED", "DETACHED",
           "MAX_BLOCKS"]
