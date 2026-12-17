"""What the level screen writes to the local play log (play_log.py).

Each GameScene is one visit with its own code: every event it writes
carries ``visit``, ``level`` (id), ``kind`` (_level_kind) and ``section``,
so a report pairs a visit's events by the code, never by their order (a
Restart builds the new screen before the old one leaves).

Only the ordinary level screen writes. Tutorial screens (TutorialGameScene
and its subclasses: Basics, the lesson pages, the field guide demos) say
counts_for_progress = False on their CLASS; the level's own instance flag
turns False only while a block lesson is open over the paused level, and
the level's own events must still be written then.
"""

import time
import uuid

from ..data import level_number


class GamePlayLogMixin:
    _log_visit = None               # set once the screen is built (_start_play_log)

    def _start_play_log(self):
        """The screen is built: a new visit begins."""
        self._log_visit = uuid.uuid4().hex[:8]
        self._log_entered = time.monotonic()
        self._log_event("level_enter", tab=self._log_tab(),
                        level_number=level_number(self.full_level.id))

    def _logs_play(self):
        return getattr(type(self), "counts_for_progress", True) is not False

    def _log_tab(self):
        return "blocks" if getattr(self, "on_blocks_tab", False) else "text"

    def _log_event(self, event, **fields):
        """Write ``event`` for this visit; nothing on tutorial screens, never an error."""
        if self._log_visit is None or not self._logs_play():
            return
        record = getattr(getattr(self, "manager", None), "log", None)
        if record is None:
            return
        try:
            record(event, visit=self._log_visit, level=self.full_level.id, kind=self._level_kind(),
                   section=self.section_index, **fields)
        except Exception:       # noqa: BLE001 - the log must never stop the game
            pass

    def _log_launch(self):
        fx, fy = self._typed_formulas()
        self._log_event("launch", fx=fx, fy=fy, tab=self._log_tab(),
                        preview=bool(self.show_preview and self._preview_setting_on()))

    def _log_launch_blocked(self):
        """A launch the formulas stopped: the editor's text and its errors (parser English)."""
        fx, fy = (list(self.editor.lines) + ["", ""])[:2]
        errors = [error[0] if error else None for error in (list(self.editor.errors) + [None, None])[:2]]
        self._log_event("launch_blocked", fx=fx, fy=fy, errors=errors, tab=self._log_tab())

    def _log_flight_end(self, outcome):
        flight = self.flight
        self._log_event("flight_end", result=getattr(outcome, "name", str(outcome)),
                        time=round(float(getattr(flight, "time", 0.0)), 3),
                        final=bool(self.on_last_section))

    def _log_leave(self):
        entered = getattr(self, "_log_entered", None)
        duration = round(time.monotonic() - entered, 2) if entered is not None else None
        self._log_event("level_leave", duration=duration)
