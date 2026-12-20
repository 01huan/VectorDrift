"""The game editor's Text / Blocks tabs: the block Builder on the game screen.

On every level with the editor (campaign, daily, random, custom and
community; never LAN Match, the tutorial or the lessons) the editor's title
bar holds two tabs: Text, the Fx / Fy editor as always, and Blocks, the
Builder. The tab the player picks is saved (preferences.editor_mode) and
used on the next level. config.BUILDER_TAB = False hides the tabs (the
editor alone).

The formulas in the editor stay the only truth. The Builder writes
compose(blocks) into the editor; launch, preview, PROBLEMS, replays and
records never know it exists.

The Blocks tab, under the title bar:

  blocks list   one row per entry (a block, a saved Block Workshop function or
                an operator group), its describe_entry() line (a group shows
                its two slots), a remove cross, and from the second row a
                combine operator chip (a click cycles + - * /: how the entry
                joins the one before it); a click selects the row (lit), a
                click on the lit row unselects it. A row dragged up or down
                reorders it, dropped on another row combines the two into a
                group, and dropped on a slot nests it there; a slot's entry
                drags back out, and an empty slot opens the add menu.
  + Add block   opens the menu shared with the lab (block_menu): the operator
                group, the five blocks (name and summary from
                field_blocks.toml), then the functions saved in the Block
                Workshop - the lab is where a function becomes a block.  The one
                picked is added last and selected.  Dim at MAX_BLOCKS (4).
  formulas      Fx = ..., Fy = ..., read only, at the bottom: what the
                blocks write into the editor at every change ("0" and "0"
                with no blocks), as one undo step; a slider drag is one
                step, recorded when it is let go

The selected block's editor (block_editor.BlockEditor: every parameter and
option) floats on the map, wider than the left panel so the sliders have
room; so does the add menu. Neither box shows in flight.

Where a box goes is decided once, when it opens (a block selected, the add
menu opened): the map corner that covers least of the ship's launch point,
the target, the trajectory preview and the selected block's key points
(box_place.place_box). An open box never moves by itself, so a slider
dragged while the preview changes stays under the mouse. Its title bar
drags it, kept whole inside the window; after a drag every box of this
level opens where the last one was dragged (a new GameScene, that is the
next level, places them again; nothing is saved).

The blocks and the formulas are compared at every frame (builder.sync_state),
never flagged:

  edited by hand  the editor no longer holds compose(blocks): the list and
                  the block editor are dim and locked, a line says so, and
                  "Use blocks again" writes the blocks' formulas over the
                  editor (one undo step, so Ctrl+Z on the Text tab undoes it)
  typed, no blocks  a line warns that adding a block replaces the typed
                  formula, and + Add block first asks Replace / Cancel: a
                  formula typed by hand may have taken long to write

The formulas section shows only while the blocks and the editor agree.

In flight the formulas are locked on both tabs as usual; the tabs still
switch, to look.
"""

import pygame

from .. import config
from ..block_guides import GuideCenter, block_guides
from ..box_place import place_box
from ..builder import DETACHED, EMPTY, SYNCED, TYPED, BlockList
from ..config import px
from ..field_blocks import (BLOCK_OPTIONS, BLOCK_PARAMS, Block, FunctionRef, Group,
                            describe_entry)
from ..function_library import library
from ..i18n import t, verbatim
from ..preferences import EDITOR_MODES
from ..ui import Button, draw_text, fit_text, get_font, wrap_text
from . import block_menu
from .block_editor import BlockEditor, FunctionEditor
from .block_menu import DETACHED_TEXT, REUSE_LABEL, TYPED_TEXT, BlockMenu
from .game_layout import LEGEND_LABEL_Y, SETUP

TAB_W = (64, 76)                    # logical px of the Text and Blocks tabs
TAB_H = 22
TAB_GAP = 4
TAB_SIZE = 13
TAB_LABELS = ("Text", "Blocks")

# The Blocks tab (logical px)
INSET = 8                           # from the panel's edges
ROW_H = 26                          # a row of the blocks list
ROW_SIZE = 14
REMOVE_W = 24                       # the remove cross at a row's right end
OP_W, OP_H = 20, 18                  # the combine operator chip (from the second row)
OP_SIZE = 13
SLOT_SIZE = 12                      # a group's slot text
SLOT_REMOVE_W = 16                  # the remove cross at a filled slot's right end
GROUP_OP_W = 22                     # the operator between a group's two slots
HANDLE_W = 12                       # a group's drag grip, before its operator chip
DRAG_START = 4                      # logical px before a press becomes a drag
ADD_H = 28
ADD_SIZE = 14
FORMULA_H = 20
FORMULA_SIZE = 13
SECTION_GAP = 8
MESSAGE_SIZE = 13                   # the line above the list (edited by hand, typed)
MESSAGE_H = 18

CONFIRM_TITLE = "Replace your formula?"
CONFIRM_W, CONFIRM_H = 440, 180     # the Replace / Cancel dialog
CONFIRM_PAD = 24
CONFIRM_BUTTON = (130, 38)

# Floating on the map: the selected block's editor and the add menu
FLOAT_W = 360
FLOAT_PAD = 12
FLOAT_TITLE_H = 30
FLOAT_TITLE_SIZE = 14
CLOSE_W = 22                        # the close cross in a floating box's corner
BACK_W = 58                         # the Back button in a nested editor's title bar
EDGE = 8                            # floating boxes keep this far from the map's edges
AVOID_SHIP_M = 1.0                  # a box keeps off this far around the launch point (m)
AVOID_TARGET_M = 0.5                # ... and this far beyond the target's radius (m)


def _draw_cross(surface, center, color, half=5):
    """An x drawn with two lines (the ✕ glyph is missing from the bundled fonts)."""
    x, y = center
    width = max(1, px(2))
    h = px(half)
    pygame.draw.line(surface, color, (x - h, y - h), (x + h, y + h), width)
    pygame.draw.line(surface, color, (x - h, y + h), (x + h, y - h), width)


class GameBuilderMixin:
    """Tabs, the saved choice and where the Blocks tab replaces the editor."""

    offers_builder = True           # False on tutorial and lesson screens
    persist_editor_mode = True      # False where a tab choice is not the player's default

    def _init_builder(self):
        # Every level with the editor gets the tabs (campaign, daily, random,
        # custom and community); the tutorial and the lessons do not
        # (offers_builder is False there), and LAN Match is not a GameScene.
        self.builder_tabs_shown = bool(config.BUILDER_TAB and self.offers_builder)
        mode = getattr(getattr(self.manager, "preferences", None), "editor_mode", "text")
        self.editor_mode = mode if self.builder_tabs_shown and mode in EDITOR_MODES else "text"
        header = self.editor.header_rect
        x = header.x + px(6)
        top = header.centery - px(TAB_H) // 2
        self.builder_tabs = []
        for label, width in zip(TAB_LABELS, TAB_W):
            self.builder_tabs.append(Button((x, top, px(width), px(TAB_H)), label, style="plain",
                                            font_size=TAB_SIZE))
            x += px(width + TAB_GAP)
        self._light_builder_tabs()
        # Kept as the session holds them: a retry must not undo an adjustment
        # made with the function editor (the entries follow the library when
        # one is loaded, not when a scene starts).
        self.block_list = BlockList.from_dicts(getattr(self.session, "blocks", None))
        self.add_button = Button((0, 0, 0, px(ADD_H)), "+ Add block", style="plain", font_size=ADD_SIZE)
        self.block_menu = BlockMenu()   # the add menu's rows (blocks, functions, groups)
        self.add_menu_open = False
        self.add_target = None          # the slot the add menu fills, or None for the list's end
        self.block_drag = None          # the entry being dragged (a dict), or None
        self.block_drop = None          # where it would go: ("slot", path) or ("index", n)
        self.block_editor = None        # the selected entry's editor (BlockEditor / FunctionEditor)
        self._block_editor_key = None   # (selected path, entry, box) of that editor
        self._drag_before = None        # the editor's lines when a slider drag began
        self.reuse_button = Button((0, 0, 0, px(ADD_H)), REUSE_LABEL, style="primary", font_size=ADD_SIZE)
        self.builder_confirm = None     # the Replace / Cancel dialog's buttons while it is up
        self._float_topleft = None      # where the open box went when it opened
        self._dragged_topleft = None    # where a box was last dragged to on this level
        self._box_drag = None           # the grab offset while a title bar is dragged

    @property
    def on_blocks_tab(self):
        return getattr(self, "builder_tabs_shown", False) and self.editor_mode == "blocks"

    @property
    def builder_rect(self):
        """Where the Blocks tab draws: the editor's place under its title bar, down to the legend."""
        header = self.editor.header_rect
        bottom = px(LEGEND_LABEL_Y) - px(14)
        return pygame.Rect(header.x, header.bottom, header.w, bottom - header.bottom)

    @property
    def builder_active(self):
        """The Blocks tab takes clicks: it is shown and the ship is being set up."""
        return self.on_blocks_tab and self.state == SETUP

    # --- do the blocks and the formulas agree? ----------------------------------------------
    @property
    def builder_state(self):
        """builder.SYNCED, EMPTY, TYPED or DETACHED: the blocks beside the editor's formulas."""
        return self.block_list.state(self.editor.lines)

    @property
    def blocks_editable(self):
        """The list and the block editor take changes: Blocks tab, setting up, not edited by hand."""
        return self.builder_active and self.builder_state != DETACHED

    def builder_message_lines(self):
        """The line above the list, wrapped (none while the blocks and the formulas agree)."""
        text = {DETACHED: DETACHED_TEXT, TYPED: TYPED_TEXT}.get(self.builder_state)
        if text is None:
            return []
        return wrap_text(text, MESSAGE_SIZE, self.builder_rect.w - 2 * px(INSET))

    # --- the Blocks tab's layout -------------------------------------------------------------
    def _list_top(self):
        lines = self.builder_message_lines()
        top = self.builder_rect.y + px(INSET)
        return top + (len(lines) * px(MESSAGE_H) + px(SECTION_GAP) if lines else 0)

    def block_row_rect(self, index):
        area = self.builder_rect
        return pygame.Rect(area.x + px(INSET), self._list_top() + index * px(ROW_H),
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
        return pygame.Rect(row.x + px(3), row.y + px(3), px(HANDLE_W), row.h - px(6))

    def block_op_rect(self, index):
        """The combine operator chip of row ``index`` (None on the first row)."""
        if index == 0:
            return None
        row = self.block_row_rect(index)
        shift = px(HANDLE_W + 3) if isinstance(self.block_list.blocks[index], Group) else 0
        return pygame.Rect(row.x + px(3) + shift, row.centery - px(OP_H) // 2,
                           px(OP_W), px(OP_H))

    def cycle_block_operator(self, index):
        """Row ``index``'s operator one step on, the formulas written again; False if refused."""
        if not self.block_list.cycle_operator(index, limit=config.MAX_EXPR_LEN):
            if index > 0:
                self.audio.play("error")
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
                                                     else row.x + px(3))
        left = start + px(4)
        right = row.right - px(REMOVE_W + 4)
        width = max(px(16), (right - left - px(GROUP_OP_W)) // 2)
        top, height = row.y + px(3), row.h - px(6)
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
            self.audio.play("error")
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
                return None             # itself, or inside itself
            return ("slot", slot)
        n = len(self.block_list.blocks)
        for k in range(n):
            row = self.block_row_rect(k)
            if not row.collidepoint(pos):
                if pos[1] < row.centery:
                    return ("index", k)         # above this row: insert here
                continue
            if k != source[0] and row.y + px(7) <= pos[1] <= row.bottom - px(7):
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
                self.block_drag = self.block_drop = None      # its release was lost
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
        return True                     # a drag keeps the other events to itself

    def _place_add_button(self):
        area = self.builder_rect
        top = self._list_top() + len(self.block_list.blocks) * px(ROW_H) + px(6)
        self.add_button.rect = pygame.Rect(area.x + px(INSET), top, area.w - 2 * px(INSET), px(ADD_H))
        self.add_button.enabled = self.block_list.can_add and self.blocks_editable
        self.reuse_button.rect = pygame.Rect(self.add_button.rect)
        self.reuse_button.enabled = self.builder_active

    def formula_top(self):
        return self.builder_rect.bottom - px(INSET) - 2 * px(FORMULA_H)

    # --- where a floating box goes -----------------------------------------------------------
    def _float_rect(self, height, block=None):
        """The open box, ``height`` px tall: placed when it opened, then kept inside the window.

        ``block`` is the block whose editor it is (its key points are kept
        clear), None for the add menu.
        """
        if self._float_topleft is None:
            self._float_topleft = self._choose_float_topleft(height, block)
        x, y = self._float_topleft
        w = px(FLOAT_W)
        x = min(max(x, 0), config.WINDOW_W - w)
        y = min(max(y, 0), config.WINDOW_H - height)
        return pygame.Rect(x, y, w, height)

    def _choose_float_topleft(self, height, block):
        if self._dragged_topleft is not None:
            return self._dragged_topleft
        circles, points = self._float_avoid(block)
        return place_box(tuple(config.PLOT_RECT), (px(FLOAT_W), height), px(EDGE), circles, points)

    def _float_avoid(self, block):
        """Screen circles (launch point, target) and points (preview, key points) to keep clear."""
        update = getattr(self, "_update_preview", None)
        if update is not None:
            update()                    # the formulas may have changed since the last frame
        cam = self.camera
        circles, points = [], []

        def screen(point):
            try:
                return cam.to_screen(*point)
            except (TypeError, ValueError, OverflowError):
                return None

        level = self.level
        for center, radius in ((self.launch_pos, AVOID_SHIP_M),
                               (level.target_center, level.target_radius + AVOID_TARGET_M)):
            at = screen(center)
            if at is not None:
                circles.append((*at, cam.length(radius)))
        preview = getattr(self, "preview", None)
        world = list(preview.points) if preview is not None else []
        if block is not None:
            world += [g.point for g in block_guides(block) if isinstance(g, GuideCenter)]
        points = [at for at in map(screen, world) if at is not None]
        return circles, points

    def _box_closed(self):
        """The open box closed or gives way to another: the next one is placed again."""
        self._float_topleft = None
        self._box_drag = None

    def _open_box_rect(self):
        if not self.builder_active:
            return None
        return self.add_menu_rect() if self.add_menu_open else self.block_editor_rect()

    def _title_rect(self, box):
        """The part of a box's title bar that drags it (not its close cross)."""
        return pygame.Rect(box.x, box.y, self._close_rect(box).x - box.x, px(FLOAT_TITLE_H))

    def _box_drag_event(self, event):
        """Dragging a box by its title bar; True while the drag owns the mouse."""
        if self._box_drag is not None:
            if event.type == pygame.MOUSEMOTION:
                if not getattr(event, "buttons", (1, 0, 0))[0]:
                    self._box_drag = None       # its release was lost (a modal took it)
                    return False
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
        """The saved Block Workshop functions the add menu offers (the lab makes blocks)."""
        return library(self.session)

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
        if editor is None:
            return None
        return editor.box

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
                self._box_closed()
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
            box = self._float_rect(height, entry if isinstance(entry, Block) else None)
            area = pygame.Rect(box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H),
                               box.w - 2 * px(FLOAT_PAD), inner)
            editor.place(box, area)
            editor.enabled = self.blocks_editable
            self._block_editor_key = (entry, slot, tuple(box.topleft))
            return editor
        height = px(FLOAT_TITLE_H) + rows_h + px(FLOAT_PAD)
        box = self._float_rect(height, entry if isinstance(entry, Block) else None)
        area = pygame.Rect(box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H),
                           box.w - 2 * px(FLOAT_PAD), rows_h)
        if isinstance(entry, Block):
            names = list(BLOCK_OPTIONS[entry.kind]) + list(BLOCK_PARAMS[entry.kind])
            editor = BlockEditor(entry, names, area, on_change=self._block_edited)
        else:
            editor = FunctionEditor(entry, area, on_change=self._block_edited,
                                    on_add=self._add_to_slot)
        editor.box = box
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

    def _end_builder_gesture(self):
        """End a box, slider or block drag: a modal opened, or its release was lost."""
        self._box_drag = None
        self._drag_before = None
        self.block_drag = self.block_drop = None
        editor = self.block_editor
        if editor is None or editor._dragging is None:
            return
        editor._dragging.dragging = False
        editor._dragging = None

    # --- changes to the list -----------------------------------------------------------------
    def _blocks_changed(self, record=True):
        """The list changed: the session keeps it and the editor gets compose(blocks).

        The formulas go into the editor as one undo step (Ctrl+Z on the Text
        tab takes them back); while a slider is dragged they follow it
        unrecorded, and letting go records the whole drag once
        (_end_slider_drag). The preview, PROBLEMS and the arrows follow the
        editor as they always do.
        """
        self.session.blocks = self.block_list.to_dicts()
        formulas = list(self.block_list.formulas())
        if self.editor.lines != formulas:
            self.editor.set_lines(formulas, record=record)

    def _add_entry(self, entry, target=None):
        """``entry`` into slot ``target`` or last in the list, selected; False if refused."""
        if target is not None:
            ok = self.block_list.set_at(target, entry, limit=config.MAX_EXPR_LEN)
            if ok:
                self.block_list.select(target[0], target[1:])
        else:
            ok = self.block_list.append(entry, limit=config.MAX_EXPR_LEN)
        if not ok:
            self.audio.play("error")
            return False
        self._box_closed()                          # the new entry's editor is placed anew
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
            self.audio.play("error")
            return False
        return self._add_entry(entry, target)

    def add_group(self, combine, target=None):
        """Add an empty operator group, last (or in ``target``), selected."""
        self.add_menu_open = False
        return self._add_entry(Group(combine=combine), target)

    def remove_block(self, index):
        if index == self.block_list.selected:
            self._box_closed()
        self.block_list.remove(index)
        self._blocks_changed()

    def select_block(self, index, slot=()):
        """Select row ``index`` (or a slot in it); the same entry again unselects."""
        path = None if index is None else (index, *slot)
        if path is not None and path == self.block_list.selected_path:
            index, slot = None, ()
        if (index, slot) != (self.block_list.selected, self.block_list.selected_slot) \
                or self.add_menu_open:
            self._box_closed()
        self.block_list.select(index, slot)
        self.add_menu_open = False

    def _light_builder_tabs(self):
        for mode, tab in zip(EDITOR_MODES, self.builder_tabs):
            tab.style = "primary" if mode == self.editor_mode else "plain"

    def set_editor_mode(self, mode):
        """Show the Text or the Blocks tab and remember it for the next level."""
        if mode not in EDITOR_MODES or not self.builder_tabs_shown:
            return
        self.editor_mode = mode
        self.block_drag = self.block_drop = None     # a drag does not survive the tab
        self._light_builder_tabs()
        self.editor.close_completions()
        preferences = getattr(self.manager, "preferences", None) if self.persist_editor_mode else None
        if preferences is not None and preferences.editor_mode != mode:
            preferences.editor_mode = mode
            preferences.save()
        self._update_cursor()

    # --- input -----------------------------------------------------------------------------
    def _builder_handle_event(self, event):
        """The tabs (in setup and in flight), then the Blocks tab; True when the event was theirs."""
        if not self.builder_tabs_shown:
            return False
        for mode, tab in zip(EDITOR_MODES, self.builder_tabs):
            if tab.handle_event(event) == "click":
                self.audio.play("click")
                self.set_editor_mode(mode)
                return True
        if not self.builder_active:
            self.add_menu_open = False
            self._box_drag = None
            self.block_drag = self.block_drop = None
            return False
        if self.builder_state == DETACHED:
            self.add_menu_open = False
            self._place_add_button()
            if self.reuse_button.handle_event(event) == "click":
                self.audio.play("click")
                self.use_blocks_again()
                return True
            return False
        return self._blocks_tab_event(event)

    def use_blocks_again(self):
        """Write the blocks' formulas over the hand-edited ones (one undo step)."""
        self.editor.set_lines(list(self.block_list.formulas()))

    # --- Replace / Cancel: adding a block over a typed formula ------------------------------
    def confirm_rect(self):
        rect = pygame.Rect(0, 0, px(CONFIRM_W), px(CONFIRM_H))
        rect.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        return rect

    def _ask_replace(self):
        card = self.confirm_rect()
        bw, bh = px(CONFIRM_BUTTON[0]), px(CONFIRM_BUTTON[1])
        y = card.bottom - px(CONFIRM_PAD) - bh
        gap = px(12)
        self.builder_confirm = {
            "cancel": Button((card.centerx - gap // 2 - bw, y, bw, bh), "Cancel", style="plain",
                             font_size=16),
            "replace": Button((card.centerx + gap // 2, y, bw, bh), "Replace", style="danger",
                              font_size=16),
        }

    def _builder_confirm_event(self, event):
        """The Replace / Cancel dialog owns every event while it is up; True then."""
        if self.builder_confirm is None:
            return False
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.audio.play("click")
            self.builder_confirm = None
            return True
        for action, button in self.builder_confirm.items():
            if button.handle_event(event) == "click":
                self.audio.play("click")
                self.builder_confirm = None
                if action == "replace":
                    self._open_add_menu()   # the block picked there replaces the typed formula
                return True
        return True

    def builder_overlay_at(self, pos):
        """True when ``pos`` is on a box floating on the map (the add menu, the block editor)."""
        if not self.builder_active or self.builder_state == DETACHED:
            return False
        if self.add_menu_open and self.add_menu_rect().collidepoint(pos):
            return True
        box = self.block_editor_rect()
        return box is not None and not self.add_menu_open and box.collidepoint(pos)

    def _blocks_tab_event(self, event):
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
            if (event.type == pygame.MOUSEMOTION
                    and not getattr(event, "buttons", (1, 0, 0))[0]):
                self._end_builder_gesture()     # a lost release: never follow it
            if editor.handle_event(event):
                if self._drag_before is not None and editor._dragging is None:
                    self._end_slider_drag()
                return True
            if down and box.collidepoint(event.pos):
                return True                 # a click on the box is the box's
        self._place_add_button()
        result = self.add_button.handle_event(event)
        if result == "click":
            self.audio.play("click")
            if self.builder_state == TYPED:
                self._ask_replace()         # never lose a typed formula to one stray click
            else:
                self._open_add_menu()
            return True
        if result == "disabled":
            self.audio.play("error")
            return True
        if down:
            group_index = self._group_op_at(event.pos)
            if group_index is not None:
                self.audio.play("click")
                self.cycle_group_combine(group_index)
                return True
            slot = self._slot_at(event.pos)
            if slot is not None:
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
                if handle is not None and handle.collidepoint(event.pos):
                    self.audio.play("click")
                    self.select_block(k)
                    self._start_block_drag((k,), event.pos)
                    return True
                chip = self.block_op_rect(k)
                if chip is not None and chip.collidepoint(event.pos):
                    self.audio.play("click")
                    self.cycle_block_operator(k)
                    return True
                if self.block_remove_rect(k).collidepoint(event.pos):
                    self.audio.play("click")
                    self.remove_block(k)
                    return True
                if self.block_row_rect(k).collidepoint(event.pos):
                    self.audio.play("click")
                    self.select_block(k)
                    self._start_block_drag((k,), event.pos)
                    return True
        return False

    def _add_to_slot(self, keys):
        """The floating editor asked for an add below the selected entry."""
        root = self.block_list.selected_path
        if root is not None:
            self._open_add_menu((*root, *keys))

    def _open_add_menu(self, target=None):
        self._box_closed()
        if target is None:
            self.block_list.select(None)
        self.add_target = target
        self.block_menu.scroll = 0       # the menu starts at the top, every time
        self.add_menu_open = True

    def _editor_takes_input(self):
        """The Text tab's editor gets keys and clicks only while it is shown."""
        return not self.on_blocks_tab

    # --- a Hint answer ----------------------------------------------------------------------
    def _apply_hint_answer(self, answer):
        """Apply a Hint answer: its blocks on the Blocks tab, its formulas on the Text tab.

        On the Blocks tab the answer's blocks (hints.toml) replace the list and
        compose() writes their formulas (one undo step), so the player sees
        which blocks make the answer and can go on with the sliders; the text
        may read differently from the Hint's (-(x - 6) for 6 - x) with the same
        force. An answer without blocks falls back to the Text tab's way and
        shows the Text tab. Paying for and confirming the answer happen
        before, the same on both tabs.
        """
        self._apply_answer(answer.fx, answer.fy, answer.blocks)

    def _apply_answer(self, fx, fy, blocks):
        """Apply an answer given as formulas and blocks (see _apply_hint_answer).

        On the Blocks tab with blocks: the blocks replace the list and their
        formulas are composed (one undo step). Otherwise the formulas are
        loaded, and the Blocks tab switches to the Text tab.
        """
        if self.on_blocks_tab and blocks:
            self.add_menu_open = False
            self.block_list.load(blocks)
            self._blocks_changed()
            return
        self._load_formulas(fx, fy)
        if self.on_blocks_tab:
            self.set_editor_mode("text")

    # --- guides on the map --------------------------------------------------------------------
    def builder_guide_groups(self):
        """(blocks, alpha) of the Blocks tab's guides on the map.

        Only on the Blocks tab while setting up and while the blocks match the
        formulas: the selected block at full strength over the others, drawn
        faint; with nothing selected every block at full strength.
        """
        if not (self.builder_active and self.builder_state == SYNCED):
            return []
        from .block_guides_draw import FAINT_ALPHA

        def flatten(entry):
            if isinstance(entry, Block):
                return [entry]
            if isinstance(entry, Group):
                return flatten(entry.left) + flatten(entry.right)
            return []               # a saved function has no guides

        blocks = [b for entry in self.block_list.blocks for b in flatten(entry)]
        if not blocks:
            return []
        block = self.block_list.selected_block
        if not isinstance(block, Block):         # nothing selected, or a function/group
            return [(tuple(blocks), 255)]
        others = [entry for entry in blocks if entry is not block]
        return ([(others, FAINT_ALPHA)] if others else []) + [((block,), 255)]

    # --- drawing ---------------------------------------------------------------------------
    def _draw_editor_panel(self, surface):
        """The editor (Text tab) or the Builder (Blocks tab), with the tabs on the title bar."""
        if not self.on_blocks_tab:
            self.editor.draw(surface)
            self._draw_telemetry(surface, self.editor.footer_body)
        else:
            area = self.builder_rect
            panel = area.union(self.editor.header_rect)
            pygame.draw.rect(surface, config.EDITOR_BG, panel)
            self.editor._draw_header(surface, False)
            self._draw_builder(surface, area)
            pygame.draw.rect(surface, config.EDITOR_BORDER, panel, max(1, px(1)))
        if self.builder_tabs_shown:
            header = self.editor.header_rect
            cover = pygame.Rect(header.x + px(1), header.y + px(2),
                                self.builder_tabs[-1].rect.right - header.x + px(4), header.h - px(3))
            pygame.draw.rect(surface, config.EDITOR_TABBAR, cover)
            for tab in self.builder_tabs:
                tab.draw(surface)

    def _draw_handle(self, surface, rect, active):
        """A Group's drag grip: two columns of three dots."""
        color = config.TEXT_DIM if active else config.TEXT_FAINT
        radius = max(1, px(1))
        for dx in (rect.centerx - px(3), rect.centerx + px(3)):
            for dy in (-px(5), 0, px(5)):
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
                                rect.w - px(10) - px(SLOT_REMOVE_W), SLOT_SIZE)
                draw_text(surface, verbatim(text), (rect.x + px(5), rect.centery), SLOT_SIZE,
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
                    y = self._list_top()
                left = self.builder_rect.x + px(INSET)
                pygame.draw.line(surface, config.ACCENT, (left, y),
                                 (self.builder_rect.right - px(INSET), y), max(2, px(2)))
        text = fit_text(verbatim(describe_entry(drag["entry"])), px(200), ROW_SIZE)
        width = get_font(ROW_SIZE).size(text)[0] + px(20)
        rect = pygame.Rect(0, 0, width, px(ROW_H))
        rect.x = min(max(drag["pos"][0] + px(12), 0), config.WINDOW_W - width)
        rect.y = min(max(drag["pos"][1] - px(ROW_H) // 2, 0), config.WINDOW_H - px(ROW_H))
        pygame.draw.rect(surface, config.EDITOR_BG, rect, border_radius=px(4))
        pygame.draw.rect(surface, config.ACCENT, rect, max(1, px(1)), border_radius=px(4))
        draw_text(surface, verbatim(text), (rect.x + px(10), rect.centery), ROW_SIZE,
                  config.TEXT, anchor="midleft")

    def _draw_builder(self, surface, area):
        """The Blocks tab in the left panel: the blocks list, + Add block, the formulas."""
        active = self.blocks_editable
        selected = self.block_list.selected
        state = self.builder_state
        y = area.y + px(INSET)
        for line in self.builder_message_lines():
            draw_text(surface, line, (area.x + px(INSET), y + px(MESSAGE_H) // 2), MESSAGE_SIZE,
                      config.WARNING, anchor="midleft", translate=False)
            y += px(MESSAGE_H)
        for k, entry in enumerate(self.block_list.blocks):
            row = self.block_row_rect(k)
            if k == selected and active and not self.block_list.selected_slot:
                pygame.draw.rect(surface, config.EDITOR_LINE_HL, row, border_radius=px(4))
                pygame.draw.rect(surface, config.ACCENT, row, max(1, px(1)), border_radius=px(4))
            color = config.TEXT if active else config.TEXT_FAINT
            x, width = row.x + px(8), row.w - px(REMOVE_W + 12)
            handle = self.block_handle_rect(k)
            if handle is not None:
                self._draw_handle(surface, handle, active)
            chip = self.block_op_rect(k)
            if chip is not None:
                pygame.draw.rect(surface, config.BUTTON_PLAIN, chip, border_radius=px(4))
                draw_text(surface, entry.op, chip.center, OP_SIZE,
                          config.ACCENT if active else config.TEXT_FAINT, kind="bold",
                          anchor="center", translate=False)
                x, width = chip.right + px(6), width - chip.w - px(6)
            if isinstance(entry, Group):
                self._draw_group_row(surface, k, active)
            else:
                text = fit_text(verbatim(describe_entry(entry)), width, ROW_SIZE)
                draw_text(surface, verbatim(text), (x, row.centery), ROW_SIZE, color,
                          anchor="midleft")
            _draw_cross(surface, self.block_remove_rect(k).center,
                        config.TEXT_DIM if active else config.TEXT_FAINT, half=4)
        self._draw_block_drag(surface)
        self._place_add_button()
        if state == DETACHED:
            self.reuse_button.draw(surface)
        else:
            self.add_button.draw(surface)
        if state in (SYNCED, EMPTY):
            self._draw_builder_formulas(surface, area)

    def _draw_builder_formulas(self, surface, area):
        """Fx = ..., Fy = ...: what the blocks write into the editor, read only."""
        y = self.formula_top()
        x, width = area.x + px(INSET), area.w - 2 * px(INSET)
        pygame.draw.line(surface, config.EDITOR_BORDER, (area.x, y - px(SECTION_GAP) // 2),
                         (area.right - 1, y - px(SECTION_GAP) // 2), max(1, px(1)))
        for name, text in zip(("Fx", "Fy"), self.block_list.formulas()):
            line = fit_text(verbatim(f"{name} = {text}"), width, FORMULA_SIZE, kind="mono")
            draw_text(surface, verbatim(line), (x, y + px(FORMULA_H) // 2), FORMULA_SIZE,
                      config.SYN_VARIABLE, kind="mono", anchor="midleft")
            y += px(FORMULA_H)

    def _draw_builder_overlays(self, surface):
        """The boxes floating on the map: the add menu or the selected block's editor (dim when
        the formula was edited by hand)."""
        if self.builder_active and self.add_menu_open:
            self._draw_add_menu(surface)
        elif self.builder_active:
            editor = self._sync_block_editor()
            if editor is not None:
                editor.enabled = self.blocks_editable
                box = editor.box
                title = getattr(editor, "title", None) or describe_entry(editor.block)
                self._draw_float_box(surface, box, verbatim(title),
                                     back=len(self.block_list.selected_path or ()) > 1)
                editor.draw(surface)

    def _draw_builder_confirm(self, surface):
        """The Replace / Cancel dialog over the whole screen."""
        if self.builder_confirm is None:
            return
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = self.confirm_rect()
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
        pygame.draw.rect(surface, config.WARNING, card, width=max(1, px(1)), border_radius=px(6))
        x, y = card.x + px(CONFIRM_PAD), card.y + px(CONFIRM_PAD)
        draw_text(surface, CONFIRM_TITLE, (x, y), 22, config.WARNING, kind="bold")
        y += px(40)
        for line in wrap_text(TYPED_TEXT, 16, card.w - 2 * px(CONFIRM_PAD)):
            draw_text(surface, line, (x, y), 16, config.TEXT, translate=False)
            y += px(22)
        for button in self.builder_confirm.values():
            button.draw(surface)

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


__all__ = ["GameBuilderMixin", "TAB_LABELS", "ROW_H"]
