"""LAN Match: the versus match over a LAN link, 2-4 players.

One player hosts (seat 0), the others join (seats 1..3) - see
``versus_lobby``.  Every player flies the SAME map, each with the level's own
lives, under ONE shared clock: the total match time (5 minutes by default), so
thinking and editing count, not only the flight.

Your own game owns the play area; the opponent you are watching appears in a
small floating window (a read-only mirror fed by their snapshots) that you
can drag anywhere, resize with the wheel, or hide with the Show/Hide button
(F2) while you write your field.  A roster in the header lists every player
(lives, phase); click one (or press F3) to watch them.

The host is the referee: it owns the clock, records clears, lives and
leaves, and decides the ranking.  The first to clear may leave at once -
their rank is fixed by their clear time - and the others keep playing.  The
match ends when everyone resolved or the clock runs out; the ranking is
shown to everyone still connected.  A guest whose link dies without a
result gets a neutral "connection lost" card, never a self-awarded win.
"""

from __future__ import annotations

import logging
import time

import pygame

from .. import config
from ..config import px
from ..data import DEFAULT_SHIP_ID, SHIPS, level_ship_id
from ..ui import Button, CodeEditor, IconButton
from ..versus_match import (FLIGHT, HOST_SEAT, MAX_PLAYERS, SETUP, WAITING, MatchClock, MatchState,
                            load_level, rank_entries)
from ..versus_player import OpponentView, VersusPlayer
from .base import Scene
from .versus_layout import (TITLE_H, WINDOW_MAX_W, WINDOW_MIN_W, WINDOW_STEP, clamp_window_rect,
                            main_map_rect, map_rect as window_map_rect, panel_rect, play_area_rect,
                            window_from_prefs, window_to_prefs)
from .versus_draw import VersusDrawMixin
from .versus_migration import VersusMigrationMixin
from .versus_preview import VersusPreviewMixin
from .versus_render import PaneRenderer
from .versus_shared import (DRAG_REBUILD_S, RESUME_TIMEOUT_S, UNCLAIMED_TIMEOUT_S, WATCHDOG_S,
                            _is_server, _number)
from .versus_sync import VersusSyncMixin

log = logging.getLogger(__name__)


class VersusScene(VersusDrawMixin, VersusMigrationMixin, VersusSyncMixin,
                   VersusPreviewMixin, Scene):
    music = "challenge"

    def __init__(self, manager, link, map_choice, seat, names, duration=None,
                 now=time.monotonic, seat_map=None, preview_enabled=False):
        super().__init__(manager)
        self.link = link
        self.map_choice = map_choice
        if isinstance(seat, bool) or not isinstance(seat, int) or not 0 <= seat < MAX_PLAYERS:
            raise ValueError("VersusScene needs a seat (0 is the host)")
        self.seat = seat
        self.is_host = self.seat == HOST_SEAT
        self.names = {}
        for key, value in (names or {}).items():
            try:
                self.names[int(key)] = str(value or "Player")[:24]
            except (TypeError, ValueError):
                continue
        self.names.setdefault(self.seat, "Player")
        self.seats = tuple(sorted(self.names))
        duration = _number(duration)
        self.duration = (duration if duration is not None and duration > 0
                         else float(config.VERSUS_MATCH_SECONDS))
        self.now = now
        # The host's choice for this match: the LAN Match preview (off by default).
        self.preview_enabled = bool(preview_enabled)
        # The level is built first: a slow generated map must not eat match time.
        self.level = load_level(map_choice)
        self.clock = MatchClock(self.duration, now=now)
        self.clock.start()
        self.match = MatchState(self.clock, self.seats) if self.is_host else None
        self.ranking = None               # the final ranking, once the match ended
        self.result_reason = ""
        self._frozen_remaining = None
        self._clock_sync = None           # (local time, host remaining)
        self._t = 0.0
        self._state_timer = 0.0
        self._last_heard = self.now()
        # Transport seat -> last message time (the host's link watchdog).
        # Identity seats never go in here: they are not connection numbers.
        # Existing connections are seeded now, so a peer that never sends
        # anything is still timed out; later ones are seeded when first seen.
        seats = link.seats() if _is_server(link) else ()
        self._heard = {seat: self.now() for seat in seats}
        self._unclaimed = {}            # transport seat -> connected since (no resume yet)
        self._claim_deadline = None     # migration: unclaimed identities time out then
        self._link_alive = link is not None
        self._connection_lost = False
        self._zero_since = None
        self._returned = False
        self._lost_reason = "link"       # why a guest's match ended without a result
        preferences = getattr(manager, "preferences", None)
        # The floating opponent window: where it was, how wide, shown or not.
        self._window, self._window_visible = window_from_prefs(
            getattr(preferences, "versus_window", None))
        self._pause = False
        self._dragging = False
        self._drag_offset = (0, 0)
        self._drag_at = 0.0
        self._mouse_pos = (-1, -1)      # last known pointer, for the wheel
        # Host migration: the host can hand its role to a random player.
        self._migration = None          # leaving host: {"seat", "deadline", "address"}
        self._migration_server = None   # this client's migration listener
        self._resuming = None           # guest reconnecting to the new host
        self._migrated = False          # this client took the host role over
        self._migration_map = {}        # old seat -> new seat after a migration
        self._seat_map = dict(seat_map or {})   # transport seat -> identity seat
        self._identity_map = {v: k for k, v in self._seat_map.items()}
        # A non-empty seat map means the transport numbering no longer matches
        # the identity numbering (a rematch after a host migration): an
        # unmapped connection must never be treated as a player.
        self._renumbered = bool(self._seat_map)
        self._claimed = set()           # identity seats whose owner reconnected
        self.departed = set()
        # What each player has done so far, mirrored from the events: the
        # menu and the result screen show the standing at any moment, also
        # for a guest before the host's final ranking.
        self._standing = {"cleared": {}, "eliminated": set(), "left": set()}
        self.watched = None
        self._build()

    # ------------------------------------------------------------------ setup
    def _build(self):
        """Create the players, editors, renderers and buttons."""
        self.ship = SHIPS.get(level_ship_id(self.level.id, self.session),
                              SHIPS[DEFAULT_SHIP_ID])
        self.me = VersusPlayer(self.level, self.seat)
        self.me.bind_ship(self.ship)
        self.others = {s: OpponentView(self.level) for s in self.seats if s != self.seat}
        self._pick_watched(force=True)

        self.me_renderer = PaneRenderer(pygame.Rect(0, 0, 1, 1))
        self.opp_renderer = PaneRenderer(pygame.Rect(0, 0, 1, 1))

        self.me_editor = CodeEditor((0, 0), px(100), title="YOUR FIELD",
                                    on_change=self._on_change)

        self.run_button = IconButton((0, 0, px(24), px(22)), "play", color=(137, 209, 133))
        self.focus_button = Button((0, 0, px(96), px(30)), "Hide", style="plain", font_size=14)
        self.focus_button.rect.topright = (config.WINDOW_W - px(16), px(8))

        self.rematch_button = Button((0, 0, px(200), px(46)), "Rematch", font_size=17)
        self.menu_button = Button((0, 0, px(200), px(46)), "Main Menu", style="plain", font_size=17)
        self.resume_button = Button((0, 0, px(180), px(44)), "Resume", font_size=17)
        self.leave_button = Button((0, 0, px(180), px(44)), "Leave Match", style="danger",
                                   font_size=17)
        self._place_overlay_buttons()
        self._relayout()
        self._refresh_ui()

    def _place_overlay_buttons(self):
        cx = config.WINDOW_W // 2
        # The result card is px(680) x px(420), centred px(10) above the middle.
        card_bottom = config.WINDOW_H // 2 - px(10) + px(210)
        self.rematch_button.rect = pygame.Rect(0, 0, px(200), px(46))
        self.rematch_button.rect.midbottom = (cx - px(110), card_bottom - px(18))
        self.menu_button.rect = pygame.Rect(0, 0, px(200), px(46))
        self.menu_button.rect.midbottom = (cx + px(110), card_bottom - px(18))
        self.resume_button.rect = pygame.Rect(0, 0, px(180), px(44))
        self.resume_button.rect.midbottom = (cx - px(100), config.WINDOW_H // 2 + px(160))
        self.leave_button.rect = pygame.Rect(0, 0, px(180), px(44))
        self.leave_button.rect.midbottom = (cx + px(100), config.WINDOW_H // 2 + px(160))

    # ------------------------------------------------------------------ layout
    def _relayout(self):
        self.me_pane = play_area_rect()
        self.me_map = main_map_rect(self.me_pane)
        self.me_renderer.set_rect(self.me_map)
        self._place_pane_widgets(self.me_pane, self.me_map, self.me_editor)
        self._window = clamp_window_rect(self._window)
        self.opp_map = window_map_rect(self._window)
        self.opp_renderer.set_rect(self.opp_map)

    def _place_pane_widgets(self, pane, map_, editor):
        panel = panel_rect(pane, map_)
        editor.rect = pygame.Rect(panel.x, panel.y + px(32), panel.w, editor.rect.h)

    # ------------------------------------------------------------------ state
    @property
    def finished(self):
        return self.ranking is not None

    @property
    def watched_view(self):
        return self.others.get(self.watched) if self.watched is not None else None

    def _watch_candidates(self):
        """The seats that can be watched right now (present, not gone)."""
        return [s for s in self.seats
                if s != self.seat and s in self.others and s not in self.departed]

    def _pick_watched(self, force=False):
        candidates = self._watch_candidates()
        if not candidates:
            self.watched = None
        elif force or self.watched not in candidates:
            self.watched = candidates[0]

    def _cycle_watched(self, step=1):
        candidates = self._watch_candidates()
        if len(candidates) < 2:
            return
        index = candidates.index(self.watched) if self.watched in candidates else -1
        self.watched = candidates[(index + step) % len(candidates)]

    def _identity_of(self, transport):
        """The identity seat behind a transport connection, or None.

        Before a migration the transport seat is the identity (the host's
        listener hands seats out in join order).  After one, only a connection
        that sent a valid resume has an identity: an unclaimed TCP connection
        must never be mistaken for a player.
        """
        if transport is None:
            return None
        mapped = self._seat_map.get(transport)
        if mapped is not None:
            return mapped
        return None if self._renumbered else transport

    def _remaining(self):
        """Seconds on the match clock (host authority, guest interpolated)."""
        if self.finished and self._frozen_remaining is not None:
            return self._frozen_remaining
        if self.is_host:
            return self.clock.remaining()
        if self._clock_sync is None:
            return self.duration
        synced_at, value = self._clock_sync
        return max(0.0, value - (self.now() - synced_at))

    def _lives_of(self, seat):
        if seat == self.seat:
            return self.me.lives
        view = self.others.get(seat)
        return view.lives if view is not None else 0

    def _phase_of(self, seat):
        if seat == self.seat:
            return self.me.phase
        view = self.others.get(seat)
        return view.phase if view is not None else WAITING

    def _name_of(self, seat):
        return self.names.get(seat, "Player")

    def _provisional_ranking(self):
        """The standing right now: the host's referee state, or the mirror.

        Used by the menu (before leaving early) and by the cleared status, so
        a player always sees where they stand before deciding to go.
        """
        lives = {seat: self._lives_of(seat) for seat in self.seats}
        if self.is_host and self.match is not None:
            return self.match.ranking(self.names, lives)
        return rank_entries(self.seats, self.names, dict(self._standing["cleared"]),
                            self._standing["eliminated"], self._standing["left"], lives)

    # ------------------------------------------------------------------ input
    def handle_event(self, event):
        if self.finished or self._connection_lost:
            self._result_event(event)
            return
        if self._pause:
            self._pause_event(event)
            return
        if self._window_event(event):
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F3:
            self._cycle_watched()
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for seat, rect in self._roster_chips():
                if rect.collidepoint(event.pos):
                    if seat != self.seat and seat in self.others:
                        self.watched = seat
                    return
        # The editor's completion popup owns the keys it uses, before the
        # scene shortcuts (Esc closes it instead of opening the menu).
        if (self.me.phase == SETUP and self.me_editor.completion_open()
                and event.type == pygame.KEYDOWN
                and event.key in (pygame.K_ESCAPE, pygame.K_TAB, pygame.K_RETURN,
                                  pygame.K_KP_ENTER, pygame.K_UP, pygame.K_DOWN)):
            if self.me_editor.handle_event(event):
                return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F2:
            self._toggle_window()
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._pause = True
            # The button-up of a title-bar drag now goes to the menu: let go
            # here, or the window follows the unpressed mouse after Resume.
            if self._dragging:
                self._dragging = False
                self._relayout()
                self._remember_window()
            self.audio.play("click")
            return
        if self.focus_button.handle_event(event) == "click":
            self._toggle_window()
            return
        if self.run_button.handle_event(event) == "click":
            self._run_clicked()
            return
        if (event.type == pygame.KEYDOWN and not getattr(event, "mod", 0) & pygame.KMOD_CTRL
                and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)):
            if self.me.phase == SETUP:
                self._launch()
                return
            if self.me.phase == FLIGHT:
                self.me.abort()         # Enter stops a flight, like the button
                return
        if self.me.phase == SETUP:
            if self.me_editor.handle_event(event):
                return

    def _window_event(self, event):
        """Drag the opponent window by its title bar, resize it with the wheel."""
        if event.type == pygame.MOUSEMOTION:
            self._mouse_pos = event.pos
        if not self._window_visible:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            title = pygame.Rect(self._window.x, self._window.y, self._window.w,
                                px(TITLE_H))
            if title.collidepoint(event.pos):
                self._dragging = True
                self._drag_offset = (event.pos[0] - self._window.x,
                                     event.pos[1] - self._window.y)
                self._drag_at = 0.0
                return True
        elif event.type == pygame.MOUSEMOTION and self._dragging:
            self._window.x = event.pos[0] - self._drag_offset[0]
            self._window.y = event.pos[1] - self._drag_offset[1]
            if time.monotonic() - self._drag_at >= DRAG_REBUILD_S:
                self._drag_at = time.monotonic()
                self._relayout()
            return True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._dragging:
            self._dragging = False
            self._relayout()
            self._remember_window()
            return True
        elif event.type == pygame.MOUSEWHEEL:
            if self._window.collidepoint(self._mouse_pos):
                self._window.w = max(px(WINDOW_MIN_W),
                                     min(px(WINDOW_MAX_W),
                                         self._window.w + event.y * px(WINDOW_STEP)))
                self._relayout()
                self._remember_window()
                return True
        return False

    def _remember_window(self):
        """Keep the opponent window's place and size for the next launch."""
        preferences = getattr(self.manager, "preferences", None)
        if preferences is None:
            return
        preferences.versus_window = window_to_prefs(self._window, self._window_visible)
        try:
            preferences.save()
        except Exception:           # noqa: BLE001 - a setting never stops a match
            log.debug("versus layout preference not saved", exc_info=True)

    def _toggle_window(self):
        self.audio.play("click")
        self._window_visible = not self._window_visible
        self._dragging = False
        self.focus_button.label = "Hide" if self._window_visible else "Show"
        self._remember_window()

    def _run_clicked(self):
        if self.me.phase == FLIGHT:
            self.me.abort()
        elif self.me.phase == SETUP:
            self._launch()

    def _launch(self):
        if self.finished or self._remaining() <= 0.0:
            self.audio.play("error")
            return
        if not self.me.launch():
            self.audio.play("error")
            return
        self.audio.play("launch")
        self._send_event("launch")
        self._send_state(force=True)

    def _on_change(self, editor):
        self.me.set_formulas(*editor.lines)
        editor.set_errors(self.me.errors)
        self._send_state(force=True)

    def _pause_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._pause = False
            self._migration = None      # a resumed host stays
            return
        if self.resume_button.handle_event(event) == "click":
            self.audio.play("click")
            self._pause = False
            self._migration = None      # a resumed host stays
        elif self.leave_button.handle_event(event) == "click":
            self._leave_match()

    def _result_event(self, event):
        if self.is_host and not self._connection_lost:
            if self.rematch_button.handle_event(event) == "click":
                self._rematch_clicked()
                return
        if self.menu_button.handle_event(event) == "click":
            self._leave_match()

    # ------------------------------------------------------------------ update
    def update(self, dt):
        self._t += dt
        self._poll()
        self._update_migration()
        if (not self.finished and not self._connection_lost
                and self._migration is None and self._resuming is None):
            if not self._pause:
                for event in self.me.update(dt):
                    self._on_local_event(event)
            if self.is_host and self.match is not None and not self.finished:
                if self._match_should_end():
                    self._finish_match()
            self._state_timer -= dt
            self._send_state()
            self._refresh_ui()
            if not self.is_host:
                self._guest_clock_fallback()
        self._update_preview()
        for view in self.others.values():
            view.update(dt)

    def _guest_clock_fallback(self):
        """A guest whose clock shows 0 for a while gives up on the host's result.

        The host sends the result the moment the match ends; if that message
        never comes (a frozen host with the socket still open), the guest does
        not sit at 0:00 forever.  A few seconds of grace cover the clock sync.
        """
        if self._remaining() > 0.0:
            self._zero_since = None
            return
        if self._zero_since is None:
            self._zero_since = self.now()
        elif self.now() - self._zero_since > 3.0:
            self._connection_lost = True
            self._lost_reason = "timeout"
            self._pause = False

    def _refresh_ui(self):
        in_setup = self.me.phase == SETUP and not self.finished and not self._pause
        self.me_editor.enabled = in_setup
        self.me_editor.focused = in_setup
        self.me_editor.set_errors(self.me.errors)
        self.run_button.enabled = in_setup or self.me.phase == FLIGHT
        if self.me.phase == FLIGHT:
            self.run_button.icon, self.run_button.color = "stop", config.DANGER
        else:
            self.run_button.icon, self.run_button.color = "play", (137, 209, 133)
        header = self.me_editor.header_rect
        self.run_button.rect = pygame.Rect(header.right - px(30), header.y + px(3), px(24), px(22))

    def on_exit(self):
        if self._migration_server is not None:
            self._migration_server.close()
            self._migration_server = None
        if self.link is not None:
            self.link.close()
            self.link = None


# The timeouts live in versus_shared with the mixins that use them; they stay
# importable from here, where the scene's tests have always found them.
__all__ = ["VersusScene", "RESUME_TIMEOUT_S", "UNCLAIMED_TIMEOUT_S", "WATCHDOG_S"]
