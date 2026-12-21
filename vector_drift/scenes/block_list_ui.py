"""The Blocks-tab UI shared by the game editor and the Block Workshop.

Both ``GameBuilderMixin`` (the in-game editor) and ``LabBlocksMixin`` (the
Block Workshop) draw the same blocks list, add menu and floating editor
boxes; these methods live here once so the two scenes cannot drift apart.
What stays in each scene is what differs: the constants and cross drawing
its layout uses, and the scene-specific glue around the tab.
"""

import pygame

from .. import config
from ..config import px
from ..field_blocks import BLOCK_OPTIONS, BLOCK_PARAMS, Block, FunctionRef, Group
from . import block_menu
from .block_editor import FunctionEditor

BACK_W = 58                         # the Back button in a nested editor's title bar
CLOSE_W = 22                        # the close cross in a floating box's corner
DRAG_START = 4                      # logical px before a press becomes a drag
FLOAT_TITLE_H = 30                  # a floating box's title bar


class BlockListUIMixin:

    def block_slot_rect(self, index, side):
        """The slot ``side`` ("left"/"right") of Group row ``index`` (None otherwise)."""
        slots = self._group_slots(index)
        return None if slots is None or side not in ("left", "right") else slots[side]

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

    def _start_block_drag(self, source, pos):
        """A press on an entry: a click selects it, moving past DRAG_START drags it."""
        entry = self.block_list.at(source)
        if entry is None:
            return False
        self.block_drag = {"source": source, "entry": entry, "start": pos, "pos": pos,
                           "active": False}
        self.block_drop = None
        return True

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

    def _title_rect(self, box):
        """The part of a box's title bar that drags it (not its close cross)."""
        return pygame.Rect(box.x, box.y, self._close_rect(box).x - box.x, px(FLOAT_TITLE_H))

    def add_menu_rect(self):
        height = self.block_menu.height(self._menu_functions())
        return self._float_rect(height)

    def add_menu_item_rect(self, index):
        """The rect of visible menu row ``index`` (0 is the first shown)."""
        return self.block_menu.item_rect(self.add_menu_rect(), index, self._menu_functions())

    def _close_rect(self, box):
        return pygame.Rect(box.right - px(CLOSE_W + 6), box.y + px(4), px(CLOSE_W), px(CLOSE_W))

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

    def _rows_height(self, entry):
        """The rows height of the selected entry's editor (0: no editor)."""
        if isinstance(entry, Block):
            return (len(BLOCK_OPTIONS[entry.kind]) + len(BLOCK_PARAMS[entry.kind])) * px(34)
        if isinstance(entry, (FunctionRef, Group)):
            # Its variables (or slots), then the entries it is made of (a box to open layer by layer).
            return FunctionEditor.rows_height(entry)
        return 0

    def _end_slider_drag(self):
        """The slider was let go: the whole drag becomes one undo step of the editor."""
        before, self._drag_before = self._drag_before, None
        final = list(self.editor.lines)
        if before is None or before == final:
            return
        self.editor.lines = before          # put the text from before the drag back quietly ...
        self.editor.set_lines(final)        # ... so writing the result again records one step

    def add_block(self, kind, target=None):
        """Add a ``kind`` block with its defaults, last (or in ``target``), selected;
        False when the list is full or the editor could not hold the formulas."""
        self.add_menu_open = False
        return self._add_entry(Block(kind), target)

    def add_group(self, combine, target=None):
        """Add an empty operator group, last (or in ``target``), selected."""
        self.add_menu_open = False
        return self._add_entry(Group(combine=combine), target)

    def use_blocks_again(self):
        """Write the blocks' formulas over the hand-edited ones (one undo step)."""
        self.editor.set_lines(list(self.block_list.formulas()))

    def _add_to_slot(self, keys):
        """The floating editor asked for an add below the selected entry."""
        root = self.block_list.selected_path
        if root is not None:
            self._open_add_menu((*root, *keys))

    def _draw_add_menu(self, surface):
        block_menu.draw(surface, self.add_menu_rect(), self.block_menu,
                        self._menu_functions(), getattr(self, "_mouse_pos", (-1, -1)))
