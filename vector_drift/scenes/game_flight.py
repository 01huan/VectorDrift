"""Split from scenes/game.py to keep files manageable."""
import logging

import pygame

from .. import (config, daily_records, tips)
from ..data import (custom_level_to_snapshot, is_custom_map, section_level, section_shift)
from .. import achievements, chests, progression, xp
from ..daily_level import daily_generator_version, is_daily_level
from ..desktop import canvas_mouse_position
from ..level_presets import is_dynamic_level
from ..physics import (Flight, Outcome)
from ..preferences import LAUNCH, PAUSE, SHORTCUT_MODIFIERS, game_binding
from .game_section_pan import SectionPan
log = logging.getLogger(__name__)

from ._errors import RENDER_ERRORS as _RENDER_ERRORS
from .game_layout import (
    ARRIVED, FLIGHT, HISTORY_ALPHA, OUTCOME_TEXT, PANNING,
    RESPAWN_EVERY_LIFE, RESUME_OUTCOMES, SETUP,
)


class GameFlightMixin:
    custom_controls = True

    def handle_event(self, event):
        if event.type == pygame.MOUSEMOTION:
            self._mouse_pos = event.pos
            self._update_cursor()
        if self.state == PANNING:
            return                      # pan to the next section: no input at all
        if self.hint_popup is not None:
            self._handle_hint_event(event)
            return                      # modal: nothing behind it takes input
        if self.daily_popup is not None:
            self._handle_daily_answer_event(event)
            return                      # modal: nothing behind it takes input
        if self.ai_popup:
            # Modal: the popup owns every event while it is open.
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.audio.play("click")    # same as its Close button
                self.ai_popup = False
                return
            self._position_ai_popup_buttons()
            if self._ai_revealed():
                if self.ai_apply_button.handle_event(event) == "click":
                    self.audio.play("click")
                    self._apply_ai_suggestion()
                    return
            elif self.ai_reveal_button.handle_event(event) == "click":
                self._buy_ai_reveal()
                return
            if self.ai_close_button.handle_event(event) == "click":
                self.audio.play("click")
                self.ai_popup = False
                return
            if self._scroll_ai_answer(event):
                return
            return                      # swallow everything else
        if self.pause_menu is not None:
            self._handle_pause_event(event)
            return                      # modal: nothing behind it takes input
        if self._builder_confirm_event(event):
            return                      # modal: Replace / Cancel (game_builder)
        if (event.type == pygame.MOUSEBUTTONDOWN and event.button == 1
                and self._ability_slots_shown()
                and any(rect.collidepoint(event.pos) for _ability, rect in self._ability_slots())):
            # A slot is used by its key during the flight, not by clicking it.
            tips.show(self.manager, tips.ABILITY_USE)
        # While the editor's autocomplete is open it owns the keys it uses
        # (Tab/Enter apply, Up/Down choose, Esc closes) before the launch and
        # pause shortcuts see them.  Mouse events keep the normal widget order
        # so the first click still reaches the run button or a slider.
        if (self.state == SETUP and self.editor.completion_open()
                and event.type == pygame.KEYDOWN
                and event.key in (pygame.K_ESCAPE, pygame.K_TAB, pygame.K_RETURN,
                                  pygame.K_KP_ENTER, pygame.K_UP, pygame.K_DOWN)):
            if self.editor.handle_event(event):
                return
        if (event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL)
                and self.editor.completion_open()):
            # A click or wheel belongs to another widget (run, slider, button):
            # the popup closes so the next Enter keeps its normal meaning.
            self.editor.close_completions()
        if self._game_key(event, PAUSE, pygame.K_ESCAPE):
            if self.state in (SETUP, FLIGHT):
                self._open_pause()
            return
        radio = getattr(self, "radio", None)
        if radio is not None and self.show_assists and radio.handle_event(event):
            return
        # The run button sits inside the editor's header, so it gets the event first.
        result = self.run_button.handle_event(event)
        if result is None and self._builder_handle_event(event):
            return
        if result == "click":
            if self.state == SETUP:
                self._try_launch()
            elif self.state == FLIGHT:
                self._abort()
            return
        if result == "disabled":
            if self.state == SETUP and not self.valid:
                self._log_launch_blocked()
            self.audio.play("error")
            return
        if (self.state == FLIGHT and event.type == pygame.KEYDOWN
                and not getattr(event, "mod", 0) & SHORTCUT_MODIFIERS):
            if self._use_ability_key(event.key):
                return
        if self.state == SETUP:
            if self._game_key(event, LAUNCH, pygame.K_RETURN):
                self._try_launch()
                return
            if self._params_shown() and self.param_panel.handle_event(
                    event, self.editor.footer_body, canvas_mouse_position(self.manager)):
                if event.type == pygame.MOUSEMOTION:
                    # A drag sends many moves a frame: redraw the arrows once
                    # per frame (update), not once per move.
                    self._params_dirty = True
                else:
                    self._validate()        # click, wheel, release: at once
                return
            if self._editor_takes_input() and self.editor.handle_event(event):
                return

        if self.level_button.handle_event(event) == "click":
            self.audio.play("click")
            from .base import back_scene_for_level
            Target = back_scene_for_level(self.session, self)
            self.manager.switch(Target(self.manager))
            return
        if self.ai_button.handle_event(event) == "click":
            # Free to open; only the full answer costs (answer page / Reveal).
            if self.daily_answer:
                self._open_daily_answer()
            elif self.hint_mode:
                self._open_hint()
            else:
                self._on_ai_click()
            return

    def _game_key(self, event, action, default):
        if event is None or event.type != pygame.KEYDOWN or getattr(event, "mod", 0) & SHORTCUT_MODIFIERS:
            return False
        key = game_binding(self.manager, action, default) if self.custom_controls else default
        return event.key == key or (key == pygame.K_RETURN and event.key == pygame.K_KP_ENTER)

    # ------------------------------------------------------------------ abilities
    def _use_ability_key(self, key):
        from ..abilities import ability_for_key_code, use_ability

        preferences = getattr(getattr(self, "manager", None), "preferences", None)
        ability = ability_for_key_code(key, preferences)
        if ability is None or self.flight is None:
            return False
        flight = self.flight
        # Where and when the ability was used: taken before the ability fires,
        # because a blink moves the ship right away.
        spot = (float(getattr(flight, "x", 0.0)), float(getattr(flight, "y", 0.0)))
        when = float(getattr(flight, "time", 0.0))
        if not use_ability(self.session, ability.id, flight):
            return False
        manager = getattr(self, "manager", None)     # mixin tests use a bare scene
        if manager is not None:
            achievements.ability_used(manager, ability.id)
        # The flash and the replay entry are presentation only: a scene
        # without them still uses the ability.
        show = getattr(self, "_show_ability_effect", None)
        if callable(show):
            show(ability, spot, when)
        if ability.id == "ability_blink" and (flight.x, flight.y) != spot:
            # The blink moved the ship between steps: advance's on_step never
            # sees it, so record where it landed (and its warp marker) here.
            record = getattr(self, "_record_replay_frame", None)
            if callable(record):
                record(flight)
        try:
            self._save_progress()
        except Exception:
            pass
        try:
            self.audio.play(ability.sound)
        except Exception:
            pass
        return True

    def _show_ability_effect(self, ability, spot, when):
        """Show the ability's flash and remember the use for the replay.

        Presentation only: the ability's rules were already applied by the
        flight. A scene without the effect layer (or without the replay list)
        still uses the ability, it just shows nothing and records nothing.
        """
        event = {
            "kind": "ability",
            "ability": getattr(ability, "id", ""),
            "name": getattr(ability, "name", ""),
            "key": getattr(ability, "key", ""),
            "t": when,
            "x": spot[0],
            "y": spot[1],
        }
        try:
            events = getattr(self, "_replay_ability_events", None)
            if isinstance(events, list):
                events.append(event)
        except Exception:
            pass
        try:
            effects = getattr(self, "ability_fx", None)
            if effects is not None:
                effects.add(event["ability"], event["name"], spot)
        except Exception:
            pass

    # ------------------------------------------------------------------ flow
    def _build_flight(self, pickups):
        """The Flight a launch from here flies: field, ship, level, launch point, holes.

        The one place a launch flight is built. A launch passes the scene's
        own pickups (taking one marks it consumed for the rest of the run);
        the trajectory preview passes copies, so it flies exactly the same
        flight without changing anything. Add any new flight input here, or
        the preview stops matching the real flight.
        """
        return Flight(self.field, self.ship, self.level, start=self.launch_pos,
                      pickups=pickups, holes=self.holes)

    def _try_launch(self):
        if getattr(self, "_params_dirty", False):
            self._params_dirty = False
            self._validate()                # fly the slider value just dragged to
            if not self.valid:
                self._log_launch_blocked()
                return
        self._replay_frames = []
        self._replay_pickup_events = []
        self._replay_ability_events = []
        # Snapshot the level state at launch so replays can reproduce it
        # (pickups already consumed in previous runs, obstacles already
        # destroyed by an earlier shockwave).
        try:
            self._replay_initial_consumed = [tuple(p.center) for p in (self.pickups or []) if getattr(p, "consumed", False)]
        except Exception:
            self._replay_initial_consumed = []
        try:
            self._replay_initial_obstacle_centers = [tuple(getattr(o, "center", ())) for o in (getattr(self.level, "obstacles", ()) or ())]
        except Exception:
            self._replay_initial_obstacle_centers = []
        if not self.valid:
            self._log_launch_blocked()
            self.audio.play("error")
            return
        if is_custom_map(self.level.id, self.session):
            self._replay_level_snapshot = custom_level_to_snapshot(self.full_level)
        else:
            self._replay_level_snapshot = None
        self.attempts += 1
        self.flight = self._build_flight(self.pickups)
        charges = getattr(self.session, "ability_charges", {}) or {}
        self.flight.set_ability_charges(charges)
        self._prefetch_arrows()         # drawn ahead in the background, not here
        self.pickup_fx.clear()          # the last flight's texts must not hold back this one's timer
        self.ability_fx.clear()         # the last flight's flashes must not hold back this one's timer
        self.trail.clear()
        self._trail_count = 0
        self._bounces_heard = 0
        self._teleports_heard = 0
        self._went_off_map = False      # this flight left the map (Thinking Outside the Box)
        self._shield_saved = False      # a shield took a hit this flight (Not a Scratch)
        self._replay_jumps = 0
        self.state = FLIGHT
        self._log_launch()
        achievements.launched(self.manager)
        self._record_replay_frame(self.flight)
        self._record_community_stat("play")
        self._record_function_usage(False)
        self.banner = None
        self._refresh_buttons()
        self.audio.play("launch")
        self.audio.start_loop("thruster_loop")

    def _abort(self):
        if self.flight and self.flight.running:
            self.flight.abort()
            self._end_flight(self.flight.outcome)

    def _end_flight(self, outcome):
        # First: running out of lives switches to the fail screen below.
        self._log_flight_end(outcome)
        self._store_replay(outcome)
        self._persist()
        self.audio.stop_loop("thruster_loop")
        self._sync_trail()
        self.total_time += self.flight.time
        if outcome is Outcome.REACHED and not self.on_last_section:
            self._reach_checkpoint()
            return
        if outcome is Outcome.REACHED:
            self.state = ARRIVED
            self.arrive_timer = config.WIN_DELAY
            self.hint_popup = None
            self.daily_popup = None
            self.ai_popup = False
            self._record_clear()
            self.audio.play("win")
            self._refresh_buttons()
            return

        self._spend_life()
        self.failed_launches += 1       # a missed launch: the run is no longer a first try
        reason = OUTCOME_TEXT[outcome]
        achievements.flight_ended(self.manager, outcome.name, self.lives)
        if self.lives <= 0:
            if is_daily_level(self.level.id):
                daily_records.record_fail(self.session, self.session.daily_day)
                self._persist()
            self.audio.play("game_over")
            self.session.stats = {"reason": reason, "attempts": self.attempts}
            from .fail import FailScene
            self.manager.switch(FailScene(self.manager, self._snapshot()))
            return

        self.audio.play("life_lost")
        self._respawn_every_life_pickups()
        if outcome in RESUME_OUTCOMES and not self._off_map(self.flight):
            # Keep this leg visible (dimmed) and continue from where the ship stopped.
            self.launch_pos = (self.flight.x, self.flight.y)
            leg = self.trail.bounds
            if leg.w and leg.h:
                self.trail.draw(self.history, (0, 0), HISTORY_ALPHA)
                hb = self.history_bounds
                self.history_bounds = hb.union(leg) if hb.w and hb.h else leg.copy()
            self._history_legs.append((list(self.flight.trail), list(self.flight.trail_breaks)))
            self.resumed = True
            where = f"resume from ({self.launch_pos[0]:.2f}, {self.launch_pos[1]:.2f})"
        else:
            self.launch_pos = self.level.start
            self._clear_history()
            where = "back to start"
        self.trail.clear()
        self.banner = self._miss_banner(reason, where)
        self.flight = None
        self.heading = self._heading_to_target()
        self.state = SETUP
        self._validate()                # launch point moved: re-check the formulas there

    # --- what a launch leaves behind (tutorial scenes turn these off) -------
    def _spend_life(self):
        """A missed launch costs one life."""
        self.lives -= 1
        tips.show(self.manager, tips.LIFE_LOST)

    def _miss_banner(self, reason, where):
        """The banner after a missed launch: (title, subtitle, seconds shown)."""
        noun = "life" if self.lives == 1 else "lives"
        return (reason, f"{self.lives} {noun} left · {where}", config.BANNER_DURATION)

    def _persist(self):
        """Save the session after a launch."""
        try:
            from vector_drift.account.integration import save_progress
            save_progress(self.manager.account, self.session)
        except Exception:
            pass

    def _record_clear(self):
        """The level is cleared: clear reward, community stat, best time, save.

        The daily map writes its day's record instead of session.records.
        ``_xp_gained`` is all the XP this clear brought: the clear's own and
        that of the achievements it unlocked; ``_level_up`` the levels all of
        it reached (their coins are paid as each one is reached).
        """
        xp_before = self._xp_before = self.session.xp_total
        paid_before = self.session.xp_rewarded_level
        shards_paid_before = self.session.shards_rewarded_level
        self._pay_clear_reward()
        if is_daily_level(self.level.id):
            # The day's own record keeps the best time, not session.records.
            # Written before the XP: the streak bonus counts this day.
            daily_records.record_clear(self.session, self.session.daily_day,
                                       lives_used=self.level.lives - self.lives,
                                       total_time=self.total_time)
            self._daily_shards = chests.daily_clear_shards(self.session, self.session.daily_day)
        progression.clear_xp(self.session, self.level.id, self._level_kind(),
                             seed=self.session.random_seed)
        self._streak_bonus = self._daily_streak_bonus()
        progression.announce_level_up(self.manager, progression.pay_level_ups(self.session))
        self._record_community_stat("clear")
        self._record_function_usage(True)
        if not is_daily_level(self.level.id):
            best = self.session.records.get(self.level.id)
            if best is None or self.total_time < best:
                self.session.records[self.level.id] = self.total_time
        from vector_drift.account.integration import save_progress

        save_progress(self.manager.account, self.session)
        self._report_clear()
        self._xp_gained = self.session.xp_total - xp_before
        paid_now = self.session.xp_rewarded_level
        shards = config.SHARDS_PER_LEVEL_UP * max(
            0, self.session.shards_rewarded_level - shards_paid_before)
        self._level_up = (progression.LevelUp(paid_before, paid_now,
                                              xp.coins_for_levels(paid_before, paid_now), shards)
                          if paid_now > paid_before else None)

    def _daily_streak_bonus(self):
        """{"xp", "days"} when this clear was the day's first in a streak of 2+ days, else None."""
        if not is_daily_level(self.level.id):
            return None
        day = self.session.daily_day
        record = daily_records.get_record(self.session, day)
        if not record or record["xp_clears"] != 1:
            return None
        days = daily_records.current_streak(self.session.daily_records, day)
        if days < 2:
            return None
        return {"xp": xp.daily_streak_bonus(days), "days": days}

    def _store_replay(self, outcome):
        """Keep this launch in the session's replays."""
        try:
            from vector_drift.replay import MAX_REPLAYS, cap_frames, normalize_records
            rec = {
                "level_id": self.level.id,
                "ship_id": getattr(self.ship, "id", None),
                "fx_text": self._typed_formulas()[0],
                "fy_text": self._typed_formulas()[1],
                "outcome": str(outcome),
                "frames": cap_frames(self._replay_frames),
                # 隨機關卡必須連同 seed 一起紀錄...
                "seed": self.session.random_seed,
                # Level state at launch: pickups already consumed in previous
                # runs and obstacles already destroyed must not reappear.
                "consumed_pickups": list(getattr(self, "_replay_initial_consumed", []) or []),
                "obstacle_centers": list(getattr(self, "_replay_initial_obstacle_centers", []) or []),
                "level_snapshot": getattr(self, "_replay_level_snapshot", None),
                # Pickup events during this flight (shockwave, unbound, etc.)
                "pickup_events": list(getattr(self, "_replay_pickup_events", []) or []),
                # The active abilities used during this flight: the replay
                # shows the same flashes the live game showed.
                "ability_events": list(getattr(self, "_replay_ability_events", []) or []),
                # Which screen this launch flew (multi-section levels); the
                # replay rebuilds that section, not section 1.
                "section_index": self.section_index,
            }
            if is_daily_level(self.level.id):
                # The replay rebuilds the map from its day, with that day's generator.
                rec["daily_day"] = self.session.daily_day.isoformat()
                rec["daily_version"] = daily_generator_version(self.session.daily_day)
            else:
                from vector_drift.level_presets import (RANDOM_PRESET_VERSION,
                                                       is_dynamic_level)
                if is_dynamic_level(self.level.id) and rec["seed"] is not None:
                    # The replay rebuilds the generated map from its pool version:
                    # a later pool change must not rewrite an old replay.
                    rec["random_version"] = RANDOM_PRESET_VERSION
            self.session.replays = normalize_records(
                list(self.session.replays or []) + [rec], MAX_REPLAYS)
        except Exception:
            pass

    def _level_kind(self):
        """What kind of level this is: "campaign", "random", "daily", "community" or "custom".

        A community level lives in its own registry (data.COMMUNITY_LEVELS), not
        in the player's own custom levels, so it has to be looked up there: a
        community level is not a campaign level either.
        """
        from ..data import is_community_level, is_custom_level

        level_id = self.level.id
        if is_daily_level(level_id):
            return "daily"
        if is_dynamic_level(level_id):
            return "random"
        if is_community_level(level_id):
            return "community"
        if is_custom_level(level_id) or level_id in getattr(self.session, "custom_level_ids", set()):
            # A level the player made (or one that came from the community but
            # whose registry entry is gone): the source tag decides.
            source = str(self.session.level_source or "").lower()
            return "community" if "community" in source else "custom"
        return "campaign"

    def _report_clear(self):
        """Tell the achievements about this clear (the flight that just reached the planet)."""
        level_id = self.level.id
        kind = self._level_kind()
        lines = self._typed_formulas()
        achievements.clear(
            self.manager, level_id=level_id, kind=kind, attempts=self.attempts,
            first_try=self.failed_launches == 0,
            lives_left=self.lives, total_time=self.total_time,
            fx=lines[0].strip() or "0", fy=lines[1].strip() or "0",
            solution_used=self.solution_used,
            solver_used=kind == "random" and self._ai_revealed(),
            resumed=self.resumed,
            bounces=getattr(self.flight, "bounces", 0),
            went_off_map=getattr(self, "_went_off_map", False),
            shield_saved=getattr(self, "_shield_saved", False),
            has_rocks=self._level_has_rocks(),
            community_key=self._community_key())

    def _level_has_rocks(self):
        """Whether the level (any section) was built with rocks, shockwaves or not."""
        if is_daily_level(self.level.id):
            return bool(self.full_level.obstacles)      # the day's map, not a level id
        try:
            level = get_level(self.level.id, seed=self.session.random_seed) if not is_custom_map(
                self.level.id, self.session) else self.full_level
        except Exception:               # noqa: BLE001 - fall back to what is on screen
            level = self.full_level
        sections = getattr(level, "sections", ()) or ()
        return bool(getattr(level, "obstacles", ()) or any(s.obstacles for s in sections))

    def _community_key(self):
        """A community level's lasting identity: its remote row, not the local id."""
        from ..data import community_remote_id
        return community_remote_id(self.level.id) or self.level.id

    def _clear_history(self):
        """Drop the dimmed earlier legs (pixels and world points)."""
        self.history.fill((0, 0, 0, 0), self.history_bounds)
        self.history_bounds = pygame.Rect(0, 0, 0, 0)
        self._history_legs = []

    # ---------------------------------------------------------- community stats

    def _record_function_usage(self, success: bool) -> None:
        """Count a usage of a community function used for this flight.

        Only a function the player imported from the Community carries a
        ``community_id``; writing your own formulas or using a local
        function is not a community usage.  Browsing and previewing are
        never counted — the counter only moves here, when a flight actually
        launches (or is cleared) with the function in effect.
        """
        try:
            imported = getattr(self.session, "imported_function", None)
            community_id = getattr(imported, "community_id", None) if imported is not None else None
            if not community_id:
                return
            from ..account import community
            account = getattr(self.manager, "account", None)
            from ..account.player_identity import player_key
            community.record_community_function_usage(
                community_id,
                success=bool(success),
                player_key=player_key(self.session, account),
            )
        except Exception:  # pragma: no cover - a statistic must never break a flight
            pass

    def _record_community_stat(self, kind: str) -> None:
        """Count a play or a clear of a community level.

        Only community levels are counted (they are the ones the public page
        lists).  The counter lives on the level row in the database; when the
        database does not have it (or the network is down) the count is simply
        lost -- the game never stops for a statistic.
        """
        try:
            from .. import data
            remote_id = data.community_remote_id(self.level.id)
            if not remote_id:
                return
            from ..account import community
            account = getattr(self.manager, "account", None)
            if kind == "clear":
                from ..account.player_identity import player_key
                community.record_community_clear(remote_id, player_key(self.session, account))
            else:
                community.record_community_play(remote_id)
        except Exception:  # pragma: no cover - a statistic must never break a flight
            pass

    def _respawn_every_life_pickups(self):
        """A new life starts: the pickups that come back are back.

        Unbound comes back on a fixed level, which may need the ship to leave
        the map to be cleared.  A generated random map is validated to have a
        solution on the map itself, so there it is consumed once like every
        other pickup.
        """
        kinds = RESPAWN_EVERY_LIFE
        if is_dynamic_level(self.level.id):
            kinds = tuple(kind for kind in kinds if kind != "unbound")
        for p in self.pickups or ():
            if p.kind in kinds:
                p.consumed = False

    @staticmethod
    def _off_map(flight):
        """True if the ship stopped outside the map (only an unbound ship can)."""
        try:
            return abs(flight.x) > flight.bounds[0] or abs(flight.y) > flight.bounds[1]
        except (AttributeError, TypeError, IndexError):
            return False

    def _reach_checkpoint(self):
        """Reached a checkpoint: +1 life (capped), then pan to the next section.

        Not a win: no Win screen or clear. From now on a lost
        life relaunches from this checkpoint, the next section's start.
        """
        flight = self.flight
        if self.lives < self.level.lives:
            self.lives += 1
        self.audio.play("life")
        self.pan = SectionPan(
            shift=section_shift(self.full_level, self.section_index),
            level=self.level, pickups=self.pickups, holes=self.holes,
            arrival=(flight.x, flight.y))
        self.section_index += 1
        self.level = section_level(self.full_level, self.section_index)
        self._load_section_props()
        self.hint = self._section_hint()
        self.hint_popup = None          # the old section's hint no longer applies
        self.launch_pos = self.level.start
        self.banner = None
        self.flight = None
        self.pickup_fx.clear()
        self.state = PANNING
        self.camera.zoom = 1.0          # the pan is drawn at the map's own scale
        self._refresh_buttons()

    def _finish_pan(self):
        """The camera is on the next section: set it up for the next launch."""
        self.pan = None
        self.trail.clear()
        self._trail_count = 0
        self._clear_history()
        self.heading = self._heading_to_target()
        self.state = SETUP
        self._validate()                # new launch point: re-check the formulas there

    def _snapshot(self):
        screen = self.manager.screen or pygame.display.get_surface()
        return screen.copy() if screen is not None else None

    def _sync_trail(self):
        """Feed new flight points into the smooth trail layer."""
        if self.flight is None:
            return
        pts = self.flight.trail
        start, end = self._trail_count, len(pts)
        if end <= start:
            return
        # A teleport starts a new stroke: lift the pen at each break so the
        # trail is not joined from the black hole to the white hole.
        breaks = [i for i in getattr(self.flight, "trail_breaks", ()) if start <= i < end]
        vp = self.viewport
        bounds = sorted({start, *breaks, end})
        for lo, hi in zip(bounds, bounds[1:]):
            if lo in breaks:
                self.trail.last = None
            try:
                new = [(vp.cx - vp.left + x * vp.scale, vp.cy - vp.top - y * vp.scale)
                       for x, y in pts[lo:hi]]
                self.trail.extend(new)
            except _RENDER_ERRORS as exc:
                log.warning("trail extend contained: %r", exc)
        self._trail_count = end


from ._delegation import _gm
def PSOConfig(*a, **k):
    return _gm().PSOConfig(*a, **k)
def draw_coins(*a, **k):
    return _gm().draw_coins(*a, **k)
def draw_icon_row(*a, **k):
    return _gm().draw_icon_row(*a, **k)
def draw_text(*a, **k):
    return _gm().draw_text(*a, **k)
def get_hint(*a, **k):
    return _gm().get_hint(*a, **k)
def get_level(*a, **k):
    return _gm().get_level(*a, **k)
def run_solver_async(*a, **k):
    return _gm().run_solver_async(*a, **k)


def GameScene(*a, **k):
    return _gm().GameScene(*a, **k)
