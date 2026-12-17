"""One side of a LAN Match: the duel's flight rules, without the meta-game.

A versus player keeps the real rules of a solo run - the deterministic
physics, multi-screen sections and checkpoints, lives, pickups, time limits
per launch - but nothing that belongs to the single-player meta-game: no
coins, XP, achievements, hints, solver, abilities, replays or saved
progress.  A match is about writing the field that gets the ship home
fastest.

``VersusPlayer`` runs the local side (its formulas, its flight, its lives);
``OpponentView`` mirrors the other side from the snapshots it sends.
"""

from __future__ import annotations

import math
from dataclasses import replace

from .data import level_holes, section_count, section_level
from .expr_parser import diagnose_expression
from .level_presets import is_dynamic_level
from .physics import Flight, ForceField, Outcome
from .pickups import PickupState
from .versus_match import CLEARED, ELIMINATED, FLIGHT, SETUP, Snapshot

# Pickups that come back at the start of every life (as in a solo run).
RESPAWN_EVERY_LIFE = ("unbound", "shield")

OUTCOME_TEXT = {
    Outcome.TIMEOUT: "TIME UP",
    Outcome.OUT_OF_BOUNDS: "OUT OF BOUNDS",
    Outcome.DIVERGED: "DIVERGED",
    Outcome.ABORTED: "ABORTED",
}


class VersusPlayer:
    """The local side of a match: formulas, flight, sections and lives."""

    def __init__(self, full_level, seat):
        self.full_level = full_level
        self.seat = int(seat)
        self.max_lives = int(full_level.lives)
        self.lives = self.max_lives
        self.section_index = 0
        self.fx_text = ""
        self.fy_text = ""
        self.field = ForceField()
        self.valid = True
        self.errors = [None, None]
        self.phase = SETUP
        self.flight = None
        self.attempts = 0
        self.launch_pos = tuple(full_level.start)
        self.level = full_level
        self.pickups = []
        self.holes = []
        self.heading = 0.0
        self.ship = None
        self._load_section(0)

    def bind_ship(self, ship):
        """The ship both sides fly on this map (same level, same skin)."""
        self.ship = ship

    # ------------------------------------------------------------------ setup
    @property
    def section_total(self):
        return section_count(self.full_level)

    @property
    def section(self):
        """The current screen index (the same name OpponentView reports)."""
        return self.section_index

    @property
    def on_last_section(self):
        return self.section_index >= self.section_total - 1

    @property
    def position(self):
        flight = self.flight
        if flight is not None:
            return float(flight.x), float(flight.y)
        return tuple(self.launch_pos)

    @property
    def time_left(self):
        if self.flight is None:
            return self.level.time_limit
        return max(0.0, self.flight.time_left)

    def trail_points(self):
        return [] if self.flight is None else list(self.flight.trail)

    def _load_section(self, index):
        self.section_index = index
        self.level = section_level(self.full_level, index)
        self.pickups = [PickupState.from_spec(s) for s in getattr(self.level, "pickups", ()) or ()]
        self.holes = list(level_holes(self.level))
        self.destroyed = set()          # rock centers this run's shockwaves removed
        self.launch_pos = tuple(self.level.start)
        self.flight = None
        self.heading = self._heading_to_target()

    def _heading_to_target(self):
        tx = self.level.target_center[0] - self.launch_pos[0]
        ty = self.level.target_center[1] - self.launch_pos[1]
        return math.atan2(ty, tx)

    # ------------------------------------------------------------------ formulas
    def set_formulas(self, fx, fy):
        """The editor changed: keep the text and check it."""
        fx, fy = str(fx or ""), str(fy or "")
        if (fx, fy) == (self.fx_text, self.fy_text):
            return self.valid
        self.fx_text, self.fy_text = fx, fy
        return self.validate()

    def validate(self):
        """Re-check both formulas at the launch point (no parameters in versus)."""
        fx, fx_err, fx_pos = diagnose_expression(self.fx_text)
        fy, fy_err, fy_pos = diagnose_expression(self.fy_text)
        errors = [(fx_err, fx_pos) if fx_err else None,
                  (fy_err, fy_pos) if fy_err else None]
        valid = fx is not None and fy is not None
        if valid:
            try:
                field = ForceField.from_exprs(fx, fy)
            except (ArithmeticError, ValueError, TypeError, OverflowError):
                field = None
            if field is None:
                valid = False
                errors = [("Invalid force field", 0), None]
            else:
                x, y = self.launch_pos
                bad = field.invalid_components(x, y)
                if bad:
                    if field.excessive_components(x, y):
                        msg = "Number too large at launch point"
                    else:
                        msg = f"Undefined at launch point ({x:.2f}, {y:.2f})"
                    errors = [(msg, 0) if i in bad else None for i in range(2)]
                    valid = False
                else:
                    self.field = field
        self.errors = errors
        self.valid = valid
        return valid

    # ------------------------------------------------------------------ actions
    def make_flight(self, pickups=None):
        """A fresh Flight from the current launch point.

        ``pickups`` defaults to this player's own; a preview passes copies, so
        flying it ahead of time consumes nothing of the real run.
        """
        return Flight(self.field, self.ship, self.level, start=self.launch_pos,
                      pickups=self.pickups if pickups is None else pickups, holes=self.holes)

    def launch(self):
        """Start a flight from the current launch point; False when not allowed."""
        if self.phase != SETUP or self.lives <= 0 or self.ship is None or not self.validate():
            return False
        self.flight = self.make_flight()
        self.attempts += 1
        self.phase = FLIGHT
        return True

    def abort(self):
        if self.flight is not None and self.flight.running:
            self.flight.abort()

    def update(self, dt):
        """Advance the flight; returns the events of this frame (dicts)."""
        events = []
        if self.phase != FLIGHT or self.flight is None:
            return events
        outcome = self.flight.advance(dt)
        self._update_heading()
        events.extend(self._drain_pickup_events())
        if outcome is not Outcome.RUNNING:
            events.extend(self._end_flight(outcome))
        return events

    def _update_heading(self):
        """Point the drawn ship along its velocity (or its force when at rest)."""
        flight = self.flight
        if flight is None:
            return
        try:
            speed = math.hypot(flight.vx, flight.vy)
            if speed > 1e-6:
                self.heading = math.atan2(flight.vy, flight.vx)
            else:
                fx, fy = flight.force
                if math.hypot(fx, fy) > 1e-9:
                    self.heading = math.atan2(fy, fx)
        except (ValueError, OverflowError, TypeError):
            pass

    def _drain_pickup_events(self):
        """Apply the scene-side effects of new pickups (sound/text happen there).

        The Flight already applied every effect to itself; here the shockwave's
        destroyed rocks are mirrored into the level so both drawing and the
        next launch see the survivors, and a life pickup restores one life.
        """
        events = []
        flight = self.flight
        if flight is None:
            return events
        for event in flight.pickup_events:
            kind = event.get("kind")
            if kind == "shockwave":
                destroyed = event.get("destroyed") or ()
                if destroyed:
                    flight.obstacle_specs = tuple(
                        o for o in flight.obstacle_specs if o not in destroyed)
                    self.level = replace(self.level, obstacles=flight.obstacle_specs)
                    for obstacle in destroyed:
                        center = getattr(obstacle, "center", None)
                        if center is not None:
                            self.destroyed.add((float(center[0]), float(center[1])))
                events.append({"kind": "shockwave"})
            elif kind == "life":
                if self.lives < self.max_lives:
                    self.lives += 1
                    events.append({"kind": "life"})
            elif kind == "shield_used":
                events.append({"kind": "shield_used"})
            elif kind in ("extratime", "shield", "unbound", "money"):
                events.append({"kind": kind})
        flight.pickup_events = []
        return events

    def _end_flight(self, outcome):
        events = []
        flight = self.flight
        if outcome is Outcome.REACHED:
            if not self.on_last_section:
                events.extend(self._reach_checkpoint())
            else:
                self.phase = CLEARED
                events.append({"kind": "cleared"})
            return events
        reason = OUTCOME_TEXT.get(outcome, str(outcome))
        self.lives -= 1
        events.append({"kind": "life_lost", "reason": reason, "lives": self.lives})
        if self.lives <= 0:
            self.phase = ELIMINATED
            events.append({"kind": "eliminated"})
            self.flight = None
            return events
        self._respawn_every_life_pickups()
        if outcome is Outcome.TIMEOUT and not self._off_map(flight):
            self.launch_pos = (flight.x, flight.y)
        else:
            self.launch_pos = tuple(self.level.start)
        self.flight = None
        self.phase = SETUP
        self.heading = self._heading_to_target()
        self.validate()
        return events

    def _reach_checkpoint(self):
        """Reached a checkpoint: one life back (capped), then the next screen."""
        events = [{"kind": "checkpoint"}]
        if self.lives < self.max_lives:
            self.lives += 1
        self._load_section(self.section_index + 1)
        self.phase = SETUP
        self.validate()                 # the new screen has a new launch point
        return events

    def _respawn_every_life_pickups(self):
        kinds = RESPAWN_EVERY_LIFE
        if is_dynamic_level(self.level.id):
            kinds = tuple(kind for kind in kinds if kind != "unbound")
        for pickup in self.pickups:
            if pickup.kind in kinds:
                pickup.consumed = False

    @staticmethod
    def _off_map(flight):
        try:
            return abs(flight.x) > flight.bounds[0] or abs(flight.y) > flight.bounds[1]
        except (AttributeError, TypeError, IndexError):
            return False

    # ------------------------------------------------------------------ wire
    def snapshot(self, match_left=None):
        """This side's state for the opponent window."""
        x, y = self.position
        heading = self.heading
        flight = self.flight
        if flight is not None:
            speed = math.hypot(flight.vx, flight.vy)
            try:
                if speed > 1e-6:
                    heading = math.atan2(flight.vy, flight.vx)
                else:
                    fx, fy = flight.force
                    if math.hypot(fx, fy) > 1e-9:
                        heading = math.atan2(fy, fx)
            except (ValueError, OverflowError, TypeError):
                pass
        taken = tuple(tuple(p.center) for p in self.pickups if p.consumed)
        return Snapshot(seat=self.seat, fx=self.fx_text, fy=self.fy_text,
                        phase=self.phase, x=x, y=y, heading=heading,
                        lives=self.lives, section=self.section_index,
                        time_left=self.time_left, attempts=self.attempts,
                        valid=self.valid, match_left=match_left, taken=taken,
                        destroyed=tuple(sorted(self.destroyed)))


class OpponentView:
    """The other side, mirrored from its snapshots (read-only, no simulation).

    The ship position is eased toward the last received one, so 20 Hz
    snapshots still glide, and the trail is the recent path it reported.
    """

    TRAIL_LIMIT = 1500
    EASE_PER_S = 14.0

    def __init__(self, full_level):
        self.full_level = full_level
        self.fx_text = ""
        self.fy_text = ""
        self.field = ForceField()
        self.phase = "waiting"
        self.section = 0
        self.lives = int(full_level.lives)
        self.valid = True
        self.pos = tuple(full_level.start)
        self.target = tuple(full_level.start)
        self.heading = 0.0
        self.time_left = 0.0
        self.attempts = 0
        self.trail = []
        self.taken = ()
        self.destroyed = ()
        self._last_attempt = None
        self._last_section = None

    @property
    def level(self):
        try:
            return section_level(self.full_level, self.section)
        except IndexError:
            return section_level(self.full_level, 0)

    def apply(self, snap: Snapshot):
        """Take one snapshot from the other side."""
        if (self.fx_text, self.fy_text) != (snap.fx, snap.fy):
            self.fx_text, self.fy_text = snap.fx, snap.fy
            fx, fx_err, _ = diagnose_expression(self.fx_text)
            fy, fy_err, _ = diagnose_expression(self.fy_text)
            if fx is not None and fy is not None and not (fx_err or fy_err):
                try:
                    self.field = ForceField.from_exprs(fx, fy)
                except (ArithmeticError, ValueError, TypeError, OverflowError):
                    pass
        if self._last_attempt is not None and snap.attempts != self._last_attempt:
            self.trail = []                 # a new launch: a new path
        if self._last_section is not None and snap.section != self._last_section:
            self.trail = []                 # another screen: another map
        self._last_attempt = snap.attempts
        self._last_section = snap.section
        self.phase = snap.phase
        self.section = snap.section
        self.lives = snap.lives
        self.valid = snap.valid
        self.time_left = snap.time_left
        self.attempts = snap.attempts
        self.taken = snap.taken
        self.destroyed = snap.destroyed
        self.target = (snap.x, snap.y)
        self.heading = snap.heading
        if snap.phase == FLIGHT:
            # A teleport (wormhole) would jump far: start the trail over then.
            if self.trail and math.dist(self.trail[-1], self.target) > 5.0:
                self.trail = []
            self.trail.append(self.target)
            if len(self.trail) > self.TRAIL_LIMIT:
                del self.trail[:len(self.trail) - self.TRAIL_LIMIT]
        else:
            self.pos = self.target

    def update(self, dt):
        """Ease the drawn ship toward the last reported position."""
        px_, py_ = self.pos
        tx, ty = self.target
        if px_ == tx and py_ == ty:
            return
        k = min(1.0, max(0.0, dt) * self.EASE_PER_S)
        self.pos = (px_ + (tx - px_) * k, py_ + (ty - py_) * k)


__all__ = ["VersusPlayer", "OpponentView", "RESPAWN_EVERY_LIFE", "OUTCOME_TEXT"]
