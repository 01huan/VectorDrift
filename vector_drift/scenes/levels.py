"""Level select: playable levels plus locked placeholders, and a way back to the main menu."""

import time

import pygame

from .. import checkin, config, daily_level, render
from ..config import px
from ..daily_records import get_record
from ..data import all_levels, is_custom_level, level_number
from ..level_pages import (PER_PAGE, can_next, can_prev, clamp_page, levels_on_page,
                           page_count, restore_page, wheel_step)
from ..level_presets import is_dynamic_level
from ..image_assets import COIN_BALANCE
from ..ui import Button, draw_coins, draw_text, icon_surface
from .base import Scene
from .levels_hud import (CheckinButton, ClaimedNotice, HudNumbers, checkin_button_top,
                         draw_shard_counter, draw_tooltip, first_checkin_button_top,
                         shard_tooltip_lines)
from .reward_cards import CheckinCard, ChestCard
from .xp_ui import draw_level_row

CARDS_PER_PAGE = PER_PAGE    # 3x3 grid, every slot a level card
COLS = 3
CARD_W, CARD_H, GAP = 220, 150, 30
GRID_TOP = 180               # base px; leaves room for the page dots below the grid
TUTORIAL_LABEL = "Tutorial"  # opens the Tutorial menu (tutorial_menu.py)
# The check-in card pops up by itself on the day's first visit. Tests turn
# this off (tests/conftest.py) unless they test the pop-up itself.
AUTO_POPUPS = True

# Page arrows (base px). Each "<" / ">" is a drawn chevron at a screen side,
# vertically centred on the grid; the click area is a tall strip around it.
# The strips (y 255..615) stay clear of Main Menu (bottom left, y >= 634) and
# of Shop (top right, y <= 97).
ARROW_MARGIN = 12            # gap from the screen edge to the strip
ARROW_HIT_W, ARROW_HIT_H = 72, 360
ARROW_W, ARROW_H = 22, 48    # the chevron itself
ARROW_STROKE = 7
ARROW_DISABLED_ALPHA = 72    # about 28 % opacity
DOT_R, DOT_GAP = 4, 18       # page dots: radius and centre spacing
DOTS_BELOW_GRID = 14         # from the grid bottom to the dots' centre


def grid_origin():
    """Top-left of the level-card grid, in base px."""
    grid_w = COLS * CARD_W + (COLS - 1) * GAP
    return (config.BASE_W - grid_w) // 2, GRID_TOP


def _grid_size():
    rows = -(-CARDS_PER_PAGE // COLS)
    return COLS * CARD_W + (COLS - 1) * GAP, rows * CARD_H + (rows - 1) * GAP


def _arrow_rect(direction):
    """Click strip of the "<" (direction -1) or ">" (+1) arrow, in screen px."""
    _, top = grid_origin()
    _, grid_h = _grid_size()
    rect = pygame.Rect(0, 0, px(ARROW_HIT_W), px(ARROW_HIT_H))
    rect.centery = px(top + grid_h / 2)
    if direction < 0:
        rect.left = px(ARROW_MARGIN)
    else:
        rect.right = config.WINDOW_W - px(ARROW_MARGIN)
    return rect


def start_level(manager, level_id):
    """Start ``level_id`` from a menu: a fresh editor, the level's own ship, a new seed."""
    session = manager.session
    session.level_id = level_id
    # An imported function is the one the player wants to use, so the
    # editor starts with it (the formulas stay editable as usual).
    imported = getattr(session, "imported_function", None)
    if imported is not None:
        session.fx_text, session.fy_text = imported.fx, imported.fy
    else:
        session.fx_text = session.fy_text = ""
    session.blocks = []                # blocks only ever come from the Builder of this run
    session.editor_history = None      # a new start: no undo into another run
    session.ship_id = None             # start on the level's newest ship
    # Fresh solvable layout for dynamic levels on every entry; static
    # levels always come from get_level().
    session.random_seed = None
    session.level_source = "levels"
    if is_dynamic_level(level_id):
        import random as _random
        session.random_seed = _random.SystemRandom().randint(0, 2 ** 31 - 1)
    from .game import GameScene
    manager.switch(GameScene(manager))


class PageArrow:
    """A drawn chevron beside the grid that turns the page.

    Disabled (no page that way): drawn faint, no hover, clicks do nothing.
    """

    glyph_size = (ARROW_W, ARROW_H)    # the chevron, logical px
    stroke = ARROW_STROKE

    def __init__(self, direction, rect):
        self.direction = direction      # -1: "<" previous page, +1: ">" next page
        self.rect = rect
        self.enabled = False
        self.hover = False

    def update_hover(self, pos):
        self.hover = self.enabled and self.rect.collidepoint(pos)

    def glyph_rect(self):
        glyph = pygame.Rect(0, 0, px(self.glyph_size[0]), px(self.glyph_size[1]))
        glyph.center = self.rect.center
        return glyph

    def color(self):
        return config.TEXT if self.hover else config.TEXT_DIM

    def draw(self, surface, k=3):
        """Supersampled chevron (like render.draw_smooth_arrow), then scaled down."""
        glyph = self.glyph_rect()
        stroke = max(2, px(self.stroke))
        pad = stroke
        w, h = glyph.w + 2 * pad, glyph.h + 2 * pad
        big = pygame.Surface((w * k, h * k), pygame.SRCALPHA)
        near, far = pad * k, (pad + glyph.w) * k
        tip_x, back_x = (near, far) if self.direction < 0 else (far, near)
        points = [(back_x, pad * k), (tip_x, (pad + glyph.h / 2) * k), (back_x, (pad + glyph.h) * k)]
        color = self.color()
        pygame.draw.lines(big, color, False, points, stroke * k)
        for point in points:            # round joint and caps
            pygame.draw.circle(big, color, point, stroke * k / 2)
        small = pygame.transform.smoothscale(big, (w, h))
        if not self.enabled:
            small.set_alpha(ARROW_DISABLED_ALPHA)
        surface.blit(small, small.get_rect(center=self.rect.center))


class LevelSelectScene(Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        self.background = render.make_space_background((config.WINDOW_W, config.WINDOW_H), seed=5,
                                                       star_count=260)
        self.levels = {lv.id: lv for lv in all_levels()}
        # Level-select pages are driven by planned/base levels only.  Custom
        # (player-created / community) IDs live in their own registry and must
        # never extend this 1..N range or leak state between runs/tests.
        custom_ids = set(getattr(self.manager.session, "custom_level_ids", ())) 
        base_level_ids = [
            lv.id for lv in all_levels()
            if not is_custom_level(lv.id) and lv.id not in custom_ids
        ]
        # The campaign grid pages through the fixed levels only; the random
        # levels have their own Random Drift page, reached from the top row
        # like the Daily Challenge, so they are not paginated here.
        campaign_ids = [lid for lid in base_level_ids if not is_dynamic_level(lid)]
        # Cards go by the number shown (data.level_number), not the id.
        # level_ids lists the card keys in that order: a level's id, or the
        # slot number itself for a "Coming soon" placeholder.
        by_number = {level_number(lid): lid for lid in campaign_ids}
        highest = max(max(by_number, default=0), config.PLANNED_LEVELS)
        self.level_ids = [by_number.get(n, n) for n in range(1, highest + 1)]
        self.level_numbers = {key: n for n, key in enumerate(self.level_ids, start=1)}
        # Back on the page the player left, or on the page of the level they
        # played on to (level_pages.restore_page).
        self.page = restore_page(getattr(self.session, "level_select_page", None),
                                 getattr(self.session, "level_id", None), self.level_ids)
        self.hover = None
        self.mouse_pos = None       # last pointer position (the shard counter's tooltip)
        self.shard_tooltip_rect = None
        self.cards = []
        self.prev_arrow = PageArrow(-1, _arrow_rect(-1))
        self.next_arrow = PageArrow(1, _arrow_rect(1))
        self._last_wheel = None     # time of the last wheel event (one gesture, one page)
        self.menu_button = Button((px(40), config.WINDOW_H - px(86), px(180), px(46)), "Main Menu",
                                  style="plain", font_size=17)
        # Top-right button row: 150-wide buttons with a 12 px gap, right
        # margin 20.  Random Drift sits next to Daily: both are their own
        # pages, so the random levels are not buried on the last grid page.
        # Font 16 (like the main menu's corner buttons) keeps the longest
        # Japanese labels inside their button at every UI scale.
        self.shop_button = Button((config.WINDOW_W - px(170), px(20), px(150), px(40)), "Shop",
                                 style="primary", font_size=16)
        self.editor_button = Button((config.WINDOW_W - px(332), px(20), px(150), px(40)), "Level Editor",
                                   style="plain", font_size=16)
        self.lab_button = Button((config.WINDOW_W - px(494), px(20), px(150), px(40)), "Workshop",
                                 style="plain", font_size=16)
        self.tutorial_button = Button((config.WINDOW_W - px(656), px(20), px(150), px(40)), TUTORIAL_LABEL,
                                     style="plain", font_size=16)
        self.daily_button = Button((config.WINDOW_W - px(818), px(20), px(150), px(40)), "Daily",
                                   style="plain", font_size=16)
        self.random_button = Button((config.WINDOW_W - px(980), px(20), px(150), px(40)), "Random Drift",
                                    style="plain", font_size=16)
        # Placed for real under the level row on every draw; this first guess
        # is the same spot, so a click before the first frame still lands.
        self.checkin_button = CheckinButton(first_checkin_button_top())
        self.claimed_notice = ClaimedNotice()
        self.hud = HudNumbers(self.session)
        self.overlay = None         # the check-in or chest card over the level select, if any
        self._pending_level_up = None   # a check-in's level up, announced when its card closes
        self._rebuild_cards()
        # One click from here to the next thing to play (bottom right, clear
        # of the grid and of Main Menu on the other side).
        self.continue_id = self._continue_level_id()
        self.continue_button = Button(
            (config.WINDOW_W - px(220), config.WINDOW_H - px(86), px(180), px(46)),
            f"Continue: level {level_number(self.continue_id)}"
            if self.continue_id is not None else "Continue",
            style="primary", font_size=17)
        self.continue_button.enabled = self.continue_id is not None
        self._pop_up_cards()

    def _continue_level_id(self):
        """The level Continue starts: the first campaign level not cleared yet.

        Campaign order is the order of LEVELS (all_levels keeps it), not id
        order. With every campaign level cleared it is the last one played,
        so the button still leads somewhere meaningful.
        """
        campaign = [lid for lid in self.levels
                    if not is_custom_level(lid) and not is_dynamic_level(lid)]
        cleared = getattr(self.session, "records", {}) or {}
        for lid in campaign:
            if lid not in cleared:
                return lid
        last = getattr(self.session, "level_id", None)
        # Only a campaign level: a dynamic map (a random level) is not a
        # "continue" target, even when it was the last thing played.
        return last if last in campaign else (campaign[-1] if campaign else None)

    def _start_continue(self):
        if self.continue_id is not None:
            self._start(self.continue_id)

    def _page_of(self, level_id):
        """The page showing ``level_id`` (the current one if it is not listed)."""
        try:
            return self.level_ids.index(level_id) // CARDS_PER_PAGE
        except ValueError:
            return self.page

    def _start(self, level_id):
        self.audio.play("click")
        self.session.level_select_page = (self._page_of(level_id), level_id)
        start_level(self.manager, level_id)

    def _open_daily(self):
        """The Daily button: the daily challenge page (its Play picks the day)."""
        self.audio.play("click")
        from .daily_page import DailyScene
        self.manager.switch(DailyScene(self.manager))

    def _open_random(self):
        """The Random Drift button: the page where a difficulty is chosen."""
        self.audio.play("click")
        from .random_page import RandomDriftScene
        self.manager.switch(RandomDriftScene(self.manager))

    def daily_check_rect(self):
        """Where the Daily button shows today's clear (a check mark), else None.

        "Today" is asked again on every call, so the mark goes away at
        midnight (UTC+8) even while the level select stays open.
        """
        record = get_record(self.session, daily_level.daily_today())
        if not record or not record["cleared"]:
            return None
        size = px(16)
        rect = pygame.Rect(0, 0, size, size)
        rect.midleft = (self.daily_button.rect.x + px(14), self.daily_button.rect.centery)
        return rect

    def _draw_daily_check(self, surface):
        rect = self.daily_check_rect()
        if rect is not None:
            surface.blit(icon_surface("check", rect.w, config.SUCCESS), rect)

    def _checkin_clicked(self):
        """The Check-in button: the check-in card, or (today already claimed) a short note."""
        self.audio.play("click")
        if checkin.checked_in(self.session):
            self.claimed_notice.show()
        else:
            self.open_checkin_card()

    # --- reward cards -------------------------------------------------------------------
    def _pop_up_cards(self):
        """On the day's first visit (this launch) the check-in card pops up by itself.

        "Today" is asked on every visit, so a game left open past midnight
        pops it again on the next visit. Closing it unclaimed leaves the red
        dot on the Check-in button. Waiting chests pop up after it (or at
        once without it): shards completed anywhere else wait for the level
        select, so a chest never interrupts a game.
        """
        if not AUTO_POPUPS:
            return
        today = checkin.daily_today()
        if (getattr(self.session, "checkin_prompted_day", None) != today
                and not checkin.checked_in(self.session, today)):
            self.session.checkin_prompted_day = today
            self.open_checkin_card()
            return                      # the chests come once it is closed
        self.open_chest_card()

    def open_checkin_card(self):
        self.overlay = CheckinCard(checkin.daily_today())
        self.hud.hold()

    def _open_chest(self):
        """Open the chest on screen: drawn, paid and saved now."""
        from .. import chests
        from ..rewards import total_of
        reward = chests.open_chest(self.session, save=self._save)
        if reward is None:
            self._close_overlay()
            return
        self.audio.play("achievement")
        from ..i18n import translate
        # The card draws its title verbatim (it may be a filled template), so translate it here.
        self.overlay.show_reward(total_of([reward]), translate("Chest opened"))

    def _open_all_chests(self):
        """Open every waiting chest at once: one card with their rewards added up."""
        from .. import chests
        from ..i18n import t
        draws, total = chests.open_all(self.session, save=self._save)
        if not draws:
            self._close_overlay()
            return
        self.audio.play("achievement")
        self.overlay.show_reward(total, t("{count} chests opened", count=len(draws)))

    def _claim_chest(self):
        """Claim: the corner counts up, then the next chest, or back to the level select."""
        self.audio.play("click")
        self.hud.release()
        self.hud.update(0.0, self.session)
        if not self.open_chest_card():
            self._close_overlay()

    def open_chest_card(self):
        """The next waiting chest, if any; True when one is up."""
        count = int(getattr(self.session, "chests_ready", 0) or 0)
        if count <= 0:
            return False
        self.overlay = ChestCard(count)
        self.hud.hold()
        return True

    def _close_overlay(self):
        """The card goes; the corner counts up to the new values, a level up pops,
        and any chest waiting comes next."""
        self.overlay = None
        self.hud.release()
        self.hud.update(0.0, self.session)
        level_up, self._pending_level_up = self._pending_level_up, None
        from .. import progression
        progression.announce_level_up(self.manager, level_up)
        if AUTO_POPUPS:
            self.open_chest_card()      # a check-in that completed a chest opens it now

    def _save(self):
        from ..account.integration import save_progress
        save_progress(self.manager.account, self.session)

    def _overlay_event(self, event):
        """Every event goes to the card while one is up."""
        action = self.overlay.handle_event(event)
        if action == "check_in":
            self._check_in()
        elif action == "open":
            self._open_chest()
        elif action == "open_all":
            self._open_all_chests()
        elif action == "claim":
            self._claim_chest()
        elif action == "close":
            self.audio.play("click")
            self._close_overlay()

    def _check_in(self):
        """Draw today's check-in now: paid and saved at once, whatever closes the card."""
        result = checkin.check_in(self.session, self.overlay.day, save=self._save)
        if result is None:              # already checked in (another window, a past midnight)
            self._close_overlay()
            return
        self.audio.play("money")
        self.overlay.show_reward(result)
        self._pending_level_up = result.level_up

    def update(self, dt):
        self.claimed_notice.update(dt)
        if self.overlay is not None:
            self.overlay.update(dt)
        self.hud.update(dt, self.session)

    def _to_menu(self):
        self.audio.play("click")
        from .menu import MenuScene
        self.manager.switch(MenuScene(self.manager))

    def _open_shop(self):
        self.audio.play("click")
        from .shop import ShopScene
        self.manager.switch(ShopScene(self.manager))

    def _open_tutorial(self):
        """The Tutorial button: the Tutorial menu."""
        self.audio.play("click")
        from .tutorial_menu import TutorialMenuScene
        self.manager.switch(TutorialMenuScene(self.manager))

    def _open_lab(self):
        self.audio.play("click")
        from .function_lab import FunctionLabScene
        self.manager.switch(FunctionLabScene(self.manager))

    def handle_event(self, event):
        if self.overlay is not None:
            self._overlay_event(event)
            return
        if event.type == pygame.MOUSEMOTION:
            self.mouse_pos = event.pos
            self.hover = next((lid for lid, r in self.cards if r.collidepoint(event.pos)), None)
            self.prev_arrow.update_hover(event.pos)
            self.next_arrow.update_hover(event.pos)
            self.shop_button.handle_event(event)
            self.editor_button.handle_event(event)
            self.lab_button.handle_event(event)
            self.tutorial_button.handle_event(event)
            self.daily_button.handle_event(event)
            self.random_button.handle_event(event)
            self.checkin_button.handle_event(event)
            self.continue_button.handle_event(event)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.checkin_button.handle_event(event) == "click":
                self._checkin_clicked()
                return
            for lid, rect in self.cards:
                if rect.collidepoint(event.pos):
                    if lid in self.levels:
                        self._start(lid)
                    else:
                        self.audio.play("error")
                    return
            if self.random_button.handle_event(event) == "click":
                self._open_random()
                return
            for arrow in (self.prev_arrow, self.next_arrow):
                if arrow.rect.collidepoint(event.pos):
                    self._turn(arrow.direction)     # a disabled arrow does nothing
                    return
            if self.shop_button.handle_event(event) == "click":
                self._open_shop()
                return
            if self.tutorial_button.handle_event(event) == "click":
                self._open_tutorial()
                return
            if self.daily_button.handle_event(event) == "click":
                self._open_daily()
                return
            if self.lab_button.handle_event(event) == "click":
                self._open_lab()
                return
            if self.editor_button.handle_event(event) == "click":
                self.audio.play("click")
                from .level_editor_menu import LevelEditorMenuScene
                self.manager.switch(LevelEditorMenuScene(self.manager))
                return
        elif event.type == pygame.MOUSEWHEEL:
            step, self._last_wheel = wheel_step(event.y, self._now(), self._last_wheel)
            if step:
                self._turn(step)
            return
        elif event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                self._turn(-1 if event.key == pygame.K_LEFT else 1)
                return
            if event.key == pygame.K_ESCAPE:
                self._to_menu()
                return
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                # Resume the level the player was on; a random level lives on
                # its own page, so it opens that instead of an invisible card.
                current = self.session.level_id
                if current in self.level_ids and current in self.levels:
                    self._start(current)
                elif is_dynamic_level(current):
                    self._open_random()
                else:
                    self._start(next(iter(self.levels)))
                return
        if self.continue_button.handle_event(event) == "click":
            self._start_continue()
            return
        if self.menu_button.handle_event(event) == "click":
            self._to_menu()
        if self.shop_button.handle_event(event) == "click":
            self._open_shop()
        if self.editor_button.handle_event(event) == "click":
            self.audio.play("click")
            from .level_editor_menu import LevelEditorMenuScene
            self.manager.switch(LevelEditorMenuScene(self.manager))

    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        self.balance_rect = draw_coins(surface, self.hud.coins.value(), (px(12), px(12)), 16,
                                       config.TEXT, icon=COIN_BALANCE)
        self.shard_rect = draw_shard_counter(surface, self.hud.shards.value(), self.balance_rect)
        self.level_row_rect = draw_level_row(surface, self.session.xp_total,
                                             (px(12), self.balance_rect.bottom + px(8)),
                                             state=self.hud.xp_state())
        self.checkin_button.place(checkin_button_top(self.level_row_rect))
        self.checkin_button.claimed = checkin.checked_in(self.session)
        self.checkin_button.draw(surface)
        self.claimed_notice_rect = self.claimed_notice.draw(surface, self.checkin_button.rect)
        cx = config.WINDOW_W // 2
        draw_text(surface, "SELECT LEVEL", (cx, px(110)), 40, config.TEXT, kind="bold", anchor="center")
        draw_text(surface, "Choose a mission", (cx, px(152)), 16, config.TEXT_DIM, anchor="center")
        for lid, rect in self.cards:
            self._draw_card(surface, lid, rect)
        self.prev_arrow.draw(surface)
        self.next_arrow.draw(surface)
        self._draw_page_dots(surface)
        self.tutorial_button.draw(surface)
        self.daily_button.draw(surface)
        self._draw_daily_check(surface)
        self.random_button.draw(surface)
        self.editor_button.draw(surface)
        self.lab_button.draw(surface)
        self.shop_button.draw(surface)
        self.continue_button.draw(surface)
        self.menu_button.draw(surface)
        self.shard_tooltip_rect = None
        if (self.overlay is None and self.mouse_pos is not None
                and self.shard_rect.collidepoint(self.mouse_pos)):
            self.shard_tooltip_rect = draw_tooltip(surface, shard_tooltip_lines(), self.shard_rect)
        if self.overlay is not None:
            self.overlay.draw(surface)

    @property
    def page_count(self):
        return page_count(len(self.level_ids), CARDS_PER_PAGE)

    @staticmethod
    def _now():
        """Clock for the wheel cooldown (tests replace it)."""
        return time.monotonic()

    def grid_rect(self):
        """The level-card grid on screen (whole grid, even on a short last page)."""
        left, top = grid_origin()
        w, h = _grid_size()
        return pygame.Rect(px(left), px(top), px(w), px(h))

    def _rebuild_cards(self):
        left, top = grid_origin()
        self.page = clamp_page(self.page, self.page_count)
        self.cards = []
        for slot, lid in enumerate(levels_on_page(self.level_ids, self.page, CARDS_PER_PAGE)):
            col, row = slot % COLS, slot // COLS
            rect = pygame.Rect(
                px(left + col * (CARD_W + GAP)),
                px(top + row * (CARD_H + GAP)),
                px(CARD_W), px(CARD_H),
            )
            self.cards.append((lid, rect))
        self.prev_arrow.enabled = can_prev(self.page)
        self.next_arrow.enabled = can_next(self.page, self.page_count)
        for arrow in (self.prev_arrow, self.next_arrow):
            arrow.hover = arrow.hover and arrow.enabled
        # Remembered across scenes, with the level that was current then.
        self.session.level_select_page = (self.page, getattr(self.session, "level_id", None))

    def _turn(self, step):
        """Move one page back (-1) or on (+1); nothing toward a disabled side."""
        allowed = can_prev(self.page) if step < 0 else can_next(self.page, self.page_count)
        if not allowed:
            return False
        self.audio.play("click")
        self.page += -1 if step < 0 else 1
        self._rebuild_cards()
        return True

    def page_dots(self):
        """((x, y), filled) per page: centred under the grid, filled for this page."""
        grid = self.grid_rect()
        n = self.page_count
        y = grid.bottom + px(DOTS_BELOW_GRID)
        first = grid.centerx - px(DOT_GAP) * (n - 1) / 2
        return [((round(first + px(DOT_GAP) * k), y), k == self.page) for k in range(n)]

    def _draw_page_dots(self, surface):
        """Display only: the dots are not clickable."""
        radius = max(2, px(DOT_R))
        for center, filled in self.page_dots():
            if filled:
                pygame.draw.circle(surface, config.TEXT, center, radius)
            else:
                pygame.draw.circle(surface, config.TEXT_DIM, center, radius, max(1, px(1)))

    def _draw_card(self, surface, lid, rect):
        level = self.levels.get(lid)
        line_w = max(1, px(1))
        if level is None:
            pygame.draw.rect(surface, (14, 19, 36), rect, border_radius=px(6))
            pygame.draw.rect(surface, config.PANEL_EDGE, rect, line_w, border_radius=px(6))
            lock = icon_surface("lock", px(34), config.TEXT_FAINT)
            surface.blit(lock, lock.get_rect(center=(rect.centerx, rect.y + px(52))))
            from ..i18n import t
            draw_text(surface, t("Campaign level {level}", level=self.level_numbers.get(lid, lid)),
                      (rect.centerx, rect.y + px(94)),
                      16, config.TEXT_FAINT,
                      kind="bold", anchor="center")
            draw_text(surface, "Coming soon", (rect.centerx, rect.y + px(118)), 13, config.TEXT_FAINT,
                      anchor="center")
            return

        hover = self.hover == lid
        pygame.draw.rect(surface, config.EDITOR_LINE_HL if hover else config.PANEL_BG, rect, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT if hover else config.EDITOR_BORDER, rect,
                         max(2, px(2)) if hover else line_w, border_radius=px(6))
        draw_text(surface, str(self.level_numbers.get(lid, lid)), (rect.x + px(18), rect.y + px(10)), 44,
                  config.TEXT, kind="bold")
        name_y, status_y = rect.y + px(78), rect.y + px(116)
        draw_text(surface, level.name, (rect.x + px(18), name_y), 17, config.TEXT, kind="bold")
        best = self.session.records.get(lid)
        status = f"Best {best:.2f} s" if best is not None else None
        if status is None:
            draw_text(surface, "Not cleared yet", (rect.x + px(18), status_y), 13, config.TEXT_DIM, anchor="midleft")
        else:
            check = icon_surface("check", px(16), config.SUCCESS)
            surface.blit(check, check.get_rect(midleft=(rect.x + px(16), status_y)))
            draw_text(surface, status, (rect.x + px(38), status_y), 13, config.SUCCESS,
                      anchor="midleft")
