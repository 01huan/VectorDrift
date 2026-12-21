"""Split from scenes/game.py to keep files manageable."""
import logging
from dataclasses import replace

import pygame

from .. import (config, daily_level, daily_records)
from ..config import px
from ..desktop import set_cursor
from ..daily_level import is_daily_level
from ..data import (is_custom_map, section_level)
from ..level_presets import is_dynamic_level
from ..image_assets import COIN_BALANCE
from ..preferences import PAUSE
from ..tutorial import tutorial
from ..ui import coin_price_parts, get_font
from .base import back_label
from .daily_answer_popup import DailyAnswerPopup
from .hint_popup import HintPopup, confirm_text
from .formula_help import FormulaHelp
from .pause_menu import PauseMenu
from . import pickup_effects as pfx
log = logging.getLogger(__name__)

from .game_layout import ARRIVED, FLIGHT, SETUP, map_modal_open


class GameUIMixin:

    def draw(self, surface):
        if self.pause_settings is not None:
            self.pause_settings.draw(surface)
            return
        if self.pause_lesson is not None:
            self.pause_lesson.draw(surface)
            return
        # No full-window clear here: _draw_plot and _draw_panel repaint every
        # pixel of the window (the plot base and the panel are opaque), so a
        # surface.fill(BG) first only cost time (0.1 ms per frame at 1280x720).
        self._draw_plot(surface)
        self._draw_section_label(surface)
        self._draw_panel(surface)
        # The Blocks tab's boxes on the map (game_builder): under a dialog, but over the coin
        # count they may cover in the top-right corner while nothing else is open.
        boxes_on_top = not map_modal_open(self)
        if not boxes_on_top:
            self._draw_builder_overlays(surface)
        self._draw_fly_texts(surface)
        if self.ai_popup:
            self._draw_ai_popup(surface)
        if self.hint_popup is not None:
            self.hint_popup.answer_price = self._answer_price()
            self.hint_popup.available = self._available_coins()
            self.hint_popup.draw(surface)
        if self.daily_popup is not None:
            self.daily_popup.draw(surface)
        self._draw_builder_confirm(surface)     # Replace / Cancel (game_builder)
        self._draw_coins(surface)
        if boxes_on_top:
            self._draw_builder_overlays(surface)
        self._draw_ability_tooltip(surface)
        self._draw_coordinate_readout(surface)
        self._draw_object_tooltip(surface)
        if self.pause_menu is not None:
            self.pause_menu.draw(surface)
        if self.pause_help is not None:
            self.pause_help.draw(surface)

    def _draw_coins(self, surface):
        """Available balance, top-right of the plot, above every other layer.

        A coin just taken shows once its "+N" arrives; then the count jumps.
        """
        size = round(16 * self.pickup_fx.pop_scale(pfx.COINS))
        self._coins_rect = draw_coins(surface, self._shown_money(),
                                      (config.WINDOW_W - px(14), px(12)), size,
                                      config.WARNING, icon=COIN_BALANCE, anchor="topright")

    def _draw_section_label(self, surface):
        """"Section k / n", top-left of the plot, on multi-section levels only.

        Shown under the popups (unlike the coin balance): it is orientation,
        not something to read while a dialog is open.
        """
        total = self.section_total
        if total <= 1:
            return
        index = min(self.section_index, total - 1)
        draw_text(surface, f"Section {index + 1} / {total}",
                  (config.PANEL_W + px(14), px(12)), 16, config.TEXT, kind="bold",
                  anchor="topleft")

    # ------------------------------------------------------------------ Pause menu
    def _open_pause(self):
        self._end_builder_gesture()         # a Blocks-tab drag loses its release to the menu
        if getattr(self, "param_panel", None) is not None:
            self.param_panel.end_drag()     # so does a parameter slider drag
        self.pause_menu = PauseMenu(in_flight=self.state == FLIGHT,
                                    music_on=getattr(self.audio, "music_on", True),
                                    sfx_on=getattr(self.audio, "sfx_on", True),
                                    back=back_label(self.session))
        if self.state == FLIGHT:
            self.audio.stop_loop("thruster_loop")
        set_cursor("arrow")

    def _close_pause(self):
        self.pause_menu = None
        self.pause_help = None
        if self.state == FLIGHT:
            self.audio.start_loop("thruster_loop")
        self._update_cursor()

    def _handle_pause_event(self, event):
        if self.pause_lesson is not None:
            self.pause_lesson.handle_event(event)
            return
        if self.pause_help is not None:
            action = self.pause_help.handle_event(event)
            if action == "close":
                self.pause_help = None
            elif isinstance(action, tuple) and action[0] == "lesson":
                self.audio.play("click")
                self._open_block_lesson(action[1])
            return
        if self.pause_settings is not None:
            self.pause_settings.handle_event(event)
            return
        if self._game_key(event, PAUSE, pygame.K_ESCAPE) and not self.pause_menu.confirming_quit:
            action = "resume"
        else:
            action = self.pause_menu.handle_event(event)
        if action is None:
            return
        if action in ("toggle_music", "toggle_sfx"):
            # Flip the switch first so turning Sound off is silent and on clicks.
            toggle = getattr(self.audio, action, None)     # SoundBank.toggle_music / toggle_sfx
            if toggle is not None:
                toggle()
                preferences = getattr(self.manager, "preferences", None)
                if preferences is not None:
                    preferences.music_on = self.audio.music_on
                    preferences.sfx_on = self.audio.sfx_on
                    preferences.save()
            self.pause_menu.set_audio(getattr(self.audio, "music_on", True),
                                      getattr(self.audio, "sfx_on", True))
            self.audio.play("click")
            return
        self.audio.play("click")
        if action == "resume":
            self._close_pause()
        elif action == "settings":
            from .settings import SettingsScene
            self.pause_settings = SettingsScene(self.manager, on_back=self._close_pause_settings)
        elif action == "help":
            self.pause_help = FormulaHelp()
            self._log_event("formula_help_open")
        elif action == "abort":
            self.pause_menu = None
            self._abort()
        elif action == "restart":
            # Like Retry on the fail screen: same level, ship and seed, formulas kept.
            self.manager.switch(GameScene(self.manager))
        elif action == "levels":
            from .base import back_scene_for_level
            Target = back_scene_for_level(self.session, self)
            self.manager.switch(Target(self.manager))
        elif action == "menu":
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))
        elif action == "quit":
            self.manager.quit()

    def _open_block_lesson(self, block_id):
        """The Field Blocks lesson page of ``block_id``, over the paused level.

        The lesson borrows the session's formulas, ship and level and gives
        them back when it closes; the level itself is not touched. Back, Esc
        and Done close it and the formula help shows again. Its flights must
        not count for achievements, which look at manager.scene (this level),
        so the level counts for nothing while the lesson is open.
        """
        from .tutorial_menu import open_blocks_lesson
        index = [page.id for page in tutorial().blocks_lesson.pages].index(block_id)
        self.counts_for_progress = False
        self.pause_lesson = open_blocks_lesson(self.manager, index, on_close=self._close_block_lesson)

    def _close_block_lesson(self):
        lesson, self.pause_lesson = self.pause_lesson, None
        del self.counts_for_progress
        if lesson is not None:
            lesson.on_exit()            # stops its thruster; giving the session back twice is safe

    def _close_pause_settings(self):
        self.pause_settings = None
        self.pause_menu.set_audio(getattr(self.audio, "music_on", True),
                                  getattr(self.audio, "sfx_on", True))

    # ------------------------------------------------------------------ daily Answer
    def _open_daily_answer(self):
        """The daily map's Answer button: the answer, a price question, or why not.

        The day is the one being played (session.daily_day), not the clock's:
        its record's answer_used says whether it was paid for already.
        """
        if self.state == ARRIVED:
            return
        self.audio.play("click")
        answer = daily_level.daily_map(self.session.daily_day)
        self.daily_popup = DailyAnswerPopup(answer.fx, answer.fy, blocks=answer.blocks)
        if self._daily_answer_paid():
            self._show_daily_answer()
        else:
            self._ask_daily_answer_price()

    def _daily_answer_paid(self):
        record = daily_records.get_record(self.session, self.session.daily_day)
        return bool(record and record["answer_used"])

    def _ask_daily_answer_price(self):
        price, available = config.DAILY_ANSWER_COST, self._available_coins()
        if price > available:
            self.daily_popup.show_short(price)
        else:
            self.daily_popup.show_confirm(price, available)

    def _handle_daily_answer_event(self, event):
        action = self.daily_popup.handle_event(event)
        if action is None:
            return
        self.audio.play("click")
        if action == "confirm":
            self._buy_daily_answer()
        elif action == "apply":
            # Like a Hint answer: its blocks on the Blocks tab, its formulas on the Text tab.
            popup = self.daily_popup
            self._apply_answer(popup.fx, popup.fy, popup.blocks)
            self.daily_popup = None
        else:                                   # "cancel" / "close"
            self.daily_popup = None

    def _buy_daily_answer(self):
        """Pay DAILY_ANSWER_COST once for the day being played, then show it."""
        price = config.DAILY_ANSWER_COST
        if price > self._available_coins():
            self.daily_popup.show_short(price)  # balance changed: explain instead
            return
        self.session.money.spend(price)
        self.money = self.session.money
        daily_records.mark_answer_used(self.session, self.session.daily_day)
        self._save_progress()
        self._show_daily_answer()

    def _show_daily_answer(self):
        """Show the answer; like the Hint answer page, the map starts over (lives stay).

        A flight in progress just stops without costing a life.
        """
        self._reveal_solution()
        self.daily_popup.show_answer()
        self._reset_level()

    # ------------------------------------------------------------------ Hint
    def _section_hint(self):
        """The hint for the section on screen (one per section on multi-section levels)."""
        return get_hint(self.level.id, self.section_index) if self.hint_mode else None

    def _open_hint(self):
        if self.hint is None or self.state == ARRIVED:
            return
        self.audio.play("click")
        self.hint_popup = HintPopup(self.hint)
        self._log_event("hint_open")

    def _handle_hint_event(self, event):
        popup = self.hint_popup
        action = popup.handle_event(event)
        if action is None:
            return
        self.audio.play("click")
        if action == "next":
            if popup.page + 1 < popup.answer_page:
                popup.page += 1
            else:
                self._request_hint_answer()
        elif action == "prev":
            popup.message = None
            popup.page = max(0, popup.page - 1)
        elif action == "confirm":
            popup.confirming = False
            price = self._answer_price()
            if price > self._available_coins():
                self._request_hint_answer()     # balance changed: explain instead
                return
            if not price:
                self.session.hint_answer_confirmed = True
            self._show_hint_answer(price)
        elif action == "cancel":
            popup.confirming = False
        elif action == "close":
            self.hint_popup = None
        else:                                   # ("apply", index)
            answer = self.hint.answers[action[1]]
            self._apply_hint_answer(answer)
            self.hint_popup = None

    def _answer_price(self):
        """Coins the answer page costs now: 0 on free levels or once paid."""
        lid = self.level.id
        if lid in config.FREE_ANSWER_LEVELS or lid in self.session.paid_answer_levels:
            return 0
        return config.HINT_ANSWER_COST

    def _request_hint_answer(self):
        """Player asked for the answer page: show it, ask first, or explain why not."""
        popup = self.hint_popup
        price = self._answer_price()
        free_level = self.level.id in config.FREE_ANSWER_LEVELS
        if not price and (not free_level or self.session.hint_answer_confirmed):
            self._show_hint_answer()            # already paid, or free and confirmed
            return
        available = self._available_coins()
        if price > available:
            popup.message = coin_price_parts(price, available, "Need", config.WARNING)
            return
        popup.message = None
        popup.confirm_text = confirm_text(price)
        popup.confirm_price = coin_price_parts(price, available) if price else None
        popup.confirming = True

    def _show_hint_answer(self, price=0):
        """Open the answer page: a reveal, paid with ``price`` coins."""
        self._reveal_solution()
        if price:
            self.session.money.spend(price)
            self.money = self.session.money
            self.session.paid_answer_levels.add(self.level.id)
            self._save_progress()
        self.hint_popup.page = self.hint_popup.answer_page
        self._reset_level()

    def _reset_level(self):
        """Back to the current section as it started (start, pickups, rocks); lives stay.

        On a multi-section level only this section resets: its start is the
        checkpoint just reached, and sections already passed stay passed.
        A flight in progress just stops: it costs no life.
        """
        if self.state == FLIGHT:
            self.audio.stop_loop("thruster_loop")
            self.flight = None
            self.state = SETUP
        self.level = section_level(self.full_level, self.section_index)
        self._load_section_props()
        self.launch_pos = self.level.start
        self.camera.zoom = 1.0
        self.trail.clear()
        self._trail_count = 0
        self._clear_history()
        self.pickup_fx.clear()
        self.ability_fx.clear()
        self.banner = None
        self.heading = self._heading_to_target()
        self._validate()

    # ------------------------------------------------------------------ Coins
    def _coin_key(self, center):
        """A coin's identity: its level on fixed levels, its map on random ones.

        On the daily map it is just its center: the day's record keeps them
        (daily maps are one screen).  ``center`` is section-local, so on a
        multi-section level sections after the first add their index: the same
        spot on two screens is two coins.  Section 0 keeps the old two-field
        key, so coins saved before sections existed still match.
        """
        if is_daily_level(self.level.id):
            return tuple(center)
        section = (self.section_index,) if self.section_index else ()
        if is_dynamic_level(self.level.id):
            return (self.level.id, self.session.random_seed, tuple(center), *section)
        return (self.level.id, tuple(center), *section)

    def _collected_coins(self):
        """Keys of coins already paid out (fixed, daily: saved; random: this launch)."""
        if is_daily_level(self.level.id):
            return daily_records.taken_coins(self.session, self.session.daily_day)
        if is_dynamic_level(self.level.id):
            return self.session.collected_random_coins
        return self.session.collected_money_pickups

    def _claim_coin(self, key):
        """Mark the coin ``key`` paid; False when it was paid before."""
        if is_daily_level(self.level.id):
            return daily_records.take_coin(self.session, self.session.daily_day, key)
        collected = self._collected_coins()
        if key in collected:
            return False
        collected.add(key)
        return True

    def _available_coins(self):
        """Balance the player can spend on a reveal: the full current balance.

        Revealing an answer costs its price; coins collected during the run are
        not taken back, so everything the player holds is available.
        """
        return int(self.session.money)

    def _reveal_solution(self):
        """A full answer is shown (Hint answer page or AI Solver reveal).

        The answer price is paid separately by the caller. Coins collected during
        the run are kept: best time, clear reward, and run coins all still count
        on a clear. The run is flagged so the UI can note that an answer was used.
        """
        self.money = self.session.money
        self.solution_used = True
        self._log_event("answer_seen")
        self._save_progress()

    def _pay_clear_reward(self):
        """Reaching the target pays once per fixed level (saved), random map or day (daily).

        The clear reward is paid regardless of whether an answer was revealed;
        revealing an answer only costs its price.
        """
        self._clear_reward = 0
        if is_custom_map(self.level.id, self.session):
            return
        if is_daily_level(self.level.id):
            if not daily_records.take_clear_reward(self.session, self.session.daily_day):
                return
        else:
            if is_dynamic_level(self.level.id):
                paid, key = self.session.clear_rewarded_maps, (self.level.id, self.session.random_seed)
            else:
                paid, key = self.session.clear_rewarded_levels, self.level.id
            if key in paid:
                return
            paid.add(key)
        self._clear_reward = config.CLEAR_REWARD
        self.session.money.add(self._clear_reward)
        self.money = self.session.money

    def _save_progress(self) -> None:
        """Persist the current session locally and sync to Supabase if signed in.

        Called right after ``session.money`` (or other profile data) changes
        so progress is not lost when the player quits the level without
        clearing it.
        """
        from vector_drift.account.integration import save_progress

        save_progress(self.manager.account, self.session)

    def _hide_collected_coins(self):
        collected = self._collected_coins()
        for p in self.pickups:
            if p.kind == "money" and self._coin_key(p.center) in collected:
                p.consumed = True

    # ------------------------------------------------------------------ AI assistant
    def _ai_text_width(self, text, size, kind):
        """Width of ``text`` as ``draw_text`` renders it (i18n and font aware).

        Player formulas arrive as Verbatim and must be measured verbatim too,
        otherwise the scroll/clip decision disagrees with what is drawn.
        Fixed UI values keep being translated.
        """
        from ..i18n import Verbatim, translate
        from ..ui_fonts import _cjk_script
        is_raw = isinstance(text, Verbatim)
        text = "" if text is None else str(text)
        if not is_raw:
            text = translate(text)
        script = _cjk_script(text)
        return get_font(size, kind, cjk=script is not None, script=script).size(text)[0]

    def _ai_answer_rows(self):
        """(label, value) pairs shown in the AI popup's answer column."""
        best = self.ai_result.best if self.ai_result else None
        if self.ai_status == "solving" and best is None:
            return [("S", "Solving… (offline PSO, no network needed)")]
        if best is None:
            return [("Status", self.ai_message or "Ready")]
        rows = [("Status", "Solution found" if self.ai_result.best_score >= 1.5
                 else "No feasible solution found"),
                ("Template", best.template)]
        if self._ai_revealed():                 # Fx / Fy stay hidden until this map is paid
            from ..i18n import verbatim
            rows += [("Fx", verbatim(best.fx_text)), ("Fy", verbatim(best.fy_text))]
        rows.append(("Coins", f"{max(0, int(round(self.ai_result.best_score - 1.5)))}"))
        return rows

    def _ai_answer_layout(self):
        """(clip rect, max horizontal scroll) for the AI popup's answer column.

        Long formulas (e.g. the all-in-one template) are drawn on one line and
        clipped to this column, so they can be panned instead of spilling out
        of the card.
        """
        card = pygame.Rect(0, 0, px(560), px(320))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        rows = self._ai_answer_rows()
        label_w = max((self._ai_text_width(label, 15, "ui") for label, _ in rows), default=0)
        x = card.x + px(24) + label_w + px(12)
        clip = pygame.Rect(x, card.y, max(1, card.right - px(24) - x), card.height)
        text_w = max((self._ai_text_width(value, 15, "mono") for _, value in rows), default=0)
        return clip, max(0, text_w - clip.width)

    def _scroll_ai_answer(self, event):
        """Pan the AI answer column; True when the event was consumed."""
        max_scroll = self._ai_answer_layout()[1]
        if max_scroll <= 0:
            return False
        if event.type == pygame.KEYDOWN:
            step = px(24)
            if event.key == pygame.K_LEFT:
                self.ai_scroll_x -= step
            elif event.key == pygame.K_RIGHT:
                self.ai_scroll_x += step
            elif event.key == pygame.K_HOME:
                self.ai_scroll_x = 0
            elif event.key == pygame.K_END:
                self.ai_scroll_x = max_scroll
            else:
                return False
        elif event.type == pygame.MOUSEMOTION:
            self.ai_scroll_prev_button.handle_event(event)
            self.ai_scroll_next_button.handle_event(event)
            return False                # hover: the popup still owns the event
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.ai_scroll_prev_button.handle_event(event) == "click":
                self.ai_scroll_x -= px(24)
            elif self.ai_scroll_next_button.handle_event(event) == "click":
                self.ai_scroll_x += px(24)
            else:
                return False
        else:
            return False
        self.ai_scroll_x = max(0, min(max_scroll, self.ai_scroll_x))
        self._position_ai_popup_buttons()
        return True

    def _position_ai_popup_buttons(self):
        """Center Apply (or Reveal) and Close under the standard popup card."""
        card = pygame.Rect(0, 0, px(560), px(320))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        bw, bh, gap = px(110), px(40), px(14)
        first_w = bw if self._ai_revealed() else px(160)
        x0 = card.centerx - (first_w + gap + bw) // 2
        by = card.bottom - px(56)
        self.ai_apply_button.rect = pygame.Rect(x0, by, bw, bh)
        self.ai_reveal_button.rect = pygame.Rect(x0, by, px(160), bh)
        self.ai_reveal_button.enabled = self._available_coins() >= config.AI_SOLVER_COST
        self.ai_reveal_button.price_short = not self.ai_reveal_button.enabled
        self.ai_close_button.rect = pygame.Rect(x0 + first_w + gap, by, bw, bh)
        # Pan arrows sit just above the main buttons, only shown when needed.
        max_scroll = self._ai_answer_layout()[1]
        ay = card.bottom - px(96)
        self.ai_scroll_next_button.rect = pygame.Rect(card.right - px(24) - px(28), ay,
                                                       px(28), px(26))
        self.ai_scroll_prev_button.rect = pygame.Rect(
            self.ai_scroll_next_button.rect.x - px(4) - px(28), ay, px(28), px(26))
        self.ai_scroll_prev_button.enabled = max_scroll > 0 and self.ai_scroll_x > 0
        self.ai_scroll_next_button.enabled = max_scroll > 0 and self.ai_scroll_x < max_scroll

    def _solver_map_key(self):
        """The unit an AI Solver reveal is paid for: this random map."""
        return (self.level.id, self.session.random_seed)

    def _ai_revealed(self):
        return self._solver_map_key() in self.session.revealed_solver_maps

    def _buy_ai_reveal(self):
        """Pay for this map's AI answers; paying is the reveal."""
        cost = config.AI_SOLVER_COST
        if self._available_coins() < cost:
            self.audio.play("error")
            return
        self.ai_scroll_x = 0
        self.audio.play("click")
        self._reveal_solution()
        self.session.money.spend(cost)
        self.money = self.session.money
        self.session.revealed_solver_maps.add(self._solver_map_key())
        self._save_progress()

    def _note_ai_answer_shown(self):
        """A paid map's answer on screen counts as using the solution."""
        if (self.ai_popup and not self.solution_used and self._ai_revealed()
                and self.ai_result is not None and self.ai_result.best is not None):
            self._reveal_solution()

    def _state_key(self):
        obstacles = tuple(getattr(self.level, "obstacles", ()) or ())
        pickups = tuple(p.consumed for p in getattr(self, "pickups", ()) or ())
        return (self.level.id, self.session.random_seed, self.launch_pos,
                self.lives, getattr(self.session, "ship_id", None), obstacles, pickups)

    def _solver_level(self):
        """The level the AI Solver flies: this launch's start and remaining pickups.

        Solve from the *current* launch point: after a TIMEOUT resume the ship
        sits at the stopped position, not the level start, so the cached
        formulas must be re-derived from here.

        Leave out every pickup already consumed in this run. Flight starts
        from the level's pickup specs, so a taken object would still be
        flyable in the simulation while the real launch no longer has it:
        the formula found for it then fails in the actual game.
        """
        level = self.level
        if tuple(level.start) != tuple(self.launch_pos):
            level = replace(level, start=tuple(self.launch_pos))
        specs = tuple(getattr(level, "pickups", ()) or ())
        taken = {tuple(p.center)
                 for p in (getattr(self, "pickups", None) or ())
                 if getattr(p, "consumed", False)}
        if taken:
            remaining = tuple(s for s in specs if tuple(s.center) not in taken)
            if len(remaining) != len(specs):
                level = replace(level, pickups=remaining)
        return level

    def _kick_ai_for_state(self):
        key = self._state_key()
        self._last_state_key = key
        if key in self.ai_best_by_state:
            self.ai_result = self.ai_best_by_state[key]
            self.ai_status = "ready"
            return
        if self.ai_job is not None and self.ai_job.running and self.ai_job_state_key == key:
            return
        if self.ai_job is not None and self.ai_job.running:
            try:
                self.ai_job.cancel()
            except Exception:
                pass
        self.ai_status = "solving"
        self.ai_message = "Solving (offline PSO, no network needed)"
        self.ai_popup = False
        self.ai_result = None
        seed = self.session.random_seed
        self.ai_job_state_key = key
        self.ai_job = run_solver_async(
            self.ai_solver,
            self._solver_level(),
            rng_seed=seed,
            progress_callback=lambda r: setattr(self, "ai_result", r),
        )

    def on_exit(self):
        """Leaving the level: stop the thruster sound and the background solve."""
        self._log_leave()
        if self.pause_settings is not None:
            self.pause_settings.on_exit()
        if self.pause_lesson is not None:
            self.pause_lesson.on_exit()
        self.audio.stop_loop("thruster_loop")
        self.pickup_fx.clear()
        if self._layer_builder is not None:
            self._layer_builder.stop()
        job, self.ai_job = self.ai_job, None
        if job is not None and job.running:
            # stop(0): cancel and return immediately.  The solve thread shuts
            # its process pool down on its own (the next solve is serialized
            # behind it in the solver); waiting here with the default 10 s
            # timeout froze the PyGame main thread for the whole teardown.
            try:
                job.stop(0)
            except Exception:
                pass

    def _on_ai_click(self):
        """User tapped the AI button: return best verified solution or wait."""
        if self.state == ARRIVED:
            return
        key = self._state_key()
        if key in self.ai_best_by_state:
            self.ai_result = self.ai_best_by_state[key]
            self.ai_status = "ready"
        elif self.ai_job is not None and self.ai_job.running and self.ai_job_state_key == key:
            if getattr(self.ai_job, "result", None) is not None:
                self.ai_result = self.ai_job.result
            self.ai_status = "solving"
        else:
            self._kick_ai_for_state()
        self.ai_popup = True
        self.ai_scroll_x = 0
        self._position_ai_popup_buttons()
        self._note_ai_answer_shown()

    def _apply_ai_suggestion(self):
        """Write the best candidate formula into the Fx/Fy editor."""
        if self.state == ARRIVED:
            return
        if self.ai_result is None or self.ai_result.best is None:
            return
        best = self.ai_result.best
        self._load_formulas(best.fx_text, best.fy_text)
        self.ai_popup = False
        try:
            self.audio.play("click")
        except Exception:  # noqa: BLE001 - audio is optional
            pass

    def _draw_ai_popup(self, surface):
        """Dimmed snapshot + centered result card with Apply/Close buttons."""
        # Dimmed snapshot of the current frame.
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))

        card = pygame.Rect(0, 0, px(560), px(320))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(6))
        pygame.draw.rect(surface, config.ACCENT, card,
                         width=max(1, px(1)), border_radius=px(6))
        draw_text(surface, "AI Assistant", (card.centerx, card.y + px(22)), 30,
                  config.TEXT, kind="bold", anchor="center")

        best = self.ai_result.best if self.ai_result else None
        revealed = self._ai_revealed()
        y = card.y + px(74)
        rows = self._ai_answer_rows()
        clip, max_scroll = self._ai_answer_layout()
        self.ai_scroll_x = max(0, min(self.ai_scroll_x, max_scroll))

        for label, value in rows:
            draw_text(surface, label, (card.x + px(24), y), 15,
                      config.TEXT_DIM, anchor="topleft")
            if self._ai_text_width(value, 15, "mono") <= clip.width:
                draw_text(surface, value, (card.right - px(24), y), 15,
                          config.TEXT, kind="mono", anchor="topright")
            else:
                old_clip = surface.get_clip()
                surface.set_clip(clip)
                draw_text(surface, value, (clip.x - self.ai_scroll_x, y), 15,
                          config.TEXT, kind="mono", anchor="topleft")
                surface.set_clip(old_clip)
            y += px(30)

        self._position_ai_popup_buttons()
        if max_scroll > 0:
            self.ai_scroll_prev_button.draw(surface)
            self.ai_scroll_next_button.draw(surface)
        if revealed:
            self.ai_apply_button.enabled = best is not None
            self.ai_apply_button.draw(surface)
        else:
            cost, available = config.AI_SOLVER_COST, self._available_coins()
            if available < cost:
                draw_icon_row(surface, coin_price_parts(cost, available, "Need", config.WARNING),
                              (card.centerx, self.ai_reveal_button.rect.y - px(14)), 15,
                              anchor="midbottom")
            self.ai_reveal_button.draw(surface)
        self.ai_close_button.draw(surface)


from ._delegation import _gm
def draw_coins(*a, **k):
    return _gm().draw_coins(*a, **k)
def draw_icon_row(*a, **k):
    return _gm().draw_icon_row(*a, **k)
def draw_text(*a, **k):
    return _gm().draw_text(*a, **k)
def get_hint(*a, **k):
    return _gm().get_hint(*a, **k)
def run_solver_async(*a, **k):
    return _gm().run_solver_async(*a, **k)


def GameScene(*a, **k):
    return _gm().GameScene(*a, **k)
