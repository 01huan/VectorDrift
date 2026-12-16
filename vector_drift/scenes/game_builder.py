"""The game editor's Text / Blocks tabs: the block Builder on the game screen.

On fixed, daily and random levels (never custom or community levels, LAN
Match, the tutorial or the lessons) the editor's title bar holds two tabs:
Text, the Fx / Fy editor as always, and Blocks, the Builder. The tab the
player picks is saved (preferences.editor_mode) and used on the next level.
config.BUILDER_TAB hides the tabs until the whole Builder works.

The formulas in the editor stay the only truth. The Builder writes
compose(blocks) into the editor; launch, preview, PROBLEMS, replays and
records never know it exists.

The Blocks tab, under the title bar:

  blocks list   one row per block, its describe() line and a remove cross;
                a click selects the row (lit), a click on the lit row
                unselects it
  + Add block   opens a menu of the five blocks (name and summary from
                field_blocks.toml); the one picked is added last with its
                defaults and selected. Dim at MAX_BLOCKS (4).
  formulas      Fx = ..., Fy = ..., read only, at the bottom: what the
                blocks write into the editor at every change ("0" and "0"
                with no blocks), as one undo step; a slider drag is one
                step, recorded when it is let go

The selected block's editor (block_editor.BlockEditor: every parameter and
option) floats on the map's left edge beside its row, wider than the left
panel so the sliders have room; so does the add menu beside its button.
Neither is shown in flight.

In flight the formulas are locked on both tabs as usual; the tabs still
switch, to look.
"""

import pygame

from .. import config
from ..builder import BlockList
from ..config import px
from ..field_blocks import BLOCK_IDS, BLOCK_OPTIONS, BLOCK_PARAMS, block_spec, describe
from ..i18n import verbatim
from ..preferences import EDITOR_MODES
from ..ui import Button, draw_text, fit_text
from .block_editor import BlockEditor
from .game_layout import FLIGHT, LEGEND_LABEL_Y, SETUP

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
ADD_H = 28
ADD_SIZE = 14
FORMULA_H = 20
FORMULA_SIZE = 13
SECTION_GAP = 8

# Floating on the map: the selected block's editor and the add menu
FLOAT_X = 12                        # from the panel's right edge
FLOAT_W = 360
FLOAT_PAD = 12
FLOAT_TITLE_H = 30
FLOAT_TITLE_SIZE = 14
CLOSE_W = 22                        # the close cross in a floating box's corner
MENU_ITEM_H = 46
MENU_NAME_SIZE = 15
MENU_SUMMARY_SIZE = 13
EDGE = 8                            # floating boxes keep this far from the window edges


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

    def _init_builder(self):
        self.builder_tabs_shown = bool(config.BUILDER_TAB and self.offers_builder
                                       and self._level_kind() in ("campaign", "daily", "random"))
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
        self.block_list = BlockList.from_dicts(getattr(self.session, "blocks", None))
        self.add_button = Button((0, 0, 0, px(ADD_H)), "+ Add block", style="plain", font_size=ADD_SIZE)
        self.add_menu_open = False
        self.block_editor = None        # BlockEditor of the selected block, or None
        self._block_editor_key = None   # (index, block) it was made for
        self._drag_before = None        # the editor's lines when a slider drag began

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

    # --- the Blocks tab's layout -------------------------------------------------------------
    def _list_top(self):
        return self.builder_rect.y + px(INSET)

    def block_row_rect(self, index):
        area = self.builder_rect
        return pygame.Rect(area.x + px(INSET), self._list_top() + index * px(ROW_H),
                           area.w - 2 * px(INSET), px(ROW_H))

    def block_remove_rect(self, index):
        row = self.block_row_rect(index)
        return pygame.Rect(row.right - px(REMOVE_W), row.y, px(REMOVE_W), row.h)

    def _place_add_button(self):
        area = self.builder_rect
        top = self._list_top() + len(self.block_list.blocks) * px(ROW_H) + px(6)
        self.add_button.rect = pygame.Rect(area.x + px(INSET), top, area.w - 2 * px(INSET), px(ADD_H))
        self.add_button.enabled = self.block_list.can_add and self.builder_active

    def formula_top(self):
        return self.builder_rect.bottom - px(INSET) - 2 * px(FORMULA_H)

    def _float_rect(self, anchor_y, height):
        """A box on the map's left edge at ``anchor_y``, kept inside the window."""
        top = min(max(anchor_y, px(EDGE)), config.WINDOW_H - height - px(EDGE))
        return pygame.Rect(config.PANEL_W + px(FLOAT_X), top, px(FLOAT_W), height)

    def add_menu_rect(self):
        self._place_add_button()
        height = px(FLOAT_TITLE_H) + len(BLOCK_IDS) * px(MENU_ITEM_H) + px(FLOAT_PAD) // 2
        return self._float_rect(self.add_button.rect.y - px(FLOAT_TITLE_H), height)

    def add_menu_item_rect(self, index):
        box = self.add_menu_rect()
        return pygame.Rect(box.x + px(4), box.y + px(FLOAT_TITLE_H) + index * px(MENU_ITEM_H),
                           box.w - px(8), px(MENU_ITEM_H))

    def _close_rect(self, box):
        return pygame.Rect(box.right - px(CLOSE_W + 6), box.y + px(4), px(CLOSE_W), px(CLOSE_W))

    def block_editor_rect(self):
        """The floating box of the selected block's editor (None when nothing is selected)."""
        editor = self._sync_block_editor()
        if editor is None:
            return None
        return editor.box

    # --- the selected block's editor ---------------------------------------------------------
    def _sync_block_editor(self):
        """The BlockEditor of the selected block, made again when the selection changes."""
        index = self.block_list.selected
        if index is None:
            self.block_editor = self._block_editor_key = None
            return None
        block = self.block_list.blocks[index]
        if self._block_editor_key == (index, block) and self.block_editor is not None:
            return self.block_editor
        names = list(BLOCK_OPTIONS[block.kind]) + list(BLOCK_PARAMS[block.kind])
        rows_h = len(names) * px(34)
        height = px(FLOAT_TITLE_H) + rows_h + px(FLOAT_PAD)
        box = self._float_rect(self.block_row_rect(index).y - px(FLOAT_PAD), height)
        area = pygame.Rect(box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H),
                           box.w - 2 * px(FLOAT_PAD), rows_h)
        editor = BlockEditor(block, names, area, on_change=self._block_edited)
        editor.box = box
        self.block_editor, self._block_editor_key = editor, (index, block)
        return editor

    def _block_edited(self, block):
        """A slider or toggle of the floating editor changed the selected block."""
        index = self.block_list.selected
        if index is None:
            return
        self.block_list.replace(index, block)
        self._block_editor_key = (index, block)     # same editor: keep the drag going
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

    def add_block(self, kind):
        """Add a ``kind`` block with its defaults, last, selected; False when the list is full."""
        self.add_menu_open = False
        if not self.block_list.add(kind):
            return False
        self._blocks_changed()
        return True

    def remove_block(self, index):
        self.block_list.remove(index)
        self._blocks_changed()

    def select_block(self, index):
        """Select row ``index``; the lit row again (or None) unselects."""
        if index is not None and index == self.block_list.selected:
            index = None
        self.block_list.select(index)
        self.add_menu_open = False

    def _light_builder_tabs(self):
        for mode, tab in zip(EDITOR_MODES, self.builder_tabs):
            tab.style = "primary" if mode == self.editor_mode else "plain"

    def set_editor_mode(self, mode):
        """Show the Text or the Blocks tab and remember it for the next level."""
        if mode not in EDITOR_MODES or not self.builder_tabs_shown:
            return
        self.editor_mode = mode
        self._light_builder_tabs()
        self.editor.close_completions()
        preferences = getattr(self.manager, "preferences", None)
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
            return False
        return self._blocks_tab_event(event)

    def builder_overlay_at(self, pos):
        """True when ``pos`` is on a box floating on the map (the add menu, the block editor)."""
        if not self.builder_active:
            return False
        if self.add_menu_open and self.add_menu_rect().collidepoint(pos):
            return True
        box = self.block_editor_rect()
        return box is not None and not self.add_menu_open and box.collidepoint(pos)

    def _blocks_tab_event(self, event):
        down = event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
        if self.add_menu_open:
            if down:
                self.add_menu_open = False
                for k, kind in enumerate(BLOCK_IDS):
                    if self.add_menu_item_rect(k).collidepoint(event.pos):
                        self.audio.play("click")
                        self.add_block(kind)
                        return True
                # A click anywhere else only closes the menu.
                return True
            return event.type in (pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL) and \
                self.add_menu_rect().collidepoint(event.pos if hasattr(event, "pos") else (-1, -1))
        editor = self._sync_block_editor()
        if editor is not None:
            box = editor.box
            if down and self._close_rect(box).collidepoint(event.pos):
                self.audio.play("click")
                self.select_block(None)
                return True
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
            self._open_add_menu()
            return True
        if result == "disabled":
            self.audio.play("error")
            return True
        if down:
            for k in range(len(self.block_list.blocks)):
                if self.block_remove_rect(k).collidepoint(event.pos):
                    self.audio.play("click")
                    self.remove_block(k)
                    return True
                if self.block_row_rect(k).collidepoint(event.pos):
                    self.audio.play("click")
                    self.select_block(k)
                    return True
        return False

    def _open_add_menu(self):
        self.block_list.select(None)
        self.add_menu_open = True

    def _editor_takes_input(self):
        """The Text tab's editor gets keys and clicks only while it is shown."""
        return not self.on_blocks_tab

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

    def _draw_builder(self, surface, area):
        """The Blocks tab in the left panel: the blocks list, + Add block, the formulas."""
        active = self.builder_active
        selected = self.block_list.selected
        for k, block in enumerate(self.block_list.blocks):
            row = self.block_row_rect(k)
            if k == selected and active:
                pygame.draw.rect(surface, config.EDITOR_LINE_HL, row, border_radius=px(4))
                pygame.draw.rect(surface, config.ACCENT, row, max(1, px(1)), border_radius=px(4))
            color = config.TEXT if active else config.TEXT_FAINT
            text = fit_text(verbatim(describe(block)), row.w - px(REMOVE_W + 12), ROW_SIZE)
            draw_text(surface, verbatim(text), (row.x + px(8), row.centery), ROW_SIZE, color,
                      anchor="midleft")
            _draw_cross(surface, self.block_remove_rect(k).center,
                        config.TEXT_DIM if active else config.TEXT_FAINT, half=4)
        self._place_add_button()
        self.add_button.draw(surface)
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
        """The boxes floating on the map: the add menu or the selected block's editor."""
        if not self.builder_active:
            return
        if self.add_menu_open:
            self._draw_add_menu(surface)
            return
        editor = self._sync_block_editor()
        if editor is None:
            return
        box = editor.box
        self._draw_float_box(surface, box, verbatim(describe(editor.block)))
        editor.draw(surface)

    def _draw_float_box(self, surface, box, title):
        pygame.draw.rect(surface, config.EDITOR_BG, box, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT, box, max(1, px(1)), border_radius=px(6))
        close = self._close_rect(box)
        title = fit_text(title, close.x - box.x - px(FLOAT_PAD + 4), FLOAT_TITLE_SIZE)
        draw_text(surface, verbatim(title),
                  (box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H) // 2), FLOAT_TITLE_SIZE,
                  config.TEXT, kind="bold", anchor="midleft")
        _draw_cross(surface, close.center, config.TEXT_DIM)

    def _draw_add_menu(self, surface):
        box = self.add_menu_rect()
        pygame.draw.rect(surface, config.EDITOR_BG, box, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT, box, max(1, px(1)), border_radius=px(6))
        draw_text(surface, "+ Add block", (box.x + px(FLOAT_PAD), box.y + px(FLOAT_TITLE_H) // 2),
                  FLOAT_TITLE_SIZE, config.TEXT, kind="bold", anchor="midleft")
        mouse = getattr(self, "_mouse_pos", (-1, -1))
        for k, kind in enumerate(BLOCK_IDS):
            item = self.add_menu_item_rect(k)
            if item.collidepoint(mouse):
                pygame.draw.rect(surface, config.EDITOR_LINE_HL, item, border_radius=px(4))
            spec = block_spec(kind)
            draw_text(surface, spec.name, (item.x + px(8), item.y + px(14)), MENU_NAME_SIZE,
                      config.ACCENT, kind="bold", anchor="midleft")
            summary = fit_text(spec.summary, item.w - px(16), MENU_SUMMARY_SIZE)
            draw_text(surface, summary, (item.x + px(8), item.y + px(33)), MENU_SUMMARY_SIZE,
                      config.TEXT_DIM, anchor="midleft")


__all__ = ["GameBuilderMixin", "TAB_LABELS", "ROW_H"]
