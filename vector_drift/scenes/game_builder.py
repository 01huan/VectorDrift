"""The game editor's Text / Blocks tabs: the block Builder on the game screen.

On fixed, daily and random levels (never custom or community levels, LAN
Match, the tutorial or the lessons) the editor's title bar holds two tabs:
Text, the Fx / Fy editor as always, and Blocks, the Builder. The tab the
player picks is saved (preferences.editor_mode) and used on the next level.
config.BUILDER_TAB hides the tabs until the whole Builder works.

The formulas in the editor stay the only truth. The Builder writes
compose(blocks) into the editor; launch, preview, PROBLEMS, replays and
records never know it exists.

In flight the formulas are locked on both tabs as usual; the tabs still
switch, to look.
"""

import pygame

from .. import config
from ..config import px
from ..preferences import EDITOR_MODES
from ..ui import Button

TAB_W = (64, 76)                    # logical px of the Text and Blocks tabs
TAB_H = 22
TAB_GAP = 4
TAB_SIZE = 13
TAB_LABELS = ("Text", "Blocks")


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

    @property
    def on_blocks_tab(self):
        return getattr(self, "builder_tabs_shown", False) and self.editor_mode == "blocks"

    @property
    def builder_rect(self):
        """Where the Blocks tab draws: the editor's place under its title bar, down to the legend."""
        header = self.editor.header_rect
        from .game_layout import LEGEND_LABEL_Y
        bottom = px(LEGEND_LABEL_Y) - px(14)
        return pygame.Rect(header.x, header.bottom, header.w, bottom - header.bottom)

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
        """The tabs first (in setup and in flight); True when the event was theirs."""
        if not self.builder_tabs_shown:
            return False
        for mode, tab in zip(EDITOR_MODES, self.builder_tabs):
            if tab.handle_event(event) == "click":
                self.audio.play("click")
                self.set_editor_mode(mode)
                return True
        return False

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
        """The Blocks tab's content (the blocks list, the add menu, the block editor)."""


__all__ = ["GameBuilderMixin", "TAB_LABELS"]
