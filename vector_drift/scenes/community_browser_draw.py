"""Community browser drawing: the toolbar, tabs, empty state, card frame and
buttons, and the page.
"""

from __future__ import annotations

import pygame

from ..desktop import canvas_mouse_position
from .. import config
from ..config import px
from ..i18n import translate
from ..ui import draw_text
from .community_layout import (_CARDS_Y, _FILTER_SUMMARY_X, _FILTER_Y, _NAME_CAPTION_X,
                               _NAME_INPUT_X, _TOOLBAR_Y, _UPLOADER_INPUT_X)


class CommunityDrawMixin:
    """CommunityBrowserScene methods: see the module docstring."""

    def _draw_toolbar(self, surface):
        """The search bar: two searches, the sort order and the filters."""
        label_color = config.TEXT_DIM
        # Captions are anchored to the field's left edge, not to a fixed x:
        # a longer translation must never run under the field.
        draw_text(surface, "Name", (px(_NAME_INPUT_X) - px(8), px(_TOOLBAR_Y + 15)), 13,
                  label_color, anchor="midright")
        self.name_input.draw(surface)
        draw_text(surface, "By", (px(_UPLOADER_INPUT_X) - px(8), px(_TOOLBAR_Y + 15)), 13,
                  label_color, anchor="midright")
        self.uploader_input.draw(surface)
        self.sort_menu.draw(surface)
        self.sort_dir_button.label = "↓" if self.descending else "↑"
        self.sort_dir_button.draw(surface)
        self.reset_button.draw(surface)
        self._draw_extra_toolbar(surface)

        draw_text(surface, self._filter_caption(), (px(_NAME_CAPTION_X), px(_FILTER_Y + 14)), 13,
                  label_color, anchor="midleft")
        self._draw_extra_filters(surface)

        total = len(self.levels)
        shown = len(self._filtered)
        pages = self.page_count()
        if total:
            summary = f"{shown} of {total} {self.content_label} · page {self.page + 1}/{pages}"
        else:
            summary = f"no {self.content_label}"
        if shown and (self.name_input.text or self.uploader_input.text):
            # Translate the parts: the composed line is not itself a catalog
            # key, and appending English made the page suffix swallow it.
            summary = translate(summary) + translate(" · closest match first")
            draw_text(surface, summary, (px(_FILTER_SUMMARY_X), px(_FILTER_Y + 14)), 13,
                      config.TEXT, anchor="midleft", translate=False)
        else:
            draw_text(surface, summary, (px(_FILTER_SUMMARY_X), px(_FILTER_Y + 14)), 13,
                      config.TEXT, anchor="midleft")

    def _filter_caption(self) -> str:
        return "At least"

    def _draw_extra_toolbar(self, surface) -> None:
        """Hook: draw the extra control on the toolbar row."""

    def _draw_extra_filters(self, surface) -> None:
        """Hook: draw the extra control(s) on the filter row."""

    def _draw_tabs(self, surface):
        for kind in ("levels", "functions"):
            button = self._tab_button(kind)
            button.style = "primary" if kind == self.kind else "plain"
            button.draw(surface)

    def _draw_empty_state(self, surface):
        if self.busy or self.levels:
            return
        if self.name_input.text or self.uploader_input.text:
            text = "Nothing matches — try a different search."
        else:
            text = self._empty_text()
        draw_text(surface, text, (config.WINDOW_W // 2, px(_CARDS_Y + 150)), 16,
                  config.TEXT_DIM, anchor="center")

    def _draw_card(self, surface, row, info, rect, del_rect=None, manage_rect=None,
                   fav_rect=None, import_rect=None, stars=None):
        """Hook: draw one card's contents."""
        raise NotImplementedError

    def _draw_card_frame(self, surface, rect):
        pygame.draw.rect(surface, config.PANEL_BG, rect, border_radius=px(6))
        pygame.draw.rect(surface, config.PANEL_EDGE, rect, width=max(1, px(1)), border_radius=px(6))

    def _draw_favorite_button(self, surface, fav_rect, active) -> None:
        """The heart toggle: filled and bright when this player favorited the row."""
        if fav_rect is None:
            return
        hover = fav_rect.collidepoint(canvas_mouse_position(self.manager))
        if active:
            bg = (224, 90, 126) if hover else (206, 72, 110)
            heart_color = (255, 255, 255)
        else:
            bg = config.BUTTON_PLAIN_HOVER if hover else config.BUTTON_PLAIN
            heart_color = config.TEXT_FAINT if not hover else config.TEXT_DIM
        pygame.draw.rect(surface, bg, fav_rect, border_radius=px(3))
        from ..ui_icons import icon_surface
        heart = icon_surface("heart", min(fav_rect.w, fav_rect.h) - px(3), heart_color)
        surface.blit(heart, heart.get_rect(center=fav_rect.center))

    def _draw_import_button(self, surface, rect) -> None:
        """The ↓ (import) button, shared by every content type that offers one."""
        if rect is None:
            return
        hover = rect.collidepoint(canvas_mouse_position(self.manager))
        bg = (44, 134, 156) if hover else (34, 110, 130)
        pygame.draw.rect(surface, bg, rect, border_radius=px(3))
        draw_text(surface, "↓", rect.center, 15, (255, 255, 255),
                  kind="bold", anchor="center")

    def _draw_owner_buttons(self, surface, row, del_rect, manage_rect):
        """The delete / edit buttons shared by both kinds."""
        if manage_rect is not None and self._is_owner(row):
            hover = manage_rect.collidepoint(canvas_mouse_position(self.manager))
            bg = config.BUTTON_PRIMARY_HOVER if hover else config.BUTTON_PRIMARY
            pygame.draw.rect(surface, bg, manage_rect, border_radius=px(3))
            from ..ui_icons import icon_surface
            icon = icon_surface("pencil", min(manage_rect.w, manage_rect.h) - px(2), (255, 255, 255))
            surface.blit(icon, icon.get_rect(center=manage_rect.center))
        if del_rect is not None and self._is_owner(row):
            hover = del_rect.collidepoint(canvas_mouse_position(self.manager))
            bg = config.DANGER if hover else (140, 60, 70)
            pygame.draw.rect(surface, bg, del_rect, border_radius=px(3))
            draw_text(surface, "×", del_rect.center, 16, (255, 255, 255),
                      kind="bold", anchor="center")

    def draw(self, surface):
        surface.fill(config.BG)
        self.back_button.draw(surface)
        self.refresh_button.draw(surface)
        # Rebuild before the paging buttons are drawn: their enabled state
        # belongs to the result that is about to be shown.
        if self._dirty:
            self._rebuild()
            self._dirty = False
        self.prev_page_button.draw(surface)
        self.next_page_button.draw(surface)
        draw_text(surface, "Community", (px(36), px(22)), 26, config.TEXT,
                  kind="bold", anchor="midleft")
        draw_text(surface, self._tab_caption(), (px(36), px(22 + 26)), 13,
                  config.TEXT_FAINT, anchor="midleft")
        self._draw_tabs(surface)
        self._draw_toolbar(surface)
        self._draw_empty_state(surface)
        for index, (row, rect) in enumerate(self.cards):
            info = self._page_entries[index][1] if index < len(self._page_entries) else None
            if info is None:
                continue
            del_rect = self.delete_rects[index] if index < len(self.delete_rects) else None
            manage_rect = self.manage_rects[index] if index < len(self.manage_rects) else None
            fav_rect = self.favorite_rects[index] if index < len(self.favorite_rects) else None
            import_rect = self.import_rects[index] if index < len(self.import_rects) else None
            stars = self.star_rects[index] if index < len(self.star_rects) else None
            self._draw_card(surface, row, info, rect, del_rect, manage_rect, fav_rect,
                            import_rect=import_rect, stars=stars)
        if self.busy:
            draw_text(surface, self.status or "Loading...", (config.WINDOW_W // 2, config.WINDOW_H - px(60)),
                      15, config.WARNING, anchor="center")
        elif self.status:
            draw_text(surface, self.status, (config.WINDOW_W // 2, config.WINDOW_H - px(60)),
                      15, config.SUCCESS, anchor="center")
        # The open sort menu sits above everything else.
        self.sort_menu.draw_overlay(surface)

    def _tab_caption(self) -> str:
        return "one place, every player's creations"
