"""Split from scenes/game.py to keep files manageable."""
import logging
import math

from .. import config
from ..coords import fit_zoom
from ..physics import Outcome
log = logging.getLogger(__name__)

from ._errors import PHYSICS_ERRORS as _PHYSICS_ERRORS, RENDER_ERRORS as _RENDER_ERRORS
from .game_layout import ARRIVED, CAMERA_EASE_S, CAMERA_MARGIN_M, FLIGHT, PANNING, SETUP


class GameUpdateMixin:

    def update(self, dt):
        self.t += dt
        if self.pause_lesson is not None:
            self.pause_lesson.update(dt)    # a lesson page over the paused level runs alone
            return
        if getattr(self, "_params_dirty", False):
            self._params_dirty = False
            self._validate()                # a slider was dragged since the last frame
        self._guarded("trajectory preview", self._update_preview)
        if not self.hint_mode:
            self._guarded("ai update", self._update_ai)
            self._guarded("ai-answer note", self._note_ai_answer_shown)
        try:
            self.editor.update(dt)
        except _RENDER_ERRORS as exc:
            log.warning("editor update contained: %r", exc)
        except Exception:  # noqa: BLE001 - last-resort guard: frame loop must live
            log.exception("unexpected editor failure")
        if self.pause_menu is None:     # paused: flight, banner and arrival wait
            self._guarded("pickup fx", self.pickup_fx.update, dt)
            self._guarded("ability fx", self.ability_fx.update, dt)
            self._guarded("flight update", self._update_flight, dt)
            self._guarded("camera update", self._update_camera, dt)
            try:
                self._prefetch_arrows()
            except _RENDER_ERRORS as exc:
                log.warning("arrow prefetch contained: %r", exc)

    def _guarded(self, what, fn, *args):
        """Last-resort guard for per-frame scene work: a scene bug must not
        take the whole game down (main.py's loop guard would stop the game)."""
        try:
            fn(*args)
        except Exception:  # noqa: BLE001 - see update()
            log.exception("unexpected failure during %s", what)

    def _camera_target(self):
        """(zoom the camera eases toward, most it may lag behind while zooming out).

        Out while an unbound ship is off the map, else 1. The second value is
        the zoom that still keeps the whole ship on screen.
        """
        flight = self.flight
        if flight is None or not getattr(flight, "unbound", False) or self.state not in (FLIGHT, ARRIVED):
            return 1.0, 1.0
        pos = (flight.x, flight.y)
        return (fit_zoom(pos, flight.bounds, margin=CAMERA_MARGIN_M),
                fit_zoom(pos, flight.bounds, margin=0.5 * self.ship.length))

    def _update_camera(self, dt):
        """Ease the camera zoom toward its target (smooth out and back in).

        Zooming out never falls behind a fast ship: it stays on screen.
        """
        target, keep_ship = self._camera_target()
        zoom = self.camera.zoom
        if zoom == target:
            return
        zoom += (target - zoom) * (1.0 - math.exp(-dt / CAMERA_EASE_S))
        zoom = min(zoom, keep_ship)
        self.camera.zoom = target if abs(target - zoom) < 1e-3 else zoom

    def _update_ai(self):
        """Random levels: restart the solver on a new state, poll the running job.

        Only in SETUP, the one state an answer can be launched from. In
        flight the key changes with every pickup taken and on the pan to the
        next section; restarting there started a new pool of worker
        processes (one per CPU) each time while the cancelled ones were
        still shutting down, and on the random levels the stacked pools ran the
        machine out of memory. The job for the launch state keeps running
        through the flight; a changed state is solved once back in SETUP.
        """
        key = self._state_key()
        if self.state == SETUP and key != self._last_state_key:
            self._last_state_key = key
            self._kick_ai_for_state()
        # Poll the offline solver job on the main thread (never blocks PyGame).
        if self.ai_job is not None and not self.ai_job.running:
            job_key = self.ai_job_state_key
            current_key = self._state_key()
            if self.ai_job.error is not None:
                if job_key == current_key:
                    self.ai_status = "error"
                    self.ai_message = f"Solver Error: {self.ai_job.error}"
            else:
                if job_key == current_key:
                    self.ai_best_by_state[job_key] = self.ai_job.result
                    self.ai_result = self.ai_job.result
                    self.ai_status = "ready"
                    self.ai_message = (self.ai_job.result.message
                                       if self.ai_job.result is not None else "")
            self.ai_job = None
            self.ai_job_state_key = None

    def _update_flight(self, dt):
        if self.banner:
            title, sub, left = self.banner
            self.banner = (title, sub, left - dt) if left > dt else None

        if self.state == FLIGHT:
            try:
                outcome = self.flight.advance(dt, on_step=self._record_replay_frame)
            except _PHYSICS_ERRORS as exc:
                log.warning("flight advance (%s) -> DIVERGED: %r", type(exc).__name__, exc)
                outcome = Outcome.DIVERGED
                self.flight.outcome = Outcome.DIVERGED
            except Exception:  # noqa: BLE001 - internal bug vs DIVERGED must be loud
                log.exception("unexpected flight failure; forcing DIVERGED")
                outcome = Outcome.DIVERGED
                try:
                    self.flight.outcome = Outcome.DIVERGED
                except _RENDER_ERRORS:
                    pass
            try:
                self._sync_trail()
            except _RENDER_ERRORS as exc:
                log.warning("trail sync contained: %r", exc)
            except Exception:  # noqa: BLE001 - last-resort guard: frame loop must live
                log.exception("unexpected trail-sync failure")
            self._play_flight_sounds()
            try:
                self._drain_pickup_events()
            except _RENDER_ERRORS as exc:
                log.warning("pickup sync contained: %r", exc)
            except Exception:  # noqa: BLE001 - last-resort guard: frame loop must live
                log.exception("unexpected pickup-sync failure")
            if outcome is not Outcome.RUNNING:
                self._safe_end_flight(outcome)
        elif self.state == PANNING:
            self.pan.t += dt
            if self.pan.t >= config.CHECKPOINT_PAN_DURATION:
                self._finish_pan()
        elif self.state == ARRIVED:
            self.arrive_timer -= dt
            if self.arrive_timer <= 0:
                self.session.stats = {
                    "time": self.flight.time,
                    "total_time": self.total_time,
                    "attempts": self.attempts,
                    "lives_left": self.lives,
                    "max_lives": self.level.lives,
                    "fx": self._typed_formulas()[0] or "0",
                    "fy": self._typed_formulas()[1] or "0",
                    "solution_used": self.solution_used,
                    "clear_reward": self._clear_reward,
                    "coins_earned": (sum(amount for _key, amount in self._run_coins)
                                     + self._clear_reward),
                    "xp_gained": self._xp_gained,
                    "xp_before": self._xp_before,
                }
                if self._level_up is not None:
                    self.session.stats["level_up"] = self._level_up.as_stats()
                if self._daily_shards:
                    self.session.stats["daily_shards"] = self._daily_shards
                if self._streak_bonus is not None:
                    self.session.stats["streak_bonus"] = dict(self._streak_bonus)
                from .win import WinScene
                self.manager.switch(WinScene(self.manager, self._snapshot()))

    def _record_replay_frame(self, flight=None):
        try:
            flight = flight or self.flight
            x, y, vx, vy = flight.x, flight.y, flight.vx, flight.vy
            force = getattr(flight, "_step_force", None)
            fx, fy = force if force is not None else flight.force
            frame = {
                "t": float(getattr(flight, "time", 0.0)),
                "x": float(x), "y": float(y),
                "vx": float(vx), "vy": float(vy),
                "fx": float(fx), "fy": float(fy),
            }
            jumps = getattr(flight, "jumps", 0)
            if jumps > self._replay_jumps:
                frame["warp"] = True
                self._replay_jumps = jumps
            self._replay_frames.append(frame)
            self._trim_replay_frames()
        except Exception:  # noqa: BLE001 - a broken replay frame must not stop the flight
            if not getattr(self, "_replay_record_error_logged", False):
                self._replay_record_error_logged = True
                log.exception("could not record a replay frame")

    def _trim_replay_frames(self):
        """Keep the in-flight recording bounded on a long flight.

        One frame per 120 Hz step adds up, so once the list is twice the cap
        it is sampled back down to it: the replay keeps the whole flight
        instead of stopping early (see replay.cap_frames).
        """
        from ..replay import MAX_REPLAY_FRAMES, cap_frames
        if len(self._replay_frames) > 2 * MAX_REPLAY_FRAMES:
            self._replay_frames = cap_frames(self._replay_frames, MAX_REPLAY_FRAMES)

    # ------------------------------------------------------------------ draw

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
