"""Browse achievement categories, unlocks and progress from the main menu."""

import pygame

from .. import config
from ..achievements import (ACHIEVEMENTS, CATEGORIES, TIERS, counts, describe, display_name,
                            is_unlocked, thresholds, tier_met, tier_reached, value)
from ..config import px
from ..i18n import t
from ..level_pages import can_next, can_prev, clamp_page, levels_on_page, page_count, wheel_step
from ..ui import Button, draw_panel_box, draw_text, fit_text, wrap_text
from .achievement_ui import CATEGORY_COLORS, TIER_COLORS, draw_icon
from .base import Scene

CATEGORY_LABELS = ("Milestones", "Flight Skills", "Game Mechanics", "Community", "Mishaps")
SIDE, GAP = 40, 12
TOP, CARD_H, ROW_GAP = 164, 94, 8
COLUMNS, ROWS = 2, 5
PER_PAGE = COLUMNS * ROWS
ICON = 48
HIDDEN_NAME, HIDDEN_TEXT = "???", "Hidden achievement"
CARD_TEXT = (166, 178, 207)


def tier_status(session, achievement):
    """Return the current tier, goal, progress fraction and displayed value."""
    reached = tier_reached(session, achievement)
    goal = min(reached + 1, TIERS)
    current = value(session, achievement)
    limit = thresholds(achievement)[goal - 1]
    if reached == TIERS:
        fraction = 1.0
    elif achievement.lower_is_better:
        fraction = 1.0 if tier_met(achievement, current, limit) else 0.0
    else:
        fraction = min(1.0, (current or 0) / limit) if limit else 0.0
    if achievement.lower_is_better:
        number = "best —" if current is None else t("best {current:.2f} s", current=current)
    else:
        number = f"{min(current or 0, limit)} / {limit}"
    return reached, describe(achievement, goal), fraction, number


def _draw_progress(surface, bar, fraction, color):
    radius = bar.h // 2
    pygame.draw.rect(surface, config.PANEL_EDGE, bar, border_radius=radius)
    if fraction > 0:
        fill = bar.copy()
        fill.w = min(bar.w, max(bar.h, round(bar.w * fraction)))
        pygame.draw.rect(surface, color, fill, border_radius=radius)


class AchievementsScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.back_button = Button((px(SIDE), px(22), px(104), px(36)), "Back",
                                  style="plain", font_size=15)
        self.category = None
        self.page = 0
        self.entries = ACHIEVEMENTS
        self.last_wheel = None
        tabs = ((None, "All Achievements"), *zip(CATEGORIES, CATEGORY_LABELS))
        width = (config.WINDOW_W - 2 * px(SIDE) - (len(tabs) - 1) * px(GAP)) // len(tabs)
        self.category_buttons = [
            (category, Button((px(SIDE) + i * (width + px(GAP)), px(116), width, px(38)),
                              label, style="plain", font_size=15))
            for i, (category, label) in enumerate(tabs)
        ]
        cx = config.WINDOW_W // 2
        y = config.WINDOW_H - px(44)
        self.prev_button = Button((cx - px(192), y, px(124), px(32)), "Previous",
                                  style="plain", font_size=14)
        self.next_button = Button((cx + px(68), y, px(124), px(32)), "Next",
                                  style="plain", font_size=14)
        self._set_page(0)

    @property
    def page_count(self):
        return page_count(len(self.entries), PER_PAGE)

    def _set_page(self, page):
        self.page = clamp_page(page, self.page_count)
        self.prev_button.enabled = can_prev(self.page)
        self.next_button.enabled = can_next(self.page, self.page_count)

    def card_rect(self, index):
        width = (config.WINDOW_W - 2 * px(SIDE) - px(GAP)) // COLUMNS
        row, col = divmod(index, COLUMNS)
        return pygame.Rect(px(SIDE) + col * (width + px(GAP)), px(TOP) + row * (px(CARD_H) + px(ROW_GAP)),
                           width, px(CARD_H))

    def handle_event(self, event):
        if self.back_button.handle_event(event) == "click" or (
                event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE):
            self.audio.play("click")
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))
            return

        for category, button in self.category_buttons:
            if button.handle_event(event) == "click" and category != self.category:
                self.category = category
                self.entries = tuple(a for a in ACHIEVEMENTS if category is None or a.category == category)
                self.last_wheel = None
                self._set_page(0)
                self.audio.play("click")
                return

        if self.page_count == 1:
            return
        step = 0
        if self.prev_button.handle_event(event) == "click":
            step = -1
        if self.next_button.handle_event(event) == "click":
            step = 1
        if event.type == pygame.KEYDOWN:
            step = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1}.get(event.key, 0)
        if event.type == pygame.MOUSEWHEEL:
            step, self.last_wheel = wheel_step(event.y, self.manager.time, self.last_wheel)
        if step:
            previous = self.page
            self._set_page(self.page + step)
            if self.page != previous:
                self.audio.play("click")

    def draw(self, surface):
        surface.fill(config.BG)
        self.back_button.draw(surface)
        draw_text(surface, "Achievements", (px(SIDE), px(65)), 32, config.TEXT, kind="bold")
        self._draw_summary(surface)

        for category, button in self.category_buttons:
            button.style = "primary" if category == self.category else "plain"
            button.draw(surface)
        for index, achievement in enumerate(levels_on_page(self.entries, self.page, PER_PAGE)):
            self._draw_card(surface, self.card_rect(index), achievement)

        if self.page_count > 1:
            self.prev_button.draw(surface)
            self.next_button.draw(surface)
            draw_text(surface, f"{self.page + 1} / {self.page_count}",
                      (config.WINDOW_W // 2, self.prev_button.rect.centery), 15, config.TEXT_DIM,
                      anchor="center")

    def _draw_summary(self, surface):
        done, total = counts(self.session)
        box = pygame.Rect(config.WINDOW_W - px(SIDE + 320), px(25), px(320), px(68))
        draw_panel_box(surface, box, radius=8)
        draw_text(surface, "Unlocked", (box.left + px(16), box.top + px(22)),
                  15, config.TEXT_DIM, anchor="midleft")
        draw_text(surface, f"{done} / {total}", (box.right - px(16), box.top + px(22)),
                  17, config.ACCENT, kind="bold", anchor="midright")
        bar = pygame.Rect(box.left + px(16), box.top + px(46), box.w - px(32), px(7))
        _draw_progress(surface, bar, done / total if total else 0, config.ACCENT)

    def _draw_card(self, surface, rect, achievement):
        if achievement.tiered:
            reached, rule, fraction, number = tier_status(self.session, achievement)
            unlocked = reached > 0
        else:
            reached = 0
            unlocked = is_unlocked(self.session, achievement.id)
            rule = achievement.description

        secret = achievement.hidden and not unlocked
        accent = TIER_COLORS[reached - 1] if reached else CATEGORY_COLORS.get(achievement.category, config.ACCENT)
        draw_panel_box(surface, rect, edge=accent if unlocked else config.PANEL_EDGE, radius=8)
        icon = pygame.Rect(rect.left + px(14), rect.centery - px(ICON) // 2, px(ICON), px(ICON))
        draw_icon(surface, icon, achievement, locked=not unlocked, hidden=secret, tier=reached)
        left, right = icon.right + px(14), rect.right - px(15)

        if achievement.tiered:
            title_right = right - self._draw_pips(surface, right, rect.top + px(23), reached)
        else:
            status = draw_text(surface, "Unlocked" if unlocked else "Locked", (right, rect.top + px(23)),
                               12, accent if unlocked else CARD_TEXT, anchor="midright")
            title_right = status.left - px(10)
        name = HIDDEN_NAME if secret else display_name(achievement, reached)
        title = draw_text(surface, fit_text(name, title_right - left, 17, "bold"),
                          (left, rect.top + px(8)), 17, config.TEXT, kind="bold")

        if achievement.tiered and not secret:
            number_rect = draw_text(surface, number, (right, rect.bottom - px(12)),
                                    11, CARD_TEXT, anchor="midright")
            right = number_rect.left - px(10)
            bar = pygame.Rect(left, rect.bottom - px(10), right - left, px(4))
            _draw_progress(surface, bar, fraction, TIER_COLORS[min(reached, TIERS - 1)])

        rule = HIDDEN_TEXT if secret else rule
        y = max(title.bottom + px(2), rect.top + px(37))
        for line in wrap_text(rule, 13, right - left):
            line_rect = draw_text(surface, line, (left, y), 13, CARD_TEXT)
            y = line_rect.bottom + px(1)

    @staticmethod
    def _draw_pips(surface, right, y, reached):
        radius, gap = px(4), px(13)
        for tier in range(1, TIERS + 1):
            center = (right - radius - (TIERS - tier) * gap, y)
            if tier <= reached:
                pygame.draw.circle(surface, TIER_COLORS[tier - 1], center, radius)
            else:
                pygame.draw.circle(surface, config.TEXT_FAINT, center, radius, max(1, px(1)))
        return (TIERS - 1) * gap + 2 * radius + px(10)
