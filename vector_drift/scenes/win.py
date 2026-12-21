"""Level-complete screen: stats + Play again / Levels / Main Menu / Save function."""

import pygame

from .. import config
from ..config import px
from ..daily_level import is_daily_level
from ..data import is_custom_map, next_campaign_level_id
from ..i18n import t
from ..image_assets import CHEST_SHARD_ICON, COIN_BALANCE
from ..level_presets import is_dynamic_level
from ..ui import Button, draw_coins, draw_icon_row, draw_text
from .base import Scene, back_label, draw_overlay_card, result_buttons
from .function_save_popup import FunctionNamer
from .xp_ui import draw_xp_bar_row, xp_bar_state

CARD_H = 560                    # stats, coins, XP, up to two notes, the XP bar, the buttons
BUTTONS_UP = 70                 # the buttons' top, this far above the card's bottom edge
POPUP_W, POPUP_H = 480, 210     # the naming modal over the result card
NEXT_BTN_W, NEXT_BTN_H = 180, 46   # the optional Next level button
NEXT_BTN_BOTTOM = 20                # its distance from the screen bottom
SHARDS_BELOW_BAR = 40               # the chest-shard line, this far under the XP bar row


class WinScene(Scene):
    def __init__(self, manager, background=None):
        super().__init__(manager)
        self.background = background
        self.play_again_button, self.levels_button, self.menu_button = result_buttons("Play again", back_label(self.session))
        # A fourth, secondary action: save the formulas of this clear straight
        # into the Block Workshop.  The original three keep their labels/order.
        self.save_function_button = Button((0, 0, px(116), px(46)), "Save function",
                                           style="plain", font_size=13)
        self._place_buttons()
        # Only a fixed campaign level has a next one (the last one has none).
        self.next_level_id = next_campaign_level_id(getattr(self.session, "level_id", None))
        self.next_button = Button((0, 0, px(NEXT_BTN_W), px(NEXT_BTN_H)), "Next level",
                                  style="primary", font_size=17)
        self._place_next_button()
        self.xp_t = 0.0                 # seconds the XP bar has been growing
        self.xp_bar_rect = None
        self.shard_rect = None          # the "+N Chest Shards" line, when drawn
        self.save_popup = False
        self.save_popup_card = None
        self.namer = FunctionNamer(*self._current_formulas(), blocks=self._flown_blocks())

    def _place_buttons(self):
        """Four buttons in one centred row inside the card's bottom area."""
        y = config.WINDOW_H // 2 + px(CARD_H // 2 - BUTTONS_UP)
        # 124 px: the longest translated label (Japanese "メインメニュー") needs
        # 117; 4 x 124 + 3 x 6 = 514 still fits the 520 px card.
        w, h, gap = px(124), px(46), px(6)
        left = config.WINDOW_W // 2 - (4 * w + 3 * gap) // 2
        for i, button in enumerate((self.play_again_button, self.levels_button,
                                    self.menu_button, self.save_function_button)):
            button.rect = pygame.Rect(left + i * (w + gap), y, w, h)

    def _place_next_button(self):
        """The primary Next action sits just below the result card."""
        rect = pygame.Rect(0, 0, px(NEXT_BTN_W), px(NEXT_BTN_H))
        rect.midbottom = (config.WINDOW_W // 2, config.WINDOW_H - px(NEXT_BTN_BOTTOM))
        self.next_button.rect = rect

    def _current_formulas(self):
        """The Fx/Fy of the launch that just cleared (stats is the fallback).

        Parameters are written as their slider values, so a saved function
        parses on its own: a*(5 - x) with a = 1.5 is (1.5)*(5 - x).
        """
        from ..formula_params import substitute

        stats = self.session.stats
        values = getattr(self.session, "param_values", None) or {}
        return (substitute(self.session.fx_text, values) or stats.get("fx", "") or "",
                substitute(self.session.fy_text, values) or stats.get("fy", "") or "")

    def _flown_blocks(self):
        """The blocks of the field that cleared, when the formulas are still theirs.

        A field written with the Blocks tab keeps them in the session; if the
        formulas were edited by hand since, they no longer match it and only
        the text is saved.
        """
        from ..builder import DETACHED, BlockList

        blocks = tuple(getattr(self.session, "blocks", ()) or ())
        if not blocks:
            return ()
        block_list = BlockList.from_dicts(blocks)
        if block_list.state(self._current_formulas()) == DETACHED:
            return ()
        return tuple(block_list.to_dicts())

    def update(self, dt):
        self.xp_t += dt

    def _xp_span(self, s):
        """(XP before this clear, XP after it) for the bar."""
        gained = max(0, int(s.get("xp_gained", 0) or 0))
        before = s.get("xp_before")
        if not isinstance(before, int) or isinstance(before, bool) or before < 0:
            before = max(0, int(getattr(self.session, "xp_total", 0) or 0) - gained)
        return before, before + gained

    def handle_event(self, event):
        if self.save_popup:
            action = self.namer.handle_event(event)
            if action == "save":
                if self.namer.save(self.session, getattr(self.manager, "account", None)):
                    self.save_popup = False
            elif action == "cancel":
                self.save_popup = False
            return                       # modal: nothing behind it takes input
        if self.save_function_button.handle_event(event) == "click":
            self.audio.play("click")
            self._open_save_popup()
            return
        if self.next_level_id is not None and self.next_button.handle_event(event) == "click":
            self.audio.play("click")
            from .levels import start_level
            start_level(self.manager, self.next_level_id)
            return
        if self.play_again_button.handle_event(event) == "click" or (
                event.type == pygame.KEYDOWN
                and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)):
            self.audio.play("click")
            from .game import GameScene
            self.session.fx_text = self.session.fy_text = ""     # a fresh run starts clean
            self.session.blocks = []
            self.session.editor_history = None
            self.manager.switch(GameScene(self.manager))
        elif self.levels_button.handle_event(event) == "click":
            self.audio.play("click")
            from .base import back_scene_for_level
            Target = back_scene_for_level(self.session, self)
            self.manager.switch(Target(self.manager))
        elif self.menu_button.handle_event(event) == "click":
            self.audio.play("click")
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))

    def _notes(self, s):
        """(text, colour) lines under the stats: why this run earned what it did."""
        if not s.get("clear_reward"):
            if is_custom_map(self.session.level_id, self.session):
                # Custom/community maps never pay a clear reward: saying it
                # was "already collected" would be a lie.
                return [("No clear reward on custom maps", config.TEXT_DIM)]
            if is_daily_level(self.session.level_id):
                return [("Clear reward already collected today", config.TEXT_DIM)]
            where = "map" if is_dynamic_level(self.session.level_id) else "level"
            return [(f"Clear reward already collected for this {where}", config.TEXT_DIM)]
        return []

    def _xp_notes(self, s=None):
        """Maps whose clear gives no XP say so (their achievements may still give some);
        the day's first daily clear in a streak shows its bonus."""
        if is_custom_map(self.session.level_id, self.session):
            return [("No XP for clearing custom maps", config.TEXT_DIM)]
        bonus = (self.session.stats if s is None else s).get("streak_bonus")
        if is_daily_level(self.session.level_id) and isinstance(bonus, dict):
            return [(f"Streak bonus +{bonus['xp']} ({bonus['days']} days)", config.WARNING)]
        return []

    def shard_text(self, s=None):
        """"+N Chest Shards" when this clear paid chest shards (the day's first
        daily clear), else ``None``."""
        shards = (self.session.stats if s is None else s).get("daily_shards")
        if isinstance(shards, bool) or not isinstance(shards, int) or shards <= 0:
            return None
        return t("+{count} Chest Shards", count=shards)

    def _open_save_popup(self):
        """Open the naming modal with the formulas of this clear."""
        self.namer.reset(*self._current_formulas())
        card = pygame.Rect(0, 0, px(POPUP_W), px(POPUP_H))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        self.save_popup_card = card
        self.namer.place(card.x + px(20), card.y + px(90), card.w - px(40))
        self.save_popup = True

    def _draw_save_popup(self, surface):
        """The naming modal over a dimmed result screen."""
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = self.save_popup_card
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT, card, width=max(1, px(1)), border_radius=px(6))
        draw_text(surface, "SAVE TO WORKSHOP", (card.centerx, card.y + px(22)), 24,
                  config.TEXT, kind="bold", anchor="center")
        draw_text(surface, "Give the formulas you just used a name:",
                  (card.x + px(20), card.y + px(56)), 14, config.TEXT_DIM, anchor="midleft")
        self.namer.draw(surface)

    def draw(self, surface):
        from ..i18n import verbatim
        s = self.session.stats
        lines = [
            ("Last flight", f"{s.get('time', 0):.2f} s"),
            ("Total flight time", f"{s.get('total_time', 0):.2f} s"),
            ("Attempts", str(s.get("attempts", 1))),
            ("Lives left", f"{s.get('lives_left', 0)} / {s.get('max_lives', 5)}"),
            ("Fx", verbatim(s.get("fx", "0"))),
            ("Fy", verbatim(s.get("fy", "0"))),
            ("Coins earned", ""),                       # amount drawn below, with coin_2
            ("XP earned", f"+{int(s.get('xp_gained', 0) or 0)}"),   # with this clear's achievements
        ]
        card = draw_overlay_card(surface, self.background, "MISSION COMPLETE", config.SUCCESS, lines,
                                 card_h=CARD_H)
        draw_coins(surface, int(self.session.money), (px(12), px(12)), 16, config.TEXT, icon=COIN_BALANCE)
        # Stat lines start at card.y + 104, 30 apart (draw_overlay_card).
        coins_y = card.y + px(104) + (len(lines) - 2) * px(30)
        draw_coins(surface, f"+{int(s.get('coins_earned', 0))}", (card.right - px(48), coins_y), 17,
                   config.TEXT, kind="mono", anchor="midright")
        y = coins_y + px(30) + px(36)
        for text, color in self._notes(s) + self._xp_notes(s):
            draw_text(surface, text, (card.centerx, y), 16, color, kind="bold", anchor="center")
            y += px(26)
        # The bar row keeps one place under room for two notes.
        bar_y = coins_y + px(30) + px(36) + 2 * px(26) + px(8)
        level, fraction = xp_bar_state(*self._xp_span(s), self.xp_t)
        self.xp_bar_rect = draw_xp_bar_row(surface, card, bar_y, level, fraction)
        self.shard_rect = None
        shard_text = self.shard_text(s)
        if shard_text:
            # Under the XP bar, above the buttons: what else this clear paid.
            self.shard_rect = draw_icon_row(
                surface, [CHEST_SHARD_ICON, (shard_text, config.WARNING)],
                (card.centerx, bar_y + px(SHARDS_BELOW_BAR)), 16, anchor="center",
                translate=False)
        for b in (self.play_again_button, self.levels_button, self.menu_button, self.save_function_button):
            b.draw(surface)
        if self.next_level_id is not None:
            self.next_button.draw(surface)
        if self.save_popup:
            self._draw_save_popup(surface)
