"""Replay scene drawing: field, section, ship, trail, and telemetry."""

import math
import sys
from bisect import bisect_left

import pygame

from .. import config, sprites
from ..config import px
from ..coordinate_readout import draw_coordinate_readout
from ..daily_level import is_daily_level
from ..data import SHIPS, level_number
from ..pickups import EXTRATIME_DURATION, SHIELD_DURATION, SHOCKWAVE_BLAST_RADIUS
from ..physics import PHASE_DURATION
from ..ui import fit_text, wrap_text
from . import ability_effects as afx
from . import pickup_effects as pfx
from .replay_data import START_MARKER_RADIUS_M, center_key, formula_texts, is_teleport, trail_strokes


def _rm():
    return sys.modules["vector_drift.scenes.replay"]


FORMULA_INVALID_NOTE = "Formula no longer valid: arrows hidden"


def draw_text(*a, **k):
    """Late-bound so tests can monkeypatch ``scenes.replay.draw_text``."""
    return _rm().draw_text(*a, **k)


def _ship_label(ship_id):
    """The recorded ship's shown name (Daybreak), or the stored id as it is."""
    ship = SHIPS.get(ship_id) if isinstance(ship_id, str) else None
    if ship is not None:
        return ship.name
    return str(ship_id) if ship_id else "--"


def _outcome_label(value):
    """The recorded outcome in the interface's language ("Outcome.REACHED" -> "ARRIVED").

    Older records stored ``str(Outcome.REACHED)`` ("Outcome.REACHED"), newer
    ones the member's own spelling; both resolve through the same table the
    flight screen uses, and an unknown value stays as recorded.
    """
    from ..i18n import translate
    from ..physics_core import Outcome
    from .game_layout import OUTCOME_TEXT

    text = str(value or "")
    token = text.rsplit(".", 1)[-1].lower()
    for member in Outcome:
        if token in (member.name.lower(), member.value):
            label = OUTCOME_TEXT.get(member) or ("ARRIVED" if member is Outcome.REACHED
                                                else member.name)
            return translate(label)
    return text or "--"


class ReplayRenderMixin:

    def _current_frame(self):
        frames = self.player.record.frames if self.player.record else []
        if not frames:
            return None
        index = max(0, min(len(frames) - 1, self.player.index))
        if index >= len(frames) - 1:
            return frames[index].to_dict()

        first, second = frames[index], frames[index + 1]
        first_time, second_time = self._frame_times[index:index + 2]
        if second_time <= first_time:
            return first.to_dict()
        fraction = (self._playback_time - first_time) / (second_time - first_time)
        if second.warp and fraction < 1.0:
            return first.to_dict()
        fraction = max(0.0, min(1.0, fraction))
        frame = {
            key: float(getattr(first, key)) +
                 (float(getattr(second, key)) - float(getattr(first, key))) * fraction
            for key in ("t", "x", "y", "vx", "vy", "fx", "fy")
        }
        if second.warp and fraction >= 1.0:
            frame["warp"] = True
        return frame

    @staticmethod
    def _frame_xy(frame):
        if hasattr(frame, "x"):
            return float(frame.x), float(frame.y)
        return float(frame.get("x", 0.0)), float(frame.get("y", 0.0))

    def _checkpoint_taken(self):
        """The launch reached its checkpoint and playback is at that moment."""
        if "REACHED" not in str(self.records[self.index].get("outcome", "")):
            return False
        frames = self.player.record.frames if self.player.record else []
        return bool(frames) and self.player.index >= len(frames) - 1

    def _level_label(self, rec):
        """'9 · section 2/2' on multi-section levels, just the level number otherwise.

        A daily replay shows its day ("Daily 2026-11-19"), never the id 900.

        The number shown on the level select, not the saved id (a random
        level is saved under its own id, 998 or 999).
        """
        level_id = rec.get("level_id")
        if is_daily_level(level_id):
            return f"Daily {rec.get('daily_day')}"
        try:
            label = str(level_number(int(level_id)))
        except (TypeError, ValueError):
            label = "--" if level_id is None else str(level_id)
        if self._section_total > 1:
            from ..i18n import translate
            label += " · " + str(translate(
                f"Section {self._section_index + 1} / {self._section_total}"))
        return label

    @staticmethod
    def _fade(color, progress):
        """The colour dimmed towards the background (the text fades out with it)."""
        try:
            p = max(0.0, min(1.0, float(progress)))
            return tuple(max(0, min(255, round(c + (b - c) * p)))
                        for c, b in zip(color, config.BG))
        except (TypeError, ValueError, OverflowError):
            return color

    def _pickup_radii(self):
        """center key -> radius of the record's own pickups, built once.

        _pickup_effects asks for a radius per event on every drawn frame; a
        scan of every pickup each time made drawing quadratic in their count.
        """
        base = getattr(self, "_base_pickups", ()) or ()
        cache = getattr(self, "_pickup_radius_cache", None)
        if cache is None or cache[0] is not base:
            radii = {}
            for pickup in base:
                try:
                    radii.setdefault(center_key(pickup.center), float(pickup.radius))
                except (TypeError, ValueError, AttributeError):
                    continue
            cache = (base, radii)
            self._pickup_radius_cache = cache
        return cache[1]

    def _pickup_radius(self, center):
        """Radius (m) of the pickup at ``center`` (an event only names its centre)."""
        return self._pickup_radii().get(center_key(center), pfx.DEFAULT_RADIUS_M)

    def _pickup_effects(self, frame):
        """The live pickup effects rebuilt at the playback position.

        Every effect is derived from the re-simulated events (each stamped
        with the time it happened) and the playback time, so seeking shows
        exactly the effects of that moment and seeking back shows them again.
        Presentation only: nothing here changes the run or awards anything.
        """
        effects = pfx.PickupEffects()
        events = getattr(self, "_pickup_sync_events", ())
        if not events:
            return effects
        # The playback clock, not the frame's own time: events are stamped
        # with it, and a record with repeated times (Time Freeze) plays on an
        # index-based fallback timeline (see replay_timeline._make_frame_times).
        now = getattr(self, "_playback_time", None)
        try:
            now = (float(frame.get("t", 0.0)) if isinstance(frame, dict) else 0.0) if now is None else float(now)
        except (TypeError, ValueError):
            return effects
        if not math.isfinite(now):
            return effects
        for event in events:
            if not isinstance(event, dict):
                continue
            kind = event.get("kind")
            try:
                age = now - float(event.get("t", 0.0))
            except (TypeError, ValueError, OverflowError):
                continue
            if age < 0.0:
                continue
            raw_center = event.get("center", (0.0, 0.0))
            try:
                center = (float(raw_center[0]), float(raw_center[1]))
            except (TypeError, ValueError, IndexError, KeyError, OverflowError):
                continue
            radius = self._pickup_radius(center)
            if kind in ("shockwave", "shield") and age < pfx.BURST_S:
                blast = 0.0
                if kind == "shockwave":
                    try:
                        blast = float(event.get("blast_radius", SHOCKWAVE_BLAST_RADIUS))
                    except (TypeError, ValueError, OverflowError):
                        blast = SHOCKWAVE_BLAST_RADIUS
                    if not math.isfinite(blast) or blast <= 0.0:
                        blast = SHOCKWAVE_BLAST_RADIUS
                effects.effects.append(pfx.PickupEffect(
                    "burst", kind, pfx.BURST_S, center=center, radius=radius,
                    blast_radius=blast, age=age))
            elif kind == "money" and age < pfx.FLY_S:
                try:
                    amount = int(event.get("amount", config.MONEY_PICKUP_VALUE))
                except (TypeError, ValueError, OverflowError):
                    amount = config.MONEY_PICKUP_VALUE
                effects.effects.append(pfx.PickupEffect(
                    "fly", kind, pfx.FLY_S, center=center, target=pfx.COINS,
                    text=f"+{amount}", color=pfx.MONEY_COLOR, amount=amount, age=age))
            elif kind == "extratime" and age < pfx.FLY_S:
                try:
                    seconds = float(event.get("extratime_duration", EXTRATIME_DURATION))
                except (TypeError, ValueError, OverflowError):
                    seconds = EXTRATIME_DURATION
                if not math.isfinite(seconds) or seconds <= 0.0:
                    seconds = EXTRATIME_DURATION
                effects.effects.append(pfx.PickupEffect(
                    "fly", kind, pfx.FLY_S, center=center, target=pfx.TIMER,
                    text=f"+{round(seconds, 2):g}", color=pfx.EXTRATIME_COLOR,
                    amount=seconds, age=age))
            elif kind == "life" and age < pfx.LIFE_S:
                effects.effects.append(pfx.PickupEffect(
                    "life", kind, pfx.LIFE_S, center=center, radius=radius, age=age))
            elif kind == "unbound" and age < pfx.EDGE_S:
                effects.effects.append(pfx.PickupEffect(
                    "edge", kind, pfx.EDGE_S,
                    bounds=(config.WORLD_HALF_W, config.WORLD_HALF_H), age=age))
        return effects

    def _draw_pickup_fx(self, surface, frame, kinds=None):
        """The pickup effects drawn on the map at the playback spot.

        Mirrors GameScene._draw_pickup_fx: a burst (with the shockwave's blast
        range), a floating life or the map edge flashing. ``kinds`` limits it
        to some pickup kinds (None: every kind).
        """
        vp = self._viewport
        for effect in self._pickup_effects(frame).effects:
            if effect.style == "fly" or (kinds is not None and effect.kind not in kinds):
                continue
            try:
                if effect.style == "burst":
                    center = vp.to_screen(*effect.center)
                    if effect.kind == "shockwave" and effect.blast_radius > 0:
                        sprites.draw_shockwave_blast(
                            surface, center, vp.length(effect.blast_radius),
                            self._t, effect.progress)
                    sprites.draw_pickup_burst(surface, center, vp.length(effect.radius),
                                              self._t, effect.kind, effect.progress,
                                              grow=pfx.BURST_SCALE)
                elif effect.style == "life":
                    sprites.draw_checkpoint_life(
                        surface, vp.to_screen(*effect.center),
                        vp.length(effect.radius * pfx.LIFE_RADIUS_SCALE), self._t,
                        self._ship, fade=effect.progress)
                elif effect.style == "edge":
                    self._draw_edge_flash(surface, effect)
            except (pygame.error, TypeError, ValueError, OverflowError, MemoryError):
                pass

    def _draw_edge_flash(self, surface, effect):
        """Unbound: a bright frame moves out onto the map edge and fades."""
        from .game_layout import UNBOUND_EDGE

        hx, hy = effect.bounds
        vp = self._viewport
        left, top = vp.to_screen(-hx, hy)
        right, bottom = vp.to_screen(hx, -hy)
        p = effect.progress
        width = max(2, px(pfx.EDGE_FLASH_WIDTH))
        inset = width / 2 + px(pfx.EDGE_FLASH_IN) * (1.0 - p)
        plot = pygame.Rect(vp.rect)
        frame = pygame.Rect(round(left + inset - plot.x), round(top + inset - plot.y),
                            round(right - left - 2 * inset), round(bottom - top - 2 * inset))
        if frame.w <= 0 or frame.h <= 0:
            return
        layer = pygame.Surface(plot.size, pygame.SRCALPHA)
        pygame.draw.rect(layer, (*UNBOUND_EDGE, round(255 * (1.0 - p))), frame, width)
        surface.blit(layer, plot.topleft)

    def _draw_fly_texts(self, surface, frame, kinds=None):
        """The "+N" texts of taken pickups, rising and fading from the pickup.

        The replay has no live HUD to fly to, so the text rises from where the
        pickup was instead (same colour and size as the live game). ``kinds``
        limits it to some pickup kinds (None: every kind).
        """
        vp = self._viewport
        for effect in self._pickup_effects(frame).effects:
            if effect.style != "fly" or (kinds is not None and effect.kind not in kinds):
                continue
            try:
                cx, cy = vp.to_screen(*effect.center)
                if not (math.isfinite(cx) and math.isfinite(cy)):
                    continue
                p = effect.progress
                draw_text(surface, effect.text, (cx, cy - px(30) * p), pfx.FLY_TEXT_SIZE,
                          self._fade(effect.color, p), kind="bold", anchor="center")
            except (pygame.error, TypeError, ValueError, OverflowError):
                continue

    @staticmethod
    def _event_spot(event):
        """The recorded (x, y) of an ability event, or None if unreadable."""
        try:
            spot = (float(event.get("x", 0.0)), float(event.get("y", 0.0)))
        except (TypeError, ValueError, OverflowError):
            return None
        return spot if all(math.isfinite(v) for v in spot) else None

    def _playback_time_of(self, flight_time, spot=None):
        """A recorded flight time on the playback clock.

        The clocks agree on ordinary records. A Time Freeze record repeats
        frame times and plays on an index-based fallback timeline
        (replay_timeline._make_frame_times), so the frame at that flight
        time is looked up - nearest to ``spot`` when several frames share
        the stamp - and its playback time returned.
        """
        try:
            flight_time = float(flight_time)
        except (TypeError, ValueError, OverflowError):
            return 0.0
        frames = self.player.record.frames if self.player.record else []
        frame_times = getattr(self, "_frame_times", None) or []
        times = getattr(self, "_frame_ts", None)
        if (not frames or times is None or len(times) != len(frames)
                or len(frame_times) != len(frames)
                or not getattr(self, "_index_clock", False)):
            return flight_time
        index = min(bisect_left(times, flight_time), len(times) - 1)
        if spot is not None and times[index] == flight_time:
            # Repeated stamps (Time Freeze): only the position tells the
            # frames apart, so take the one nearest where the ability fired.
            best, best_dist = index, None
            i = index
            while i < len(times) and times[i] == flight_time:
                try:
                    dx = float(getattr(frames[i], "x", 0.0)) - spot[0]
                    dy = float(getattr(frames[i], "y", 0.0)) - spot[1]
                    dist = dx * dx + dy * dy
                except (TypeError, ValueError, OverflowError):
                    dist = float("inf")
                if best_dist is None or dist < best_dist:
                    best, best_dist = i, dist
                i += 1
            index = best
        return frame_times[index]

    def _duration_scale(self):
        """Playback seconds covered by one recorded second of an effect.

        Ordinary records play at 1x. A Time Freeze record plays on the
        index-based fallback timeline at config.FPS per kept frame, so a
        live duration is stretched by how many flight seconds one kept
        frame covers (replay_timeline._playback_clock, set in _load).
        """
        return getattr(self, "_playback_scale", 1.0)

    def _shield_intervals(self):
        """The [start, end) windows in which the shield protects the ship.

        Mirrors the live shield: a shield pickup (or a Shield Pulse ability)
        protects for its duration from the moment it is taken, and the first
        bumper / map edge uses it up (the record's shield_used event).
        Rebuilt from the events, so seeking shows the same bubble again and
        nothing before the shield was taken.
        """
        entries = []                            # (time, duration, replaces)
        scale = self._duration_scale()          # freeze records play slower
        for event in getattr(self, "_pickup_sync_events", ()) or ():
            if not isinstance(event, dict):
                continue
            kind = event.get("kind")
            if kind not in ("shield", "shield_used"):
                continue
            try:
                when = float(event.get("t", 0.0))
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(when):
                continue
            duration = 0.0                       # shield_used: used up
            if kind == "shield":
                try:
                    duration = float(event.get("shield_duration", SHIELD_DURATION))
                except (TypeError, ValueError, OverflowError):
                    duration = SHIELD_DURATION
                if not math.isfinite(duration) or duration <= 0.0:
                    duration = SHIELD_DURATION
            entries.append((when, duration * scale, True))
        for event in getattr(self, "_ability_events", ()) or ():
            if not isinstance(event, dict) or event.get("ability") != "ability_shield_pulse":
                continue
            try:
                when = float(event.get("t", 0.0))
            except (TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(when):
                # Shield Pulse extends an active shield instead of replacing it.
                # The event's flight time is put on the playback clock, which
                # is what the bubble is tested against (they differ only on
                # Time Freeze records).
                entries.append((self._playback_time_of(when, self._event_spot(event)),
                                SHIELD_DURATION * scale, False))
        # At one timestamp a break happens before the next shield starts: a
        # kept frame can hold both, and in the flight the break came first.
        entries.sort(key=lambda entry: (entry[0], entry[1] > 0.0))
        intervals = []
        start = end = None
        for when, duration, replaces in entries:
            if duration > 0.0:
                if end is not None:
                    intervals.append((start, min(end, when)))
                new_end = when + duration
                if not replaces and end is not None and end > when:
                    new_end = max(end, new_end)
                start, end = when, new_end
            elif end is not None and when < end:  # the shield was used up
                intervals.append((start, when))
                start = end = None
        if end is not None:
            intervals.append((start, end))
        return [(s, e) for s, e in intervals if e > s]

    def _shield_active(self, now):
        """Is the shield protecting the ship at playback time ``now``?"""
        try:
            now = float(now)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(now):
            return False
        return any(start <= now < end for start, end in self._shield_intervals())

    def _draw_shield_fx(self, surface, ship_pos, now):
        """The shield bubble around the ship, like the live game draws it."""
        if not self._shield_active(now):
            return
        try:
            sprites.draw_shield(surface, ship_pos,
                                0.6 * self._viewport.length(self._ship.length), self._t)
        except (pygame.error, TypeError, ValueError, OverflowError):
            pass

    def _phase_intervals(self):
        """The [start, end) windows in which Phase Shift protects the ship.

        The live flight keeps ``phase_remaining`` for PHASE_DURATION seconds
        after each use (overlapping uses extend it) and draws the phase aura
        around the ship meanwhile. The replay rebuilds the same windows from
        the recorded ability events, so seeking shows the aura again.
        """
        starts = []
        scale = self._duration_scale()          # freeze records play slower
        for event in getattr(self, "_ability_events", ()) or ():
            if not isinstance(event, dict) or event.get("ability") != "ability_phase":
                continue
            try:
                when = float(event.get("t", 0.0))
            except (TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(when):
                starts.append(self._playback_time_of(when, self._event_spot(event)))
        intervals = []
        for when in sorted(starts):
            end = when + PHASE_DURATION * scale
            if intervals and when <= intervals[-1][1]:
                # phase_remaining = max(remaining, duration): uses merge.
                intervals[-1] = (intervals[-1][0], max(intervals[-1][1], end))
            else:
                intervals.append((when, end))
        return intervals

    def _phase_active(self, now):
        """Is Phase Shift protecting the ship at playback time ``now``?"""
        try:
            now = float(now)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(now):
            return False
        return any(start <= now < end for start, end in self._phase_intervals())

    def _draw_phase_fx(self, surface, ship_pos, now):
        """The phase aura around the ship, like the live game draws it."""
        if not self._phase_active(now):
            return
        try:
            sprites.draw_phase(surface, ship_pos,
                               0.65 * self._viewport.length(self._ship.length), self._t)
        except (pygame.error, TypeError, ValueError, OverflowError):
            pass

    def _draw_ability_fx(self, surface, frame):
        """The flashes of the abilities that were used, at the playback spot.

        The effects are rebuilt from the recorded events every frame, so the
        playback shows exactly the flashes that belong to its position (and
        seeking back and forth shows them again).
        """
        events = getattr(self, "_ability_events", None)
        if not events:
            return
        try:
            now = float(frame.get("t", 0.0)) if isinstance(frame, dict) else 0.0
        except (TypeError, ValueError):
            now = 0.0
        effects = afx.effects_at(events, now)
        if not effects:
            return
        try:
            afx.draw_effects(surface, effects, self._viewport.to_screen,
                             self._viewport.length, self._t)
        except (pygame.error, TypeError, ValueError, OverflowError, MemoryError):
            pass

    def _trail_strokes(self, frames, end):
        """trail_strokes(frames[:end]), extended as playback advances.

        Drawing runs every frame and a record can hold thousands of frames:
        splitting the whole trail again each time made a replay quadratic in
        its length. The frames of a record only grow while it plays, so the
        strokes are kept and only the new frames are split. A seek backwards
        (or another record) starts over.
        """
        cache = self._trail_cache
        if cache is None or cache[0] is not frames or end < cache[1]:
            strokes, done = [], 0
        else:
            strokes, done = cache[2], cache[1]
        new = frames[done:end]
        if new:
            if strokes:
                # Overlap by the last frame: the splitter then says whether
                # the first new frame continues that stroke or starts one.
                chunk = trail_strokes([strokes[-1][-1], *new])
                if len(chunk[0]) > 1:
                    strokes[-1] = chunk[0]
                strokes.extend(chunk[1:])
            else:
                strokes = trail_strokes(new)
        self._trail_cache = (frames, end, strokes)
        return strokes

    def draw(self, surface):
        surface.fill(config.BG)
        if self._viewport is None:
            self._draw_panel(surface)
            self._draw_buttons(surface)
            return

        plot = pygame.Rect(self._viewport.rect)
        surface.blit(self._bg, plot.topleft)
        if self.records and self._field_layer is not None:
            surface.blit(self._field_layer, plot.topleft)
        surface.blit(self._labels, plot.topleft)

        if not self.records:
            self._draw_empty_plot(surface)
            self._draw_panel(surface)
            self._draw_buttons(surface)
            return

        prev_clip = surface.get_clip()
        try:
            surface.set_clip(plot)
        except pygame.error:
            prev_clip = None

        # Same look as the game: from section 2 on the start is the checkpoint
        # just reached; every target but the last section's is a checkpoint.
        launch = self._viewport.to_screen(*self._start)
        if self._section_index > 0:
            sprites.draw_checkpoint(surface, launch, self._viewport.length(self._start_checkpoint_radius),
                                    self._t, self._ship)
        else:
            sprites.draw_start_marker(surface, launch, self._viewport.length(START_MARKER_RADIUS_M), self._t)
        target = self._viewport.to_screen(*self._target_center)
        target_r = self._viewport.length(self._target_radius)
        if self._section_index < self._section_total - 1:
            sprites.draw_checkpoint(surface, target, target_r, self._t, self._ship)
            if not self._checkpoint_taken():
                sprites.draw_checkpoint_life(surface, target, target_r, self._t, self._ship)
        else:
            sprites.draw_target(surface, target, target_r, self._t)

        self._sync_pickups_to_current()

        for obstacle in self._obstacles:
            sprites.draw_obstacle(surface, self._viewport.to_screen(*obstacle.center),
                                  self._viewport.length(obstacle.radius), self._t,
                                  kind=getattr(obstacle, "kind", "bumper"),
                                  seed=(obstacle.center, obstacle.radius))

        for pickup in self._pickups:
            if getattr(pickup, "consumed", False):
                continue
            sprites.draw_pickup(surface, self._viewport.to_screen(*pickup.center),
                                self._viewport.length(pickup.radius), self._t,
                                kind=pickup.kind)

        for i, hole in enumerate(self._holes, start=1):
            try:
                bc = hole.black_center if hasattr(hole, "black_center") else hole[0]
                wc = hole.white_center if hasattr(hole, "white_center") else hole[1]
                r = getattr(hole, "radius", 0.5)
                sprites.draw_hole(surface, self._viewport.to_screen(*bc), self._viewport.length(r),
                                  self._t, kind="black", pair_index=i)
                sprites.draw_hole(surface, self._viewport.to_screen(*wc), self._viewport.length(r),
                                  self._t, kind="white", pair_index=i)
                for center, color in ((bc, config.TEXT), (wc, config.OUTLINE)):
                    sp = self._viewport.to_screen(*center)
                    draw_text(surface, str(i), sp, 12, color, kind="bold", anchor="center")
            except Exception:
                pass

        frames = self.player.record.frames if self.player.record else []
        end = max(0, min(self.player.index + 1, len(frames)))
        cur = self._current_frame() or {}
        append_cur = bool(
            cur and self.player.index < len(frames) - 1
            and self._playback_time > self._frame_times[self.player.index]
            and not (frames[self.player.index + 1].warp
                     and cur.get("x") == frames[self.player.index].x
                     and cur.get("y") == frames[self.player.index].y))
        strokes = self._trail_strokes(frames, end)
        for i, stroke in enumerate(strokes):
            join_cur = (append_cur and i == len(strokes) - 1
                        and not is_teleport(stroke[-1], cur))
            points = [*stroke, cur] if join_cur else stroke
            if len(points) < 2:
                continue
            pts = [self._viewport.to_screen(*self._frame_xy(f)) for f in points]
            try:
                pygame.draw.lines(surface, config.TRAIL, False, pts, max(1, px(2)))
            except pygame.error:
                pass

        if cur:
            x, y = cur.get("x", 0.0), cur.get("y", 0.0)
            vx, vy = cur.get("vx", 0.0), cur.get("vy", 0.0)
            fx, fy = cur.get("fx", 0.0), cur.get("fy", 0.0)
            ship_pos = self._viewport.to_screen(x, y)
            if math.hypot(vx, vy) > 1e-6:
                heading = math.atan2(vy, vx)
            elif math.hypot(fx, fy) > 1e-9:
                heading = math.atan2(fy, fx)
            else:
                heading = 0.0
            try:
                sprites.draw_vector(surface, ship_pos, (vx, vy), config.VELOCITY_VEC)
                sprites.draw_vector(surface, ship_pos, (fx, fy), config.FORCE_VEC)
            except pygame.error:
                pass
            self._draw_pickup_fx(surface, cur)
            sprites.draw_ship(surface, ship_pos, heading, self._viewport.length(self._ship.length), self._ship)
            self._draw_shield_fx(surface, ship_pos, self._playback_time)
            self._draw_phase_fx(surface, ship_pos, self._playback_time)
            self._draw_ability_fx(surface, cur)
            self._draw_fly_texts(surface, cur)

        if prev_clip is not None:
            try:
                surface.set_clip(prev_clip)
            except pygame.error:
                pass

        rec = self.records[self.index]
        self._draw_plot_header(surface, rec)
        if not (self._dragging_timeline or self._timeline_dragging):
            # The replay's map is a coordinate graph: (x, y) under the mouse.
            draw_coordinate_readout(surface, getattr(self, "_mouse_pos", (-1, -1)),
                                    self._viewport)

        self._draw_panel(surface)
        # Bottom timeline: card, track, playhead, event marks and time labels.
        self._draw_timeline(surface)
        self._draw_buttons(surface)

    # --- the control panel and the plot chrome --------------------------------
    # The panel mirrors the game's left HUD: dim label on the left, the value
    # right-aligned (mono for numbers), an accent tick beside each section label.

    @staticmethod
    def _fmt_num(value, spec=".2f", fallback="--"):
        """A number for the readout; anything unreadable shows ``fallback``."""
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return fallback
        return format(number, spec) if math.isfinite(number) else fallback

    @staticmethod
    def _outcome_color(rec):
        """Green for an arrival, amber for a miss, dim for an abort."""
        text = str(rec.get("outcome", "") if isinstance(rec, dict) else "").upper()
        if "REACHED" in text:
            return config.SUCCESS
        if "TIMEOUT" in text or "TIME" in text:
            return config.WARNING
        if "ABORT" in text:
            return config.TEXT_DIM
        return config.TEXT

    @staticmethod
    def _draw_divider(surface, y):
        pygame.draw.line(surface, config.PANEL_EDGE, (px(18), px(y)),
                         (config.PANEL_W - px(18), px(y)), max(1, px(1)))

    @staticmethod
    def _section_label(surface, text, y):
        pygame.draw.rect(surface, config.ACCENT,
                         pygame.Rect(px(18), px(y - 6), px(3), px(12)),
                         border_radius=px(1))
        draw_text(surface, text, (px(28), px(y)), 12, config.TEXT_DIM,
                  kind="bold", anchor="midleft")

    def _meta_row(self, surface, y, label, value, color=config.TEXT):
        draw_text(surface, label, (px(18), px(y)), 13, config.TEXT_DIM, anchor="midleft")
        # The values are UI text (a level label, a ship name, an outcome):
        # translate them like any label, then fit them beside the row's label.
        fitted = fit_text(value, config.PANEL_W - px(36) - px(80), 13)
        draw_text(surface, fitted, (config.PANEL_W - px(18), px(y)), 13, color,
                  anchor="midright", translate=False)     # already translated by fit_text

    def _telemetry_row(self, surface, y, label, value, color=config.TEXT):
        draw_text(surface, label, (px(18), px(y)), 13, config.TEXT_DIM, anchor="midleft")
        # A corrupted record can hold an enormous number: never let it spill
        # over the plot.
        fitted = fit_text(value, config.PANEL_W - px(36) - px(56), 13, "mono",
                          translate=False)
        draw_text(surface, fitted, (config.PANEL_W - px(18), px(y)), 13, color,
                  kind="mono", anchor="midright")

    def _draw_panel(self, surface):
        """The left control column: record header, metadata, telemetry, formula, speed."""
        panel = pygame.Rect(0, 0, config.PANEL_W, config.WINDOW_H)
        pygame.draw.rect(surface, config.PANEL_BG, panel)
        pygame.draw.line(surface, config.PANEL_EDGE, (config.PANEL_W - 1, 0),
                         (config.PANEL_W - 1, config.WINDOW_H), max(1, px(1)))

        pygame.draw.rect(surface, config.ACCENT,
                         pygame.Rect(px(18), px(22), px(4), px(24)), border_radius=px(2))
        draw_text(surface, "REPLAY" if self.records else "REPLAYS",
                  (px(30), px(34)), 22, config.TEXT, kind="bold", anchor="midleft")

        count = f"{self.index + 1} / {len(self.records)}" if self.records else "0 / 0"
        draw_text(surface, count, (config.PANEL_W // 2, px(82)), 15,
                  config.ACCENT if self.records else config.TEXT_FAINT,
                  kind="bold", anchor="center")

        self._draw_divider(surface, 120)

        rec = self.records[self.index] if self.records else {}
        rows = [
            ("Level", self._level_label(rec) if self.records else "--"),
            ("Ship", _ship_label(rec.get("ship_id")) if self.records else "--"),
            ("Outcome", _outcome_label(rec.get("outcome")) if self.records else "--"),
        ]
        y = 140
        for label, value in rows:
            self._meta_row(surface, y, label, value,
                           self._outcome_color(rec) if label == "Outcome" else config.TEXT)
            y += 22

        self._draw_divider(surface, 210)
        self._section_label(surface, "TELEMETRY", 226)

        cur = self._current_frame() or {}
        total = self._frame_times[-1] if self._frame_times else None
        time_text = (f"{self._fmt_num(self._playback_time)} / {self._fmt_num(total)} s"
                     if total is not None else "-- / -- s")
        telemetry = [
            ("Time", time_text, config.TEXT),
            ("Position", f"({self._fmt_num(cur.get('x'))}, {self._fmt_num(cur.get('y'))}) m",
             config.TEXT),
            ("Velocity", f"({self._fmt_num(cur.get('vx'))}, {self._fmt_num(cur.get('vy'))}) m/s",
             config.VELOCITY_VEC),
            ("Force", f"({self._fmt_num(cur.get('fx'))}, {self._fmt_num(cur.get('fy'))}) N",
             config.FORCE_VEC),
        ]
        y = 250
        for label, value, color in telemetry:
            self._telemetry_row(surface, y, label, value, color)
            y += 24

        draw_text(surface, "Force formula", (px(18), px(342)), 13, config.TEXT_DIM,
                  anchor="midleft")
        box = pygame.Rect(px(18), px(356), config.PANEL_W - px(36), px(52))
        pygame.draw.rect(surface, config.BG, box, border_radius=px(5))
        pygame.draw.rect(surface, config.PANEL_EDGE, box, width=max(1, px(1)),
                         border_radius=px(5))
        fx_text, fy_text = formula_texts(rec)
        from ..i18n import verbatim
        # The formulas were typed by the player: show them exactly as saved,
        # one component per row so each gets the full width.
        for i, (tag, text) in enumerate((("Fx", fx_text), ("Fy", fy_text))):
            row_y = box.y + px(14) + i * px(24)
            draw_text(surface, tag, (box.x + px(8), row_y), 11, config.TEXT_FAINT,
                      kind="mono", anchor="midleft")
            if text:
                formula = fit_text(verbatim(text), box.w - px(42), 12, "mono",
                                   translate=False)
                draw_text(surface, formula, (box.x + px(34), row_y), 12, config.TEXT,
                          kind="mono", anchor="midleft")
            else:
                draw_text(surface, "--", (box.x + px(34), row_y), 12, config.TEXT_FAINT,
                          kind="mono", anchor="midleft")
        if getattr(self, "_formula_invalid", False):
            draw_text(surface, FORMULA_INVALID_NOTE, (px(40), px(418)), 13, config.WARNING,
                      anchor="midleft")

        draw_text(surface, "Playback speed", (px(18), px(448)), 13, config.TEXT_DIM,
                  anchor="midleft")
        value_box = self.speed_value_rect
        pygame.draw.rect(surface, config.BG, value_box, border_radius=px(4))
        pygame.draw.rect(surface, config.PANEL_EDGE, value_box, width=max(1, px(1)),
                         border_radius=px(4))
        draw_text(surface, f"{self.player.speed:.1f}×", value_box.center, 16, config.TEXT,
                  kind="bold", anchor="center")

        hint = "Space: play/pause   Left/Right: step   Play resumes from current position"
        for i, line in enumerate(wrap_text(hint, 11, px(284))[:3]):
            draw_text(surface, line, (px(18), px(650 + i * 15)), 11, config.TEXT_FAINT,
                      anchor="midleft")

    def _draw_plot_header(self, surface, rec):
        """The level and outcome of the shown record, top right over the plot."""
        x = config.WINDOW_W - px(24)
        draw_text(surface, self._level_label(rec), (x, px(16)), 13, config.TEXT_DIM,
                  anchor="topright")
        draw_text(surface, _outcome_label(rec.get("outcome")), (x, px(34)), 13,
                  self._outcome_color(rec), kind="bold", anchor="topright")

    def _draw_empty_plot(self, surface):
        """A friendly card over the map when no launch has been recorded yet."""
        left = config.PANEL_W
        area = pygame.Rect(left, 0, config.WINDOW_W - left, config.WINDOW_H)
        card = pygame.Rect(0, 0, px(440), px(180))
        card.center = area.center
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(10))
        pygame.draw.rect(surface, config.PANEL_EDGE, card, width=max(1, px(1)),
                         border_radius=px(10))
        cx, cy = card.centerx, card.y + px(52)
        pygame.draw.circle(surface, config.ACCENT, (cx, cy), px(24),
                           width=max(2, px(2)))
        pygame.draw.polygon(surface, config.ACCENT, [
            (cx - px(7), cy - px(11)), (cx - px(7), cy + px(11)), (cx + px(12), cy)])
        draw_text(surface, "REPLAYS", (card.centerx, card.y + px(98)), 24, config.TEXT,
                  kind="bold", anchor="center")
        draw_text(surface, "No launch records saved yet.",
                  (card.centerx, card.y + px(132)), 14, config.TEXT_DIM, anchor="center")

    def _draw_buttons(self, surface):
        playing = bool(self.records) and not self.paused
        # The action that fits the state is the highlighted one.
        self.play_button.style = "plain" if playing else "primary"
        self.pause_button.style = "primary" if playing else "plain"
        for button in (self.back_button, self.prev_button, self.next_button,
                       self.lab_button, self.play_button, self.pause_button,
                       self.speed_btn_decrease, self.speed_btn_increase):
            button.draw(surface)
