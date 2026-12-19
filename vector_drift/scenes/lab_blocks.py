"""The Block Workshop's Text / Blocks tabs: the block Builder in the lab.

The lab's editor header holds two tabs, as the game editor's does: Text,
the Fx / Fy editor as always, and Blocks, a list of field blocks.  The
formulas in the editor stay the only truth: the blocks write
compose(blocks) into it, and everything else in the lab (the preview,
PROBLEMS, saving, importing, the community) never knows they exist.

The Blocks tab, in the editor's body:

  blocks list   one row per entry (a block, a saved function or an operator
                group), its describe_entry() line (a group shows its two
                slots), a remove cross, and from the second row a combine
                operator chip (a click cycles + - * /: how the entry joins the
                one before it); a click selects the row (lit), a click on the
                lit row unselects it. A row dragged up or down reorders it,
                dropped on another row combines the two into a group, and
                dropped on a slot nests it there; a slot's entry drags back
                out, and an empty slot opens the add menu.
  + Add block   opens the menu shared with the game (block_menu): the operator
                group, the five blocks (name and summary from
                field_blocks.toml), then the functions saved here - the lab is
                where a function becomes a block.  The one picked is added last
                and selected.  Dim at MAX_BLOCKS.
  formulas      Fx = ..., Fy = ..., read only, where the hint sits: what the
                editor holds at every change

The selected block's editor (block_editor.BlockEditor: every parameter and
option) floats on the preview, as does the add menu.

The blocks and the formulas are compared at every frame
(builder.sync_state), never flagged:

  edited by hand    the editor no longer holds compose(blocks): the list is
                    dim and locked, a line says so, and "Use blocks again"
                    writes the blocks' formulas over the editor (one undo
                    step)
  typed, no blocks  a line warns that adding a block replaces the typed
                    formula

The blocks live in the scene: leaving the lab forgets them (the formulas
are what is saved).  The Community detour hands them back through the
constructor, so a round trip keeps them.
"""

import pygame

from .. import config
from ..box_place import place_box
from ..builder import DETACHED, TYPED, BlockList, same_entries
from ..config import px
from ..field_blocks import (
    BLOCK_OPTIONS,
    BLOCK_PARAMS,
    Block,
    FunctionRef,
    Group,
    describe_entry,
)
from ..i18n import t, verbatim
from ..preferences import EDITOR_MODES
from ..ui import Button, draw_text, fit_text, get_font
from . import block_menu
from .block_editor import BlockEditor, FunctionEditor
from .block_menu import DETACHED_TEXT, REUSE_LABEL, TYPED_TEXT, BlockMenu

# The Text / Blocks tabs on the editor's header (logical px)
TAB_W = (56, 64)
TAB_H = 22
TAB_GAP = 4
TAB_SIZE = 13
TAB_MARGIN = 6
TAB_LABELS = ("Text", "Blocks")

# The Blocks tab in the editor's body
INSET = 4
ROW_H = 22
ROW_SIZE = 13
REMOVE_W = 22
OP_W, OP_H = 18, 16                  # the combine operator chip (from the second row)
OP_SIZE = 12
SLOT_SIZE = 11                      # a group's slot text
SLOT_REMOVE_W = 14                  # the remove cross at a filled slot's right end
GROUP_OP_W = 20                     # the operator between a group's two slots
HANDLE_W = 11                       # a group's drag grip, before its operator chip
DRAG_START = 4                      # logical px before a press becomes a drag
ADD_H = 24
ADD_SIZE = 13

# Floating on the preview: the selected block's editor and the add menu
FLOAT_W = 360
FLOAT_PAD = 12
FLOAT_TITLE_H = 30
FLOAT_TITLE_SIZE = 14
CLOSE_W = 22
BACK_W = 58                         # the Back button in a nested editor's title bar
EDGE = 8                            # a floating box keeps this far from the preview's edges
START_AVOID_PX = 12                 # ... and clear of the probe's start marker ...
PROBE_SAMPLE = 8                   # ... and of every 8th point of its path

# The formulas box (read only): what the editor holds
FORMULA_SIZE = 13
FORMULA_LABEL_SIZE = 11
FORMULA_H = 18
FORMULA_PAD = 6

TOO_LONG_TEXT = "The formulas would be too long for the editor."
REFUSED_TEXT = "That block does not fit there."

def _draw_cross(surface, center, color, half=4):
    """An x drawn with two lines (the ✕ glyph is missing from the bundled fonts)."""
    x, y = center
    width = max(1, px(2))
    h = px(half)
    pygame.draw.line(surface, color, (x - h, y - h), (x + h, y + h), width)
    pygame.draw.line(surface, color, (x - h, y + h), (x + h, y - h), width)


class LabBlocksMixin:
    """The Block Workshop's Text / Blocks tabs and its blocks panel."""

    # --- setting up -------------------------------------------------------------------------
    def _init_blocks(self, blocks=None):
        self.blocks_tabs_shown = bool(config.BUILDER_TAB)
        self.editor_mode = "text"
        # Kept as they were handed over: the Community round trip must not
        # undo an adjustment (restore_blocks refreshes when one is loaded).
        self.block_list = BlockList.from_dicts(blocks)
        header = self.editor.header_rect
        x = (header.right - px(TAB_MARGIN) - sum(px(w) for w in TAB_W)
             - px(TAB_GAP) * (len(TAB_W) - 1))
        top = header.centery - px(TAB_H) // 2
        self.editor_tabs = []
        for label, width in zip(TAB_LABELS, TAB_W):
            self.editor_tabs.append(Button((x, top, px(width), px(TAB_H)), label,
                                           style="plain", font_size=TAB_SIZE))
            x += px(width + TAB_GAP)
        self._light_editor_tabs()
        self.add_button = Button((0, 0, 0, px(ADD_H)), "+ Add block", style="plain",
                                 font_size=ADD_SIZE)
        self.reuse_button = Button((0, 0, 0, px(ADD_H)), REUSE_LABEL, style="primary",
                                   font_size=ADD_SIZE)
        self.block_menu = BlockMenu()   # the add menu's rows (blocks and saved functions)
        self.add_menu_open = False
        self.add_target = None          # the slot the add menu fills, or None for the list's end
        self.block_drag = None          # the entry being dragged (a dict), or None
        self.block_drop = None          # where it would go: ("slot"/"onto"/"index", ...)
        self.block_editor = None        # the selected entry's editor (BlockEditor / FunctionEditor)
        self._block_editor_key = None   # (selected path, entry, box) of that editor
        self._drag_before = None        # the editor's lines when a slider drag began
        self._float_topleft = None      # where the open box went when it opened
        self._dragged_topleft = None    # where a box was last dragged to
        self._box_drag = None           # the grab offset while a title bar is dragged

    @property
    def on_blocks_tab(self):
        return self.blocks_tabs_shown and self.editor_mode == "blocks"

    @property
    def blocks_state(self):
        """builder.SYNCED, EMPTY, TYPED or DETACHED: the blocks beside the editor's formulas."""
        return self.block_list.state(self.editor.lines)

    @property
    def blocks_editable(self):
        """The list and the block editor take changes: Blocks tab, not edited by hand."""
        return self.on_blocks_tab and self.blocks_state != DETACHED

    def blocks_notice(self):
        """The line under the lab when the blocks and the formulas disagree, or None."""
        if not self.on_blocks_tab:
            return None
        return {DETACHED: DETACHED_TEXT, TYPED: TYPED_TEXT}.get(self.blocks_state)

    def set_editor_mode(self, mode):
        """Show the Text or the Blocks tab."""
        if mode not in EDITOR_MODES or not self.blocks_tabs_shown:
            return
        if mode == self.editor_mode:
            return
        self.editor_mode = mode
        self.block_drag = self.block_drop = None     # a drag does not survive the tab
        self._light_editor_tabs()
        self.editor.close_completions()
        self.editor.focused = mode == "text"

    def _light_editor_tabs(self):
        for mode, tab in zip(EDITOR_MODES, self.editor_tabs):
            tab.style = "primary" if mode == self.editor_mode else "plain"

    def reset_blocks(self):
        """New formulas (New, Load): the blocks start over."""
        self.block_list = BlockList()
        self.add_menu_open = False
        self.add_target = None
        self.block_drag = self.block_drop = None
        self.block_editor = self._block_editor_key = None
        self._drag_before = None
        self._close_boxes()

    def restore_blocks(self, blocks):
        """A saved function's blocks again (Load): its list, shown on the Blocks tab.

        The functions it uses are read as they are now: one edited since
        follows through, and the formulas follow the blocks. A stored entry
        that cannot be read leaves the function's own formulas alone.
        """
        self.reset_blocks()
        if not blocks:
            return
        restored = BlockList.from_dicts(blocks)
        if len(restored.blocks) != len(blocks) or not same_entries(blocks, restored.blocks):
            return                     # a broken entry or slot: the saved text is what we have
        self.block_list = restored
        self.block_list.refresh(self._library())
        self.set_editor_mode("blocks")
        formulas = list(self.block_list.formulas())
        if self.editor.lines != formulas:
            self.editor.set_lines(formulas)

    # --- the panel's layout ------------------------------------------------------------------
    @property
    def blocks_panel_rect(self):
        """Where the blocks panel draws: the editor's body, under its header."""
        header = self.editor.header_rect
        return pygame.Rect(header.x, header.bottom, header.w,
                           self.editor.rect.bottom - header.bottom)

    def block_row_rect(self, index):
        area = self.blocks_panel_rect
        return pygame.Rect(area.x + px(INSET), area.y + px(INSET) + index * px(ROW_H),
                           area.w - 2 * px(INSET), px(ROW_H))

    def block_remove_rect(self, index):
        row = self.block_row_rect(index)
        return pygame.Rect(row.right - px(REMOVE_W), row.y, px(REMOVE_W), row.h)

    def block_handle_rect(self, index):
        """A Group row's drag grip (None for other rows)."""
        blocks = self.block_list.blocks
        if not 0 <= index < len(blocks) or not isinstance(blocks[index], Group):
            return None
        row = self.block_row_rect(index)
        return pygame.Rect(row.x + px(2), row.y + px(2), px(HANDLE_W), row.h - px(4))

    def block_op_rect(self, index):
        """The combine operator chip of row ``index`` (None on the first row)."""
        if index == 0:
            return None
        row = self.block_row_rect(index)
        shift = px(HANDLE_W + 2) if isinstance(self.block_list.blocks[index], Group) else 0
        return pygame.Rect(row.x + px(2) + shift, row.centery - px(OP_H) // 2,
                           px(OP_W), px(OP_H))

    def cycle_block_operator(self, index):
        """Row ``index``'s operator one step on, the formulas written again; False if refused."""
        if not self.block_list.cycle_operator(index, limit=config.MAX_EXPR_LEN):
            if index > 0:
                self._refuse_too_long()
            return False
        self._blocks_changed()
        return True

    # --- groups and dragging -----------------------------------------------------------------
    def _group_slots(self, index):
        """{"left": rect, "op": rect, "right": rect} for a Group row, else None."""
        blocks = self.block_list.blocks
        if not 0 <= index < len(blocks) or not isinstance(blocks[index], Group):
            return None
        row = self.block_row_rect(index)
        chip = self.block_op_rect(index)
        handle = self.block_handle_rect(index)
        start = chip.right if chip is not None else (handle.right if handle is not None
                                                     else row.x + px(2))
        left = start + px(3)
        right = row.right - px(REMOVE_W + 3)
        width = max(px(14), (right - left - px(GROUP_OP_W)) // 2)
        top, height = row.y + px(2), row.h - px(4)
        left_rect = pygame.Rect(left, top, width, height)
        op_rect = pygame.Rect(left_rect.right, top, px(GROUP_OP_W), height)
        return {"left": left_rect, "op": op_rect,
                "right": pygame.Rect(op_rect.right, top, width, height)}

    def block_slot_rect(self, index, side):
        """The slot ``side`` ("left"/"right") of Group row ``index`` (None otherwise)."""
        slots = self._group_slots(index)
        return None if slots is None or side not in ("left", "right") else slots[side]

    def block_slot_remove_rect(self, index, side):
        """The remove cross of a filled slot (None when empty or not a slot)."""
        slot = self.block_slot_rect(index, side)
        if slot is None or self.block_list.at((index, side)) is None:
            return None
        return pygame.Rect(slot.right - px(SLOT_REMOVE_W), slot.y, px(SLOT_REMOVE_W), slot.h)

    def _slot_at(self, pos):
        """The path (index, "left"/"right") of the slot at ``pos``, or None."""
        for k in range(len(self.block_list.blocks)):
            for side in ("left", "right"):
                rect = self.block_slot_rect(k, side)
                if rect is not None and rect.collidepoint(pos):
                    return (k, side)
        return None

    def _group_op_at(self, pos):
        """The index of the Group whose inner operator is at ``pos``, or None."""
        for k in range(len(self.block_list.blocks)):
            slots = self._group_slots(k)
            if slots is not None and slots["op"].collidepoint(pos):
                return k
        return None

    def cycle_group_combine(self, index):
        """Group ``index``'s inner operator one step on, the formulas written again."""
        if not self.block_list.cycle_combine(index, limit=config.MAX_EXPR_LEN):
            self._refuse_too_long()
            return False
        self._blocks_changed()
        return True

    def _start_block_drag(self, source, pos):
        """A press on an entry: a click selects it, moving past DRAG_START drags it."""
        entry = self.block_list.at(source)
        if entry is None:
            return False
        self.block_drag = {"source": source, "entry": entry, "start": pos, "pos": pos,
                           "active": False}
        self.block_drop = None
        return True

    def _drop_at(self, pos):
        """Where a dragged entry would go at ``pos``.

        ("slot", path) over a slot, ("onto", k) over the middle of another row
        (combine the two), ("index", n) in a gap, or None for itself.
        """
        source = self.block_drag["source"]
        slot = self._slot_at(pos)
        if slot is not None:
            if slot == source or (slot[:len(source)] == source and len(slot) > len(source)):
                return None
            return ("slot", slot)
        n = len(self.block_list.blocks)
        for k in range(n):
            row = self.block_row_rect(k)
            if not row.collidepoint(pos):
                if pos[1] < row.centery:
                    return ("index", k)         # above this row: insert here
                continue
            if k != source[0] and row.y + px(6) <= pos[1] <= row.bottom - px(6):
                return ("onto", k)
            return ("index", k if pos[1] < row.centery else k + 1)
        return ("index", n)

    def _drag_event(self, event):
        """The entry drag owns the mouse; True while it does."""
        drag = self.block_drag
        if drag is None:
            return False
        if event.type == pygame.MOUSEMOTION:
            if not getattr(event, "buttons", (1, 0, 0))[0]:
                self.block_drag = self.block_drop = None
                return False
            drag["pos"] = event.pos
            if not drag["active"]:
                dx, dy = event.pos[0] - drag["start"][0], event.pos[1] - drag["start"][1]
                if dx * dx + dy * dy < px(DRAG_START) ** 2:
                    return True
                drag["active"] = True
            self.block_drop = self._drop_at(event.pos)
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            source, drop, active = drag["source"], self.block_drop, drag["active"]
            self.block_drag = self.block_drop = None
            if not active:
                return False            # a click: the rest of the tab handles it
            if drop is not None:
                if drop[0] == "slot":
                    moved = self.block_list.move_to_slot(source, drop[1],
                                                         limit=config.MAX_EXPR_LEN)
                elif drop[0] == "onto":
                    moved = self.block_list.combine_into(source, drop[1],
                                                         combine=drag["entry"].op,
                                                         limit=config.MAX_EXPR_LEN)
                else:
                    moved = self.block_list.move_to_index(source, drop[1],
                                                          limit=config.MAX_EXPR_LEN)
                if moved:
                    self._blocks_changed()
                else:
                    self.audio.play("error")
            return True
        return True

    def _place_add_button(self):
        area = self.blocks_panel_rect
        rows = len(self.block_list.blocks)
        top = area.y + px(INSET) + rows * px(ROW_H) + (px(2) if rows else 0)
        self.add_button.rect = pygame.Rect(area.x + px(INSET), top,
                                          area.w - 2 * px(INSET), px(ADD_H))
        self.add_button.enabled = self.block_list.can_add and self.blocks_editable
        self.reuse_button.rect = pygame.Rect(self.add_button.rect)
        self.reuse_button.enabled = self.on_blocks_tab

    # --- where a floating box goes -----------------------------------------------------------
    def _float_rect(self, height):
        """The open box, ``height`` px tall: placed when it opened, then kept inside the window."""
        if self._float_topleft is None:
            self._float_topleft = self._choose_float_topleft(height)
        x, y = self._float_topleft
        w = px(FLOAT_W)
        x = min(max(x, 0), config.WINDOW_W - w)
        y = min(max(y, 0), config.WINDOW_H - height)
        return pygame.Rect(x, y, w, height)

    def _choose_float_topleft(self, height):
        if self._dragged_topleft is not None:
            return self._dragged_topleft
        circles, points = self._float_avoid()
        return place_box(tuple(self.plot_rect), (px(FLOAT_W), height), px(EDGE),
                         circles, points)

    def _float_avoid(self):
        """Screen circles (the probe's start) and points (its path) to keep clear."""
        circles, points = [], []
        try:
            at = self.viewport.to_screen(self.start_x, self.start_y)
        except (TypeError, ValueError, OverflowError):
            at = None
        if at is not None:
            circles.append((*at, px(START_AVOID_PX)))
        for x, y in self.probe[::PROBE_SAMPLE]:
            try:
                points.append(self.viewport.to_screen(x, y))
            except (TypeError, ValueError, OverflowError):
                continue
        return circles, points

    def _close_boxes(self):
        """The open box closed or gives way to another: the next one is placed again."""
        self._float_topleft = None
        self._box_drag = None
        self._drag_before = None      # an abandoned slider drag is not part of the next one
        self.block_drag = self.block_drop = None    # nor an abandoned block drag

    def _open_box_rect(self):
        if not self.on_blocks_tab:
            return None
        return self.add_menu_rect() if self.add_menu_open else self.block_editor_rect()

    def _title_rect(self, box):
        """The part of a box's title bar that drags it (not its close cross)."""
        return pygame.Rect(box.x, box.y, self._close_rect(box).x - box.x, px(FLOAT_TITLE_H))

    def _box_drag_event(self, event):
        """Dragging a box by its title bar; True while the drag owns the mouse."""
        if self._box_drag is not None:
            if event.type == pygame.MOUSEMOTION:
                box = self._open_box_rect()
                if box is None:
                    self._box_drag = None
                    return False
                dx, dy = self._box_drag
                x = min(max(event.pos[0] - dx, 0), config.WINDOW_W - box.w)
                y = min(max(event.pos[1] - dy, 0), config.WINDOW_H - box.h)
                self._float_topleft = self._dragged_topleft = (x, y)
                return True
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self._box_drag = None
            return event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            box = self._open_box_rect()
            if box is not None and self._title_rect(box).collidepoint(event.pos):
                self._box_drag = (event.pos[0] - box.x, event.pos[1] - box.y)
                return True
        return False

    def _menu_functions(self):
        """The saved functions the add menu offers (never the one being edited)."""
        return [function for function in self._library()
                if function.id != self.editing_id]

    def add_menu_rect(self):
        height = self.block_menu.height(self._menu_functions())
        return self._float_rect(height)

    def add_menu_item_rect(self, index):
        """The rect of visible menu row ``index`` (0 is the first shown)."""
        return self.block_menu.item_rect(self.add_menu_rect(), index, self._menu_functions())

    def _close_rect(self, box):
        return pygame.Rect(box.right - px(CLOSE_W + 6), box.y + px(4), px(CLOSE_W), px(CLOSE_W))

    def block_editor_rect(self):
        """The floating box of the selected block's editor (None when nothing is selected)."""
        editor = self._sync_block_editor()
        return None if editor is None else editor.box

    def editor_back_rect(self):
        """The Back button in a nested editor's title bar (None at the top level)."""
        path = self.block_list.selected_path
        editor = self.block_editor
        if self.add_menu_open or path is None or len(path) <= 1 or editor is None \
                or editor.box is None:
            return None
        box = editor.box
        return pygame.Rect(box.x + px(4), box.y + px(4), px(BACK_W), px(FLOAT_TITLE_H - 8))

    def editor_back(self):
        """Go up one level from a slot selection; False at the top level."""
        path = self.block_list.selected_path
        if path is None or len(path) <= 1:
            return False
        parent = path[:-1]
        self.select_block(parent[0], parent[1:])
        return True

    # --- the selected block's editor ---------------------------------------------------------
    def _rows_height(self, entry):
        """The rows height of the selected entry's editor (0: no editor)."""
        if isinstance(entry, Block):
            return (len(BLOCK_OPTIONS[entry.kind]) + len(BLOCK_PARAMS[entry.kind])) * px(34)
        if isinstance(entry, (FunctionRef, Group)):
            # Its variables (or slots), then the entries it is made of (a box to open layer by layer).
            return FunctionEditor.rows_height(entry)
        return 0

    def _sync_block_editor(self):
        """The editor of the selected entry, made again when the selection changes.

        A block gets its sliders and toggles, a saved function its variables and
        what it is made of; anything else has none.
        """
        slot = self.block_list.selected_slot
        entry = self.block_list.selected_block
        rows_h = self._rows_height(entry)
        if not rows_h:
            self.block_editor = self._block_editor_key = None
            if not self.add_menu_open:
                self._close_boxes()
            return None
        editor = self.block_editor
        if (editor is not None and self._block_editor_key is not None
                and self._block_editor_key[0] == entry and self._block_editor_key[1] == slot):
            # The same entry (its index may have moved when another row was
            # removed): the box may have been dragged, clamped or resized by
            # an opened layer, so its rows are re-flowed, never rebuilt (a
            # rebuild would lose the layer).  The state is re-read, too.
            inner = getattr(editor, "height", rows_h)
            height = px(FLOAT_TITLE_H) + inner + px(FLOAT_PAD)
            box = self._float_rect(height)
            area = pygame.Rect(box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H),
                               box.w - 2 * px(FLOAT_PAD), inner)
            editor.place(box, area)
            editor.enabled = self.blocks_editable
            self._block_editor_key = (entry, slot, tuple(box.topleft))
            return editor
        height = px(FLOAT_TITLE_H) + rows_h + px(FLOAT_PAD)
        box = self._float_rect(height)
        area = pygame.Rect(box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H),
                           box.w - 2 * px(FLOAT_PAD), rows_h)
        if isinstance(entry, Block):
            names = list(BLOCK_OPTIONS[entry.kind]) + list(BLOCK_PARAMS[entry.kind])
            editor = BlockEditor(entry, names, area, on_change=self._block_edited)
        else:
            editor = FunctionEditor(entry, area, on_change=self._block_edited,
                                    on_add=self._add_to_slot)
        editor.box = box
        editor.enabled = self.blocks_editable
        self.block_editor, self._block_editor_key = editor, (entry, slot, tuple(box.topleft))
        return editor

    def _block_edited(self, block):
        """A slider or toggle of the floating editor changed the selected entry."""
        path = self.block_list.selected_path
        if path is None:
            return
        if not self.block_list.set_at(path, block, limit=config.MAX_EXPR_LEN):
            # It would not fit the editor: the box goes back to the entry the list
            # holds, and nothing is written.
            if self.block_editor is not None:
                self.block_editor.set_block(self.block_list.selected_block)
                self._block_editor_key = (self.block_editor.block,
                                          self.block_list.selected_slot,
                                          tuple(self.block_editor.box.topleft))
            self._say(TOO_LONG_TEXT, config.WARNING)
            self.audio.play("error")
            return
        if self.block_editor is not None:           # same editor: keep the drag going
            self._block_editor_key = (block, self.block_list.selected_slot,
                                      tuple(self.block_editor.box.topleft))
        dragging = self.block_editor is not None and self.block_editor._dragging is not None
        if dragging and self._drag_before is None:
            self._drag_before = list(self.editor.lines)
        self._blocks_changed(record=not dragging)

    def _end_slider_drag(self):
        """The slider was let go: the whole drag becomes one undo step of the editor."""
        before, self._drag_before = self._drag_before, None
        final = list(self.editor.lines)
        if before is None or before == final:
            return
        self.editor.lines = before          # put the text from before the drag back quietly ...
        self.editor.set_lines(final)        # ... so writing the result again records one step

    # --- changes to the list -----------------------------------------------------------------
    def _blocks_changed(self, record=True):
        """The list changed: the editor gets compose(blocks).

        The formulas go into the editor as one undo step (Ctrl+Z on the Text
        tab takes them back); while a slider is dragged they follow it
        unrecorded, and letting go records the whole drag once
        (_end_slider_drag).  The preview follows the editor as it always does.
        """
        formulas = list(self.block_list.formulas())
        if self.editor.lines != formulas:
            self.editor.set_lines(formulas, record=record)

    def _refuse_too_long(self):
        self._say(TOO_LONG_TEXT, config.WARNING)
        self.audio.play("error")

    def _add_entry(self, entry, target=None):
        """``entry`` into slot ``target`` or last in the list, selected; False if refused."""
        if target is not None:
            ok = self.block_list.set_at(target, entry, limit=config.MAX_EXPR_LEN)
            if ok:
                self.block_list.select(target[0], target[1:])
        else:
            ok = self.block_list.append(entry, limit=config.MAX_EXPR_LEN)
        if not ok:
            if target is not None:
                self._say(REFUSED_TEXT, config.WARNING)
                self.audio.play("error")
            elif self.block_list.can_add:
                self._refuse_too_long()
            return False
        self._close_boxes()                         # the new entry's editor is placed anew
        self._blocks_changed()
        return True

    def add_block(self, kind, target=None):
        """Add a ``kind`` block with its defaults, last (or in ``target``), selected;
        False when the list is full or the editor could not hold the formulas."""
        self.add_menu_open = False
        return self._add_entry(Block(kind), target)

    def add_function(self, function, target=None):
        """Add a saved Block Workshop function as one entry, last (or in ``target``),
        selected; False when the list is full or the editor could not hold the formulas."""
        self.add_menu_open = False
        entry = self.block_list.function_entry(function)
        if entry is None:
            self._refuse_too_long()
            return False
        return self._add_entry(entry, target)

    def add_group(self, combine, target=None):
        """Add an empty operator group, last (or in ``target``), selected."""
        self.add_menu_open = False
        return self._add_entry(Group(combine=combine), target)

    def remove_block(self, index):
        if index == self.block_list.selected:
            self._close_boxes()
        self.block_list.remove(index)
        self._blocks_changed()

    def select_block(self, index, slot=()):
        """Select row ``index`` (or a slot in it); the same entry again unselects."""
        path = None if index is None else (index, *slot)
        if path is not None and path == self.block_list.selected_path:
            index, slot = None, ()
        if (index, slot) != (self.block_list.selected, self.block_list.selected_slot) \
                or self.add_menu_open:
            self._close_boxes()
        self.block_list.select(index, slot)
        self.add_menu_open = False

    def use_blocks_again(self):
        """Write the blocks' formulas over the hand-edited ones (one undo step)."""
        self.editor.set_lines(list(self.block_list.formulas()))

    def _add_to_slot(self, keys):
        """The floating editor asked for an add below the selected entry."""
        root = self.block_list.selected_path
        if root is not None:
            self._open_add_menu((*root, *keys))

    def _open_add_menu(self, target=None):
        self._close_boxes()
        if target is None:
            self.block_list.select(None)
        self.add_target = target
        self.block_menu.scroll = 0       # the menu starts at the top, every time
        self.add_menu_open = True

    # --- input -------------------------------------------------------------------------------
    def _blocks_event(self, event):
        """The tabs (always), then the Blocks tab; True when the event was theirs."""
        if not self.blocks_tabs_shown:
            return False
        pos = getattr(event, "pos", None)
        if pos is not None:
            self._mouse_pos = pos
        for mode, tab in zip(EDITOR_MODES, self.editor_tabs):
            if tab.handle_event(event) == "click":
                self.audio.play("click")
                self.set_editor_mode(mode)
                return True
        if not self.on_blocks_tab:
            self.add_menu_open = False
            self._box_drag = None
            self.block_drag = self.block_drop = None
            return False
        if self._drag_event(event):
            return True
        down = event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
        if down:
            back = self.editor_back_rect()
            if back is not None and back.collidepoint(event.pos):
                self.audio.play("click")
                self.editor_back()
                return True
        if self._box_drag_event(event):
            return True
        if self.add_menu_open:
            functions = self._menu_functions()
            if event.type == pygame.MOUSEWHEEL:
                self.block_menu.wheel(functions, event.y)
                return True
            if down:
                picked = self.block_menu.hit(self.add_menu_rect(), event.pos, functions)
                self.add_menu_open = False
                target, self.add_target = self.add_target, None
                if picked is not None:
                    kind, value = picked
                    self.audio.play("click")
                    if kind == "block":
                        self.add_block(value, target)
                    elif kind == "function":
                        self.add_function(value, target)
                    else:
                        self.add_group(value, target)
                # A click anywhere else only closes the menu.
                return True
            return event.type == pygame.MOUSEBUTTONUP and \
                self.add_menu_rect().collidepoint(event.pos)
        editor = self._sync_block_editor()
        if editor is not None:
            box = editor.box
            if down and self._close_rect(box).collidepoint(event.pos):
                self.audio.play("click")
                self.select_block(None)
                return True
            # A focused text field owns the keyboard: the sliders take no keys then.
            takes_key = event.type != pygame.KEYDOWN or not self._text_field_active()
            if takes_key and editor.handle_event(event):
                if self._drag_before is not None and editor._dragging is None:
                    self._end_slider_drag()
                return True
            if down and box.collidepoint(event.pos):
                return True                 # a click on the box is the box's
        self._place_add_button()
        button = self.reuse_button if self.blocks_state == DETACHED else self.add_button
        result = button.handle_event(event)
        if result == "click":
            self.audio.play("click")
            if self.blocks_state == DETACHED:
                self.use_blocks_again()
            else:
                self._open_add_menu()
            return True
        if result == "disabled":
            self.audio.play("error")
            return True
        if down:
            group_index = self._group_op_at(event.pos)
            if self.blocks_editable and group_index is not None:
                self.audio.play("click")
                self.cycle_group_combine(group_index)
                return True
            slot = self._slot_at(event.pos)
            if slot is not None:
                if self.blocks_editable:
                    remove = self.block_slot_remove_rect(*slot)
                    if remove is not None and remove.collidepoint(event.pos):
                        self.audio.play("click")
                        self.block_list.take(slot)
                        self._blocks_changed()
                        return True
                    self.audio.play("click")
                    if self.block_list.at(slot) is None:
                        self._open_add_menu(slot)
                    else:
                        self.select_block(slot[0], slot[1:])
                        self._start_block_drag(slot, event.pos)
                return True
            for k in range(len(self.block_list.blocks)):
                handle = self.block_handle_rect(k)
                if self.blocks_editable and handle is not None and handle.collidepoint(event.pos):
                    self.audio.play("click")
                    self.select_block(k)
                    self._start_block_drag((k,), event.pos)
                    return True
                chip = self.block_op_rect(k)
                if self.blocks_editable and chip is not None and chip.collidepoint(event.pos):
                    self.audio.play("click")
                    self.cycle_block_operator(k)
                    return True
                if self.block_remove_rect(k).collidepoint(event.pos):
                    if self.blocks_editable:
                        self.audio.play("click")
                        self.remove_block(k)
                    return True
                if self.block_row_rect(k).collidepoint(event.pos):
                    if self.blocks_editable:
                        self.audio.play("click")
                        self.select_block(k)
                        self._start_block_drag((k,), event.pos)
                    return True
        return False

    # --- drawing -----------------------------------------------------------------------------
    def _draw_lab_editor(self, surface):
        """The Text editor or the Blocks panel, with the tabs on the header."""
        if not self.on_blocks_tab:
            self.editor.draw(surface)
        else:
            self.editor._draw_header(surface, False)
            area = self.blocks_panel_rect
            pygame.draw.rect(surface, config.EDITOR_BG, area)
            self._draw_blocks_list(surface)
            pygame.draw.rect(surface, config.EDITOR_BORDER, self.editor.rect, max(1, px(1)))
        if self.blocks_tabs_shown:
            for tab in self.editor_tabs:
                tab.draw(surface)

    def _draw_blocks_list(self, surface):
        editable = self.blocks_editable
        selected = self.block_list.selected
        for k, block in enumerate(self.block_list.blocks):
            row = self.block_row_rect(k)
            if k == selected and editable and not self.block_list.selected_slot:
                pygame.draw.rect(surface, config.EDITOR_LINE_HL, row, border_radius=px(4))
                pygame.draw.rect(surface, config.ACCENT, row, max(1, px(1)), border_radius=px(4))
            color = config.TEXT if editable else config.TEXT_FAINT
            x, width = row.x + px(6), row.w - px(REMOVE_W + 10)
            handle = self.block_handle_rect(k)
            if handle is not None:
                self._draw_handle(surface, handle, editable)
            chip = self.block_op_rect(k)
            if chip is not None:
                pygame.draw.rect(surface, config.BUTTON_PLAIN, chip, border_radius=px(4))
                draw_text(surface, block.op, chip.center, OP_SIZE,
                          config.ACCENT if editable else config.TEXT_FAINT, kind="bold",
                          anchor="center", translate=False)
                x, width = chip.right + px(5), width - chip.w - px(5)
            if isinstance(block, Group):
                self._draw_group_row(surface, k, editable)
            else:
                text = fit_text(verbatim(describe_entry(block)), width, ROW_SIZE)
                draw_text(surface, verbatim(text), (x, row.centery), ROW_SIZE, color,
                          anchor="midleft")
            _draw_cross(surface, self.block_remove_rect(k).center,
                        config.TEXT_DIM if editable else config.TEXT_FAINT)
        self._draw_block_drag(surface)
        self._place_add_button()
        if self.blocks_state == DETACHED:
            self.reuse_button.draw(surface)
        else:
            self.add_button.draw(surface)

    def _draw_handle(self, surface, rect, active):
        """A Group's drag grip: two columns of three dots."""
        color = config.TEXT_DIM if active else config.TEXT_FAINT
        radius = max(1, px(1))
        for dx in (rect.centerx - px(2), rect.centerx + px(2)):
            for dy in (-px(4), 0, px(4)):
                pygame.draw.circle(surface, color, (dx, rect.centery + dy), radius)

    def _draw_group_row(self, surface, index, active):
        """A Group row: its two slots (empty or filled) and the operator between them."""
        slots = self._group_slots(index)
        group = self.block_list.blocks[index]
        selected = self.block_list.selected_path if active else None
        for side in ("left", "right"):
            rect = slots[side]
            entry = getattr(group, side)
            lit = selected == (index, side)
            pygame.draw.rect(surface, config.EDITOR_LINE_HL if entry is not None
                             else config.BUTTON_PLAIN, rect, border_radius=px(4))
            pygame.draw.rect(surface, config.ACCENT if lit else config.EDITOR_BORDER, rect,
                             max(1, px(1)), border_radius=px(4))
            if entry is None:
                draw_text(surface, "+", rect.center, SLOT_SIZE, config.TEXT_FAINT,
                          kind="bold", anchor="center", translate=False)
            else:
                text = fit_text(verbatim(describe_entry(entry)),
                                rect.w - px(8) - px(SLOT_REMOVE_W), SLOT_SIZE)
                draw_text(surface, verbatim(text), (rect.x + px(4), rect.centery), SLOT_SIZE,
                          config.TEXT if active else config.TEXT_FAINT, anchor="midleft")
                _draw_cross(surface, self.block_slot_remove_rect(index, side).center,
                            config.TEXT_DIM if active else config.TEXT_FAINT, half=3)
        draw_text(surface, group.combine, slots["op"].center, OP_SIZE,
                  config.ACCENT if active else config.TEXT_FAINT, kind="bold",
                  anchor="center", translate=False)

    def _draw_block_drag(self, surface):
        """The dragged entry under the mouse and where it would go."""
        drag = self.block_drag
        if drag is None or not drag["active"]:
            return
        drop = self.block_drop
        if drop is not None:
            if drop[0] == "slot":
                rect = self.block_slot_rect(*drop[1])
                if rect is not None:
                    pygame.draw.rect(surface, config.ACCENT, rect, max(1, px(2)),
                                     border_radius=px(4))
            elif drop[0] == "onto":
                pygame.draw.rect(surface, config.ACCENT, self.block_row_rect(drop[1]),
                                 max(1, px(2)), border_radius=px(4))
            else:
                n = len(self.block_list.blocks)
                if drop[1] < n:
                    y = self.block_row_rect(drop[1]).top
                elif n:
                    y = self.block_row_rect(n - 1).bottom
                else:
                    y = self.blocks_panel_rect.y + px(INSET)
                left = self.blocks_panel_rect.x + px(INSET)
                pygame.draw.line(surface, config.ACCENT, (left, y),
                                 (self.blocks_panel_rect.right - px(INSET), y),
                                 max(2, px(2)))
        text = fit_text(verbatim(describe_entry(drag["entry"])), px(180), ROW_SIZE)
        width = get_font(ROW_SIZE).size(text)[0] + px(18)
        rect = pygame.Rect(0, 0, width, px(ROW_H))
        rect.x = min(max(drag["pos"][0] + px(10), 0), config.WINDOW_W - width)
        rect.y = min(max(drag["pos"][1] - px(ROW_H) // 2, 0), config.WINDOW_H - px(ROW_H))
        pygame.draw.rect(surface, config.EDITOR_BG, rect, border_radius=px(4))
        pygame.draw.rect(surface, config.ACCENT, rect, max(1, px(1)), border_radius=px(4))
        draw_text(surface, verbatim(text), (rect.x + px(8), rect.centery), ROW_SIZE,
                  config.TEXT, anchor="midleft")

    def _draw_blocks_formulas(self, surface, rect):
        """Fx = ..., Fy = ... in ``rect``, read only: what the editor holds."""
        pygame.draw.rect(surface, config.EDITOR_BG, rect, border_radius=px(4))
        pygame.draw.rect(surface, config.EDITOR_BORDER, rect, max(1, px(1)),
                         border_radius=px(4))
        x = rect.x + px(FORMULA_PAD)
        width = rect.w - 2 * px(FORMULA_PAD)
        draw_text(surface, "FORMULAS", (x, rect.y + px(FORMULA_PAD)), FORMULA_LABEL_SIZE,
                  config.TEXT_DIM, kind="bold")
        y = rect.y + px(FORMULA_PAD) + px(14)
        for name, text in zip(("Fx", "Fy"), self.editor.lines):
            line = fit_text(verbatim(f"{name} = {text or '0'}"), width, FORMULA_SIZE,
                            kind="mono")
            draw_text(surface, verbatim(line), (x, y), FORMULA_SIZE, config.SYN_VARIABLE,
                      kind="mono")
            y += px(FORMULA_H)

    def _draw_blocks_overlays(self, surface):
        """The boxes floating on the preview: the add menu or the selected block's editor."""
        if not self.on_blocks_tab:
            return
        if self.add_menu_open:
            self._draw_add_menu(surface)
        else:
            editor = self._sync_block_editor()
            if editor is not None:
                editor.enabled = self.blocks_editable
                title = getattr(editor, "title", None) or describe_entry(editor.block)
                self._draw_float_box(surface, editor.box, verbatim(title),
                                     back=len(self.block_list.selected_path or ()) > 1)
                editor.draw(surface)

    def _draw_float_box(self, surface, box, title, back=False):
        pygame.draw.rect(surface, config.EDITOR_BG, box, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT, box, max(1, px(1)), border_radius=px(6))
        close = self._close_rect(box)
        x = box.x + px(FLOAT_PAD)
        if back:
            draw_text(surface, "‹ " + t("Back"), (x, box.y + px(FLOAT_TITLE_H) // 2), 12,
                      config.ACCENT, kind="bold", anchor="midleft")
            x += px(BACK_W)
        title = fit_text(title, close.x - x - px(4), FLOAT_TITLE_SIZE)
        draw_text(surface, verbatim(title),
                  (x, box.y + px(FLOAT_TITLE_H) // 2), FLOAT_TITLE_SIZE,
                  config.TEXT, kind="bold", anchor="midleft")
        _draw_cross(surface, close.center, config.TEXT_DIM)

    def _draw_add_menu(self, surface):
        block_menu.draw(surface, self.add_menu_rect(), self.block_menu,
                        self._menu_functions(), getattr(self, "_mouse_pos", (-1, -1)))


__all__ = ["LabBlocksMixin", "TAB_LABELS", "ROW_H"]
