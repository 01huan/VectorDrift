"""Replay viewer: fully re-renders a stored launch (ship, obstacles, pickups, field, trail)."""

import math

import pygame

from .. import config, render
from ..config import px
from ..coords import Viewport
from ..daily_level import daily_map, is_daily_level, replay_daily_day
from ..data import (SHIPS, custom_level_from_snapshot, get_level, section_count,
                    section_level)
from ..physics import ForceField
from ..pickups import PickupState
from ..expr_parser import diagnose_expression
# draw_text is kept importable here: the render/timeline mixins late-bind it
# through this module so tests can monkeypatch scenes.replay.draw_text.
from ..ui import Button, draw_text
from .base import Scene
from ..replay import ReplayPlayer, normalize_ability_events, section_index_from
from .replay_camera import ReplayCameraMixin
# Re-exported for callers/tests that historically imported these names here.
from .replay_data import (_get, center_key, formula_texts, is_warp, segment_distance,
                          trail_strokes)
from .replay_render import ReplayRenderMixin
from .replay_timeline import ReplayTimelineMixin

# Pickup events that leave something visible: the ones a replay shows as an
# effect even when the capped frames missed the pickup. "shield_used" draws
# nothing of its own (the live game only plays a sound) but it ends the shield
# bubble, so it is placed on the timeline too (TIMED_EVENT_KINDS).
EFFECT_EVENT_KINDS = ("shockwave", "shield", "extratime", "money", "life", "unbound")
TIMED_EVENT_KINDS = EFFECT_EVENT_KINDS + ("shield_used",)


def _flown_at(start, end, at, eps=1e-9):
    """Did the segment from flight time ``start`` to ``end`` end the step at ``at``?"""
    if abs(end - start) <= eps:                 # Time Freeze: the clock stood still
        return abs(at - end) <= eps
    return start + eps < at <= end + eps


class ReplayScene(ReplayTimelineMixin, ReplayCameraMixin, ReplayRenderMixin, Scene):
    music = "menu"

    def __init__(self, manager):
        super().__init__(manager)
        from .. import tips
        tips.show(manager, tips.REPLAYS)
        # A daily replay whose map cannot be rebuilt (another generator
        # version, a broken day) is not listed.
        self.records = [rec for rec in (getattr(self.session, "replays", None) or [])
                        if isinstance(rec, dict)
                        and (not is_daily_level(rec.get("level_id"))
                             or replay_daily_day(rec) is not None)]
        self.index = 0 if self.records else -1
        self.player = ReplayPlayer(self.records[0] if self.records else None)
        self.paused = True
        self._frame_times = []
        self._frame_ts = []           # the record's own frame times
        self._index_clock = False      # playback runs on the index-based fallback
        self._playback_scale = 1.0     # playback seconds per recorded second
        self._playback_time = 0.0
        self._t = 0.0
        self._mouse_pos = (-1, -1)      # for the hover coordinate readout

        self._level = None
        self._viewport = None
        self._bg = None
        self._field_layer = None
        self._formula_invalid = False   # the saved formulas no longer parse
        self._labels = None
        self._ship = None
        self._max_force = 0.0
        self._obstacles = ()
        self._pickups = ()
        self._holes = ()
        self._ability_events = ()     # the active abilities used in this launch
        self._pickup_sync_events = () # the pickup events that happened so far
        self._timeline_cache = None   # every pickup event of the shown record, once
        self._target_center = (0.0, 0.0)
        self._target_radius = 0.5
        self._start = (0.0, 0.0)
        self._section_index = 0         # which screen of the level the launch flew
        self._section_total = 1
        self._start_checkpoint_radius = 0.0

        # Unbound/camera zoom state (mirrors GameScene)
        self._unbound = False
        self._camera_ease_s = 0.1
        self._camera_margin_m = 1.0

        # Left panel: header (title + Back), record paging, then the transport
        # controls at the bottom.  replay_render draws around these rects.
        self.back_button = Button(
            (px(220), px(18), px(82), px(32)), "Back", style="plain", font_size=13)
        self.prev_button = Button(
            (px(18), px(66), px(52), px(32)), "Prev", style="plain", font_size=12)
        self.next_button = Button(
            (px(250), px(66), px(52), px(32)), "Next", style="plain", font_size=12)
        self.speed_btn_decrease = Button(
            (px(18), px(464), px(54), px(34)), "-", style="plain", font_size=18)
        self.speed_btn_increase = Button(
            (px(248), px(464), px(54), px(34)), "+", style="plain", font_size=18)
        self.speed_value_rect = pygame.Rect(px(76), px(464), px(168), px(34))
        self.play_button = Button(
            (px(18), px(528), px(136), px(44)), "Play", style="primary", font_size=15)
        self.pause_button = Button(
            (px(166), px(528), px(136), px(44)), "Pause", style="plain", font_size=15)
        # Sits on the "Force formula" line: hand the launch's Fx/Fy to the Lab.
        self.lab_button = Button(
            (px(140), px(330), px(162), px(26)), "Open in Workshop", style="plain", font_size=11)

        # Bottom timeline card (scrubber) for manually seeking the playback
        # position.  It lives under the plot, not under the control panel.
        tl_margin = px(30)
        tl_card_x = config.PANEL_W + tl_margin
        tl_card_y = config.WINDOW_H - px(100)
        tl_card_w = config.WINDOW_W - config.PANEL_W - 2 * tl_margin
        self.timeline_card_rect = pygame.Rect(tl_card_x, tl_card_y, tl_card_w, px(80))
        self.timeline_rect = pygame.Rect(tl_card_x + px(20), tl_card_y + px(44),
                                        tl_card_w - px(40), px(8))
        self.slider_rect = self.timeline_rect
        self.seekbar_rect = self.timeline_rect
        self.scrubber_rect = self.timeline_rect
        self.time_slider_rect = self.timeline_rect
        self._dragging_timeline = False
        self._timeline_dragging = False

        self._load(self.index)

    def _load(self, idx):
        if not self.records:
            self.index = -1
            self.player = ReplayPlayer(None)
            self._frame_times = []
            self._frame_ts = []
            self._index_clock = False
            self._playback_scale = 1.0
            self._playback_time = 0.0
            self._clear_level()
            self._update_controls()
            return
        self.index = max(0, min(len(self.records) - 1, idx))
        rec = self.records[self.index]
        self._timeline_cache = None
        self.player = ReplayPlayer(rec)
        self.player.seek(0)
        frames = self.player.record.frames if self.player.record else []
        self._frame_ts = self._frame_seconds(frames)
        self._frame_times = self._make_frame_times(frames)
        self._index_clock, self._playback_scale = self._playback_clock(frames)
        self._playback_time = self._frame_times[0] if self._frame_times else 0.0
        self.paused = True
        self._unbound = False  # Reset unbound state for new recording
        self._setup_level_from_record(rec)
        self._sync_pickups_to_current()
        self._update_controls()

    def _update_controls(self):
        """Enable only the actions that make sense for the shown record."""
        has_records = bool(self.records)
        self.prev_button.enabled = has_records and self.index > 0
        self.next_button.enabled = has_records and self.index < len(self.records) - 1
        playable = has_records and bool(self._frame_times)
        for button in (self.play_button, self.pause_button,
                       self.speed_btn_decrease, self.speed_btn_increase):
            button.enabled = playable
        rec = self.records[self.index] if has_records else {}
        fx_text, fy_text = formula_texts(rec)
        self.lab_button.enabled = has_records and bool(fx_text or fy_text)

    def _open_in_lab(self):
        """Hand this launch's Fx/Fy to the Block Workshop, with a way back here."""
        if not self.records:
            return
        fx_text, fy_text = formula_texts(self.records[self.index])
        index, playback_time, speed = self.index, self._playback_time, self.player.speed
        from .function_lab import FunctionLabScene

        def back_to_replay():
            scene = type(self)(self.manager)
            if scene.records:
                scene._load(min(index, len(scene.records) - 1))
                if scene._frame_times:
                    scene.player.set_speed(speed)
                    scene._playback_time = min(max(scene._frame_times[0], playback_time),
                                               scene._frame_times[-1])
                    scene._sync_index_to_time()
                    scene._sync_pickups_to_current()
            return scene

        self.manager.switch(FunctionLabScene(self.manager, fx_text=fx_text,
                                             fy_text=fy_text, back_to=back_to_replay,
                                             from_replay=True))

    def _clear_level(self):
        self._level = None
        self._viewport = Viewport()
        self._bg = render.make_plot_background(self._viewport)
        self._field_layer = None
        self._formula_invalid = False
        self._labels = render.make_plot_labels(self._viewport)
        self._ship = SHIPS.get("ship01")
        self._obstacles = ()
        self._pickups = ()
        self._holes = ()
        self._base_pickups = ()
        self._base_obstacles = ()
        self._max_force = 0.0
        self._ability_events = ()
        self._pickup_sync_events = ()
        self._timeline_cache = None
        self._target_center = (0.0, 0.0)
        self._target_radius = 0.5
        self._start = (0.0, 0.0)
        self._section_index = 0
        self._section_total = 1
        self._start_checkpoint_radius = 0.0
        self._unbound = False

    def _setup_level_from_record(self, rec):
        try:
            level_id = int(rec.get("level_id", 1))
        except (TypeError, ValueError, OverflowError):
            level_id = 1                    # a damaged id still shows a valid map
        seed = rec.get("seed")
        try:
            seed = int(seed) if seed is not None else None
        except (TypeError, ValueError):
            seed = None
        snapshot = rec.get("level_snapshot")
        from ..level_presets import is_dynamic_level
        try:
            if is_daily_level(level_id):
                full = daily_map(replay_daily_day(rec)).level
            elif isinstance(snapshot, dict):
                full = custom_level_from_snapshot(snapshot)
            elif seed is not None:
                # A generated map is rebuilt from its pool version, so an old
                # replay keeps the pool it was recorded with.  A version this
                # build cannot rebuild raises and clears the map below: never
                # show a map that is not the recorded one.
                from ..level_presets import random_preset_for_version
                preset = (random_preset_for_version(rec.get("random_version"), level_id)
                          if is_dynamic_level(level_id) else None)
                if preset is not None:
                    from ..random_level import generate_random_level
                    full = generate_random_level(level_id, seed=seed, preset=preset)
                else:
                    full = get_level(level_id, seed=seed)
            elif is_dynamic_level(level_id):
                # A generated map without its seed cannot be rebuilt: show none.
                self._clear_level()
                return
            else:
                full = get_level(level_id)
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            # A damaged or outdated replay must never take the game down:
            # show an empty map and keep the timeline usable.
            self._clear_level()
            return
        # Multi-section levels: rebuild the screen this launch flew. A missing,
        # bad or out-of-range index (old saves, edited levels) means section 1.
        self._section_total = section_count(full)
        index = section_index_from(rec.get("section_index"))
        self._section_index = index if index < self._section_total else 0
        self._level = section_level(full, self._section_index)
        self._start_checkpoint_radius = (full.sections[self._section_index - 1].target_radius
                                         if self._section_index > 0 else 0.0)

        self._viewport = Viewport()
        self._bg = render.make_plot_background(self._viewport)
        self._labels = render.make_plot_labels(self._viewport)

        fx_text = str(rec.get("fx_text", "") or "")
        fy_text = str(rec.get("fy_text", "") or "")
        fx, fx_err, _fx_pos = diagnose_expression(fx_text)
        fy, fy_err, _fy_pos = diagnose_expression(fy_text)
        self._field_layer = None
        self._max_force = 0.0
        # A record saved under older rules may no longer parse: the flight
        # still plays from its frames, but there is no field to draw.
        self._formula_invalid = fx is None or fy is None
        if fx is not None and fy is not None:
            try:
                field = ForceField.from_exprs(fx, fy)
                self._field_layer, self._max_force = render.make_field_layer(self._viewport, field)
            except Exception:
                self._field_layer = None

        ship_id = rec.get("ship_id")
        self._ship = (SHIPS.get(ship_id, SHIPS["ship01"]) if isinstance(ship_id, str)
                      else SHIPS["ship01"])
        raw_pickups = getattr(self._level, "pickups", ()) or ()
        self._pickups = []
        for p in raw_pickups:
            if isinstance(p, PickupState):
                self._pickups.append(p)
            else:
                try:
                    self._pickups.append(PickupState.from_spec(p))
                except Exception:
                    self._pickups.append(p)
        self._pickups = tuple(self._pickups)
        self._obstacles = getattr(self._level, "obstacles", ()) or ()
        self._holes = list(getattr(self._level, "holes", ()) or ())
        self._target_center = self._level.target_center
        self._target_radius = self._level.target_radius
        self._start = self._level.start

        # Reproduce the state the level was in when this launch happened:
        # pickups already consumed in previous runs and obstacles already
        # destroyed (e.g. by an earlier shockwave) must not reappear.
        self._apply_initial_state_from_record(rec)

        self._base_pickups = tuple(self._pickups)
        self._base_obstacles = tuple(self._obstacles)

        # The active abilities used in this launch: the replay shows the same
        # flashes the live game showed (old saves have none).
        self._ability_events = self._recorded_ability_events(rec)

        unbound_activated = self._apply_pickup_events_from_record(rec)
        if unbound_activated:
            self._unbound = True

    @staticmethod
    def _recorded_ability_events(rec):
        """The ability uses this launch recorded (empty for old saves)."""
        try:
            raw = rec.get("ability_events") if isinstance(rec, dict) else getattr(rec, "ability_events", None)
        except Exception:
            raw = None
        return tuple(normalize_ability_events(raw))

    @staticmethod
    def _recorded_pickup_events(rec):
        """The pickup events this launch recorded (empty for old saves)."""
        if rec is None:
            return []
        try:
            raw = rec.get("pickup_events") if isinstance(rec, dict) else getattr(rec, "pickup_events", None)
        except Exception:
            raw = None
        if not isinstance(raw, (list, tuple)):
            return []                   # a damaged record must never take the game down
        return [ev for ev in raw if isinstance(ev, dict)]

    def _apply_pickup_events_from_record(self, rec):
        """Whether this launch's record shows Unbound was activated."""
        unbound_activated = False
        for ev in self._recorded_pickup_events(rec):
            if ev.get("kind") == "unbound":
                unbound_activated = True
        return unbound_activated

    def _apply_event_state(self, events):
        """Take the pickups these events took and blast the obstacles they hit.

        Applied in flight order from the launch state, so the shown state is
        the state at the events' time: a replay that seeks back before a blast
        shows the obstacle again. Idempotent (a taken pickup stays taken, a
        blasted obstacle stays gone), which is what lets the same event be
        applied again on the next drawn frame.
        """
        from ..pickups import SHOCKWAVE_BLAST_RADIUS, obstacles_hit_by_blast

        pickups = list(self._pickups)
        obstacles = tuple(self._obstacles)
        for ev in events:
            if not isinstance(ev, dict):
                continue
            kind = ev.get("kind")
            key = center_key(ev.get("center"))
            # The event names its pickup by centre: that one was taken.
            # (A shield break names where the ship was hit, not a pickup.)
            if kind in EFFECT_EVENT_KINDS:
                for p in pickups:
                    if getattr(p, "consumed", False):
                        continue
                    if key is not None and center_key(getattr(p, "center", None)) == key:
                        p.consumed = True
            # Shockwave: reuse the shared blast rule on the obstacles left.
            if kind == "shockwave" and key is not None:
                try:
                    blast = float(ev.get("blast_radius", SHOCKWAVE_BLAST_RADIUS))
                except (TypeError, ValueError, OverflowError):
                    blast = SHOCKWAVE_BLAST_RADIUS
                if not math.isfinite(blast) or blast <= 0.0:
                    blast = SHOCKWAVE_BLAST_RADIUS
                try:
                    obstacles, _destroyed = obstacles_hit_by_blast(key, blast, obstacles)
                except (TypeError, ValueError, OverflowError):
                    pass
        self._pickups = tuple(pickups)
        self._obstacles = tuple(obstacles)

    def _apply_initial_state_from_record(self, rec):
        # Mark pickups that were already consumed before this launch (from
        # previous runs) so they do not render / re-trigger.
        consumed_centers = set()
        try:
            raw = rec.get("consumed_pickups") if isinstance(rec, dict) else getattr(rec, "consumed_pickups", None)
            if raw:
                consumed_centers = {tuple(c) for c in raw}
        except Exception:
            consumed_centers = set()
        pickups = list(self._pickups)
        for p in pickups:
            try:
                if tuple(getattr(p, "center", ())) in consumed_centers:
                    p.consumed = True
            except Exception:
                pass
        self._pickups = tuple(pickups)

        # Keep only obstacles that survived up to this launch (drop those
        # already destroyed by an earlier shockwave).
        try:
            raw = rec.get("obstacle_centers") if isinstance(rec, dict) else getattr(rec, "obstacle_centers", None)
        except Exception:
            raw = None
        if raw is not None:
            try:
                keep = {tuple(c) for c in raw}
                self._obstacles = tuple(o for o in self._obstacles
                                       if tuple(getattr(o, "center", ())) in keep)
            except Exception:
                pass

    def _sync_pickups_to_current(self):
        try:
            self._pickups = tuple(PickupState(p.center, p.radius, p.kind) for p in self._base_pickups)
            self._obstacles = tuple(self._base_obstacles)
        except Exception:
            pass
        # Restore pre-consumed / pre-destroyed state before replaying this flight.
        try:
            rec = self.records[self.index] if 0 <= self.index < len(self.records) else None
            self._apply_initial_state_from_record(rec)
        except Exception:
            pass
        # Every event of the launch (re-simulated once, then cached), but
        # only those that already happened at this playback position.
        try:
            timeline = self._event_timeline()
        except Exception:
            timeline = []
        shown = []
        for event in timeline:
            try:
                if float(event.get("t", 0.0)) <= self._playback_time:
                    shown.append(event)
            except (TypeError, ValueError, OverflowError, AttributeError):
                continue
        self._pickup_sync_events = shown
        try:
            self._apply_event_state(shown)
        except Exception:
            pass
        # Re-apply recorded events (idempotent) for unbound, etc.
        try:
            rec = self.records[self.index] if 0 <= self.index < len(self.records) else None
            unbound_activated = self._apply_pickup_events_from_record(rec)
            if unbound_activated:
                self._unbound = True
        except Exception:
            pass

    def _event_timeline(self):
        """Every pickup event of the shown launch, once, in flight order.

        The whole record is re-simulated one segment at a time and cached:
        the frames never change while a record is shown, and redoing this on
        every drawn frame would be quadratic on a long replay. Each event
        carries the time it happened; the events the capped frames missed are
        added from the launch's own record (see _reconcile_recorded_events).
        """
        if self._timeline_cache is not None:
            return self._timeline_cache
        frames = []
        if self.player is not None and self.player.record is not None:
            frames = self.player.record.frames or []
        rec = self.records[self.index] if 0 <= self.index < len(self.records) else None
        saved = (self._pickups, self._obstacles)
        events = []
        try:
            self._pickups = tuple(PickupState(p.center, p.radius, p.kind) for p in self._base_pickups)
            self._obstacles = tuple(self._base_obstacles)
            self._apply_initial_state_from_record(rec)
            prev = None
            for i, f in enumerate(frames):
                try:
                    x = f.x if hasattr(f, "x") else f.get("x", 0.0)
                    y = f.y if hasattr(f, "y") else f.get("y", 0.0)
                except Exception:
                    x, y = 0.0, 0.0
                xy = (float(x), float(y))
                # A teleport is not flown: the ship jumps from the black hole
                # to the white one, so the straight chord between those frames
                # must not trigger pickups it never touched. Only the recorded
                # warp flag is trusted: the distance heuristic the trail uses
                # is a visual guess, too coarse to decide which pickups were
                # really taken (a fast or thinned segment can look like a jump).
                if prev is not None and not is_warp(f):
                    # The playback clock, not the frame's own time: a record
                    # with repeated times (Time Freeze) is played on the
                    # index-based fallback timeline, and events must line up
                    # with it (see replay_timeline._make_frame_times).
                    seg_t = self._frame_times[i] if i < len(self._frame_times) else 0.0
                    try:
                        events.extend(self._consume_segment(prev, xy, seg_t))
                    except Exception:
                        pass
                prev = xy
            try:
                events = self._reconcile_recorded_events(events, frames)
            except Exception:
                pass
        finally:
            self._pickups, self._obstacles = saved
        self._timeline_cache = events
        return events

    def _nearest_segment_time(self, frames, key, at=None):
        """Time of the saved segment that came closest to ``key``, or None.

        The event happened where the ship flew nearest its pickup: measuring
        to the segment (not the frame points) matches the collision rule, so
        crossing the pickup between two saved frames still counts as near.
        A record with no segment has no time to place an event.

        ``at`` is the flight time the launch recorded for the event, when it
        did (the time at the end of the step it happened in): only the
        segments flown up to that time are searched (a bumper uses the shield
        up on contact, well before the ship passes nearest its centre).
        Several segments share one time on a Time Freeze record, so the
        nearest of those is taken; none at that time falls back to all.
        """
        try:
            at = float(at) if at is not None and not isinstance(at, bool) else None
        except (TypeError, ValueError, OverflowError):
            at = None
        if at is not None and not math.isfinite(at):
            at = None
        best, best_dist = None, None
        timed, timed_dist = None, None
        prev = prev_t = None
        for i, frame in enumerate(frames):
            try:
                xy = (float(_get(frame, "x")), float(_get(frame, "y")))
            except (TypeError, ValueError, OverflowError):
                prev = prev_t = None
                continue
            try:
                frame_t = float(_get(frame, "t"))
            except (TypeError, ValueError, OverflowError):
                frame_t = None
            if prev is not None and not is_warp(frame):
                dist = segment_distance(prev, xy, key)
                if math.isfinite(dist):
                    when = self._frame_times[i] if i < len(self._frame_times) else 0.0
                    if best_dist is None or dist < best_dist:
                        best, best_dist = when, dist
                    if (at is not None and prev_t is not None and frame_t is not None
                            and _flown_at(prev_t, frame_t, at)
                            and (timed_dist is None or dist < timed_dist)):
                        timed, timed_dist = when, dist
            prev, prev_t = xy, frame_t
        return timed if timed is not None else best

    def _reconcile_recorded_events(self, events, frames):
        """Add the recorded events the frame replay missed, at their best time.

        The frames are capped, so a segment between two saved frames can cut
        the corner past a pickup the live ship really touched: that pickup's
        effect would vanish from the replay. The launch's own record says it
        happened, so it is placed at the saved segment nearest its pickup.
        Events the replay reproduced anywhere in the launch are kept as they
        are, with their exact time - never doubled.
        """
        rec = self.records[self.index] if 0 <= self.index < len(self.records) else None
        recorded = self._recorded_pickup_events(rec)
        if not recorded or not frames:
            return events
        seen = {(e.get("kind"), center_key(e.get("center")))
                for e in events if isinstance(e, dict)}
        # Only events naming one of the level's own pickups: a damaged record
        # can list anything, and each one costs a scan of every segment.
        known = {center_key(getattr(p, "center", None))
                 for p in getattr(self, "_base_pickups", ()) or ()}
        out = list(events)
        for ev in recorded:
            kind = ev.get("kind")
            key = center_key(ev.get("center"))
            if kind not in TIMED_EVENT_KINDS or key is None or (kind, key) in seen:
                continue
            if kind != "shield_used" and key not in known:
                continue
            when = self._nearest_segment_time(frames, key, ev.get("t"))
            if when is None:
                continue
            synth = dict(ev)
            synth["t"] = when
            out.append(synth)
            seen.add((kind, key))
        try:
            out.sort(key=lambda e: float(e.get("t", 0.0)))
        except (TypeError, ValueError, OverflowError):
            pass
        return out

    def _consume_segment(self, p0, p1, seg_t=0.0):
        try:
            from ..pickups import check_pickups_segment

            class _Ctx:
                def __init__(self, obstacles):
                    self.obstacle_specs = list(obstacles)
                    self.obstacles = tuple(obstacles)
                    self.hull_radius = 0.0

            ctx = _Ctx(self._obstacles)
            events = check_pickups_segment(self._pickups, p0, p1, 0.0, ctx=ctx)
            if getattr(ctx, "obstacle_specs", None) is not None:
                self._obstacles = tuple(ctx.obstacle_specs)
            stamped = []
            for event in events or ():
                if isinstance(event, dict):
                    event = dict(event)
                    try:
                        event["t"] = float(seg_t)
                    except (TypeError, ValueError, OverflowError):
                        event["t"] = 0.0
                stamped.append(event)
            return stamped
        except Exception:
            return []

    def handle_event(self, event):
        if self.back_button.handle_event(event) == "click":
            self.audio.play("click")
            from .menu import MenuScene
            self.manager.switch(MenuScene(self.manager))
            return
        if self.prev_button.handle_event(event) == "click":
            self.audio.play("click")
            self.player.pause()
            self.paused = True
            self._load(self.index - 1)
        if self.next_button.handle_event(event) == "click":
            self.audio.play("click")
            self.player.pause()
            self.paused = True
            self._load(self.index + 1)
        if self.play_button.handle_event(event) == "click":
            self.audio.play("click")
            if self.records:
                frames = self.player.record.frames if self.player.record else []
                if frames and self.player.index >= len(frames) - 1:
                    self._seek_index(0)
                self.paused = False
        if self.pause_button.handle_event(event) == "click":
            self.audio.play("click")
            self.player.pause()
            self.paused = True
        if self.lab_button.handle_event(event) == "click":
            self.audio.play("click")
            self._open_in_lab()
            return
        if self.speed_btn_decrease.handle_event(event) == "click":
            self.audio.play("click")
            self.player.decrease_speed()
        if self.speed_btn_increase.handle_event(event) == "click":
            self.audio.play("click")
            self.player.increase_speed()
        # Bottom timeline (scrubber): click / drag to seek playback position.
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self._timeline_hit(getattr(event, "pos", None)):
                self._dragging_timeline = True
                self._timeline_dragging = True
                rect = self.timeline_rect
                frac = (event.pos[0] - rect.x) / max(1, rect.w)
                self._seek_time(frac)
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._dragging_timeline = False
            self._timeline_dragging = False
        if event.type == pygame.MOUSEMOTION:
            self._mouse_pos = event.pos
            if self._dragging_timeline or self._timeline_dragging:
                rect = self.timeline_rect
                frac = (event.pos[0] - rect.x) / max(1, rect.w)
                self._seek_time(frac)
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                from .menu import MenuScene
                self.manager.switch(MenuScene(self.manager))
            elif event.key == pygame.K_LEFT:
                self.player.pause()
                self.paused = True
                self.player.step(-1)
                self._seek_index(self.player.index)
            elif event.key == pygame.K_RIGHT:
                self.player.pause()
                self.paused = True
                self.player.step(1)
                self._seek_index(self.player.index)
            elif event.key == pygame.K_SPACE:
                if not self.records or not self._frame_times:
                    return
                if self.paused:
                    frames = self.player.record.frames if self.player.record else []
                    if frames and self.player.index >= len(frames) - 1:
                        self._seek_index(0)
                    self.paused = False
                else:
                    self.player.pause()
                    self.paused = True

    def update(self, dt):
        self._t += dt * self.player.speed
        if self.paused or not self.records:
            self._update_camera(dt)  # Update camera even when paused (for manual stepping)
            return
        # Clamp the advance like the live flight does (Flight.advance clamps
        # its accumulator to MAX_FRAME_DT): a long frame (font cache build,
        # GC, focus loss) must not jump playback ahead and skip footage.
        advance_dt = min(max(dt, 0.0), config.MAX_FRAME_DT)
        self._playback_time += advance_dt * self.player.speed
        self._sync_index_to_time()
        if self._frame_times and self._playback_time >= self._frame_times[-1]:
            self.player.pause()
            self.paused = True
        self._update_camera(dt)


# The module's own names, then names other modules reach through it
# (re-exports and late-bound lookups that pyflakes cannot see).
__all__ = [
    "ReplayScene",
    "draw_text",
    "trail_strokes",
    "get_level",
    "pygame",
]
