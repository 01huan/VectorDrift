"""Cloud Match: the split-screen versus match over a LAN link, 2-4 players.

One player hosts (seat 0), the others join (seats 1..3) - see
``versus_lobby``.  Every player flies the SAME map, each with the level's own
lives, under ONE shared clock: the total match time (5 minutes), so thinking
and editing count, not only the flight.

The screen is split in two: the opponent you are watching on top (a
read-only mirror fed by their snapshots) and your own game below.  A roster
in the header lists every player (lives, phase); click one (or press F3) to
watch them.  Splitting a screen in two is cramped, so the divider can be
dragged (down to a compact small-window mirror) and Focus (button or F2)
collapses the opponent's half while you write your field.

The host is the referee: it owns the clock, records clears, lives and
leaves, and decides the ranking.  The first to clear may leave at once -
their rank is fixed by their clear time - and the others keep playing.  The
match ends when everyone resolved or the clock runs out; the ranking is
shown to everyone still connected.  A guest whose link dies without a
result gets a neutral "connection lost" card, never a self-awarded win.
"""

from __future__ import annotations

import logging
import math
import time
from dataclasses import replace
from types import SimpleNamespace

import pygame

from .. import config
from ..config import px
from ..data import DEFAULT_SHIP_ID, SHIPS, level_ship_id, section_count
from ..i18n import t, verbatim
from ..ui import Button, CodeEditor, IconButton, draw_text, fit_text
from ..versus_match import (CLEAR, CLEARED, ELIMINATED, FLIGHT, HOST_SEAT, LEFT,
                            MAX_PLAYERS, SETUP, TIMEOUT, WAITING, MatchClock, MatchState,
                            RankEntry, Snapshot, fmt_match_clock, load_level, rank_entries)
from ..versus_net import local_ip
from ..versus_player import OpponentView, VersusPlayer
from .base import Scene
from .versus_layout import (HEADER_H, TITLE_H, WINDOW_MAX_W, WINDOW_MIN_W, WINDOW_STEP,
                            clamp_window_rect, main_map_rect, map_rect as window_map_rect,
                            panel_rect, play_area_rect, window_from_prefs, window_to_prefs)
from .versus_render import PaneRenderer

log = logging.getLogger(__name__)

LOCAL_BORDER = config.ACCENT
OPPONENT_BORDER = (96, 84, 150)
PHASE_COLORS = {
    SETUP: config.ACCENT,
    FLIGHT: config.WARNING,
    CLEARED: config.SUCCESS,
    ELIMINATED: config.DANGER,
    WAITING: config.TEXT_FAINT,
}
DRAG_REBUILD_S = 0.08        # rebuild the panes at most this often while dragging
WATCHDOG_S = 12.0           # link silence longer than this means it is dead
RESUME_TIMEOUT_S = 10.0     # after a migration a player must claim its seat by then
UNCLAIMED_TIMEOUT_S = 8.0   # a TCP connection that never introduces itself


def _is_server(link):
    """The hosting side: the real VersusServer, or a test double with its role."""
    return getattr(link, "role", "") == "host"


def _number(value):
    """A finite float from the wire, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None


class VersusScene(Scene):
    music = "challenge"

    def __init__(self, manager, link, map_choice, seat, names, duration=None,
                 now=time.monotonic, seat_map=None):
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

    def _pick_watched(self, force=False):
        candidates = [s for s in self.seats
                      if s != self.seat and s in self.others and s not in self.departed]
        if not candidates:
            self.watched = None
        elif force or self.watched not in candidates:
            self.watched = candidates[0]

    def _cycle_watched(self, step=1):
        candidates = [s for s in self.seats
                      if s != self.seat and s in self.others and s not in self.departed]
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

    # ------------------------------------------------------------------ wire
    def _send(self, message, seat=None):
        link = self.link
        if link is None:
            return
        try:
            if _is_server(link):
                if seat is None:
                    link.broadcast(message)
                else:
                    link.send(seat, message)
            else:
                link.send(message)
        except Exception:           # noqa: BLE001 - a dead link never stops the game
            log.debug("versus send skipped", exc_info=True)

    def _relay(self, message, exclude=None):
        """Host only: forward what one player sent to the others."""
        if self.is_host and _is_server(self.link):
            self.link.broadcast(message, exclude=exclude)

    def _send_state(self, force=False):
        if not force and self._state_timer > 0.0:
            return
        rate = config.VERSUS_STATE_HZ if self.me.phase == FLIGHT else config.VERSUS_IDLE_HZ
        self._state_timer = 1.0 / max(1.0, float(rate))
        match_left = self.clock.remaining() if self.is_host else None
        try:
            self._send(self.me.snapshot(match_left=match_left).to_dict())
        except Exception:           # noqa: BLE001 - a snapshot never stops the game
            log.debug("versus snapshot skipped", exc_info=True)

    def _send_event(self, kind, **extra):
        event = {"type": "event", "seat": self.seat, "kind": kind}
        event.update(extra)
        self._send(event)

    # ------------------------------------------------------------------ network
    def _poll(self):
        link = self.link
        if link is None:
            self._link_alive = False
            self._on_link_lost()
            return
        if self._resuming is not None:
            return                      # the reconnect poll owns the link
        if self.is_host:
            now = self.now()
            for seat, message in link.poll():
                self._heard[seat] = now
                try:
                    self._on_message(message, seat)
                except Exception:   # noqa: BLE001 - one bad message is dropped
                    log.exception("versus message dropped: %r", message)
                if self._returned:
                    return
            for seat in link.seats():
                self._heard.setdefault(seat, now)   # a new connection starts its clock
            for seat in list(link.seats()):
                if not link.connected(seat):
                    self._on_seat_gone(seat)
                elif now - self._heard.get(seat, now) > WATCHDOG_S:
                    self._on_seat_gone(seat)
            self._link_alive = True
        else:
            for message in link.poll():
                self._last_heard = self.now()
                try:
                    self._on_message(message, None)
                except Exception:   # noqa: BLE001 - one bad message is dropped
                    log.exception("versus message dropped: %r", message)
                if self._returned:
                    return
                if self._resuming is not None or self._migrated:
                    return              # the handover took the link over
            self._link_alive = link.connected
            if not self._link_alive or self.now() - self._last_heard > WATCHDOG_S:
                self._on_link_lost()

    def _on_message(self, message, from_seat=None):
        kind = message.get("type")
        if kind in ("migrate_probe", "migrate_address", "migrate", "resume", "resume_ok"):
            self._on_migration_message(message, from_seat)
            return
        if kind == "state":
            if from_seat is not None:
                seat = self._identity_of(from_seat)
                if seat is None:
                    return                 # an unclaimed connection owns no player
                message = dict(message, seat=seat)         # trust the transport seat
            try:
                snapshot = Snapshot.from_dict(message)
            except ValueError:
                return
            if snapshot.seat == self.seat:
                return
            view = self.others.get(snapshot.seat)
            if view is not None:
                view.apply(snapshot)
            if (snapshot.match_left is not None and not self.is_host
                    and snapshot.seat == HOST_SEAT):
                # Only the host owns the clock: never follow a guest's time.
                self._clock_sync = (self.now(), snapshot.match_left)
            relayed = message
            if from_seat is not None and "match_left" in message:
                relayed = {k: v for k, v in message.items() if k != "match_left"}
            self._relay(relayed, exclude=from_seat)
        elif kind == "event":
            self._on_remote_event(message, from_seat)
        elif kind == "join" and self.is_host and from_seat is not None:
            # The match has started: no new players.
            self._send({"type": "error", "error": "started"}, from_seat)
            if _is_server(self.link):
                self.link.drop(from_seat)
        elif kind == "result" and not self.is_host:
            entries = []
            for item in message.get("ranking") or ():
                try:
                    entries.append(RankEntry.from_dict(item))
                except ValueError:
                    continue
            if entries:
                self._apply_ranking(entries, str(message.get("reason") or ""), broadcast=False)
        elif kind == "lobby":
            if from_seat is None or self.finished:
                players = None
                raw = message.get("players")
                if raw is not None:
                    from .versus_lobby import players_from_message
                    players = players_from_message(raw)
                self._back_to_lobby(announce=False, players=players)

    def _on_remote_event(self, message, from_seat=None):
        if from_seat is not None:
            self._heard[from_seat] = self.now()
            seat = self._identity_of(from_seat)
        else:
            seat = message.get("seat")
        if isinstance(seat, bool) or not isinstance(seat, int):
            return
        if seat == self.seat:
            return
        kind = message.get("kind")
        if kind == "left":
            self.departed.add(seat)
            self._standing["left"].add(seat)
            self.others.pop(seat, None)      # a leaver is no longer watchable
            self._pick_watched(force=True)
            if self.is_host and self.match is not None:
                self.match.declare_left(seat)
                if _is_server(self.link):
                    transport = self._identity_map.pop(seat, seat)
                    self._seat_map.pop(transport, None)
                    self.link.drop(transport)
                self._relay({"type": "event", "seat": seat, "kind": "left"})
                if self._match_should_end():
                    self._finish_match()
        elif kind == "cleared" and self.is_host and self.match is not None:
            if self.match.claim_clear(seat, message.get("remaining")):
                self._relay({"type": "event", "seat": seat, "kind": "cleared",
                             "clear_time": self.match.cleared.get(seat)})
            if self._match_should_end():
                self._finish_match()
        elif kind == "cleared":
            self._standing["cleared"][seat] = _number(message.get("clear_time"))
        elif kind == "eliminated" and self.is_host and self.match is not None:
            self.match.declare_eliminated(seat)
            self._relay({"type": "event", "seat": seat, "kind": "eliminated"})
            if self._match_should_end():
                self._finish_match()
        elif kind == "eliminated":
            self._standing["eliminated"].add(seat)
        elif kind in ("launch", "life_lost", "checkpoint"):
            self._relay(message, exclude=from_seat)

    def _on_seat_gone(self, transport):
        """Host: one guest's link is gone (closed or silent).

        Only a connection that claimed an identity can blame a player: an
        unclaimed TCP connection is dropped silently, never renamed into
        somebody else's seat.
        """
        self._unclaimed.pop(transport, None)
        self._heard.pop(transport, None)
        identity = self._seat_map.get(transport)
        if identity is None:
            if not self._renumbered and transport in self.seats:
                identity = transport   # before a migration the seat IS the player
            else:
                # An unclaimed connection after a migration: nobody to blame.
                if _is_server(self.link):
                    self.link.drop(transport)
                return
        if self._identity_map.get(identity) != transport and _is_server(self.link):
            self.link.drop(transport)      # no mapping will clean this seat up
        self._mark_left(identity)

    def _mark_left(self, identity):
        """Host: a player is gone for good (left, lost, or never reconnected)."""
        if identity in self.departed:
            self._forget_transport(identity)
            return
        self.departed.add(identity)
        self._standing["left"].add(identity)
        self._forget_transport(identity)
        if self.others.pop(identity, None) is not None:
            self._pick_watched(force=True)
        if self.match is not None:
            self.match.declare_left(identity)
        self._relay({"type": "event", "seat": identity, "kind": "left"})
        if self._match_should_end():
            self._finish_match()

    def _forget_transport(self, identity):
        """Drop the connection that belongs to ``identity`` (if any)."""
        transport = self._identity_map.pop(identity, None)
        if transport is None:
            return
        self._seat_map.pop(transport, None)
        self._heard.pop(transport, None)
        self._unclaimed.pop(transport, None)
        if _is_server(self.link):
            self.link.drop(transport)

    def _update_identity_watchdog(self):
        """After a migration: claim unclaimed connections, expire silent seats.

        A TCP connection that connected but never sent its resume is not a
        player: it is dropped after a short grace period.  A player who never
        reconnects is declared left once the migration deadline passes, so the
        match can still end and the host role stays with the connected.
        """
        if not self.is_host:
            return
        now = self.now()
        transports = set(self.link.seats()) if _is_server(self.link) else set()
        for transport in list(self._unclaimed):
            if transport not in transports:
                self._unclaimed.pop(transport, None)
            elif now - self._unclaimed[transport] > UNCLAIMED_TIMEOUT_S:
                self._unclaimed.pop(transport, None)
                if _is_server(self.link):
                    self.link.drop(transport)
        if self._claim_deadline is None:
            return
        if now < self._claim_deadline:
            return
        self._claim_deadline = None
        for identity in sorted(set(self._migration_map.values())):
            if identity == 0 or identity in self._claimed or identity in self.departed:
                continue
            if self.match is not None and identity in self.match.left:
                continue
            self._mark_left(identity)

    def _match_should_end(self):
        """Host: the clock is out, or no active player but me is left.

        A guest who is still playing keeps the match alive even after I
        cleared - that is the point of leaving early.  Once only I am active,
        nothing can change the ranking any more.
        """
        if self.match is None:
            return False
        if self.match.clock.expired():
            return True
        active = self.match.active()
        if not active:
            return True
        others = set(self.seats) - {self.seat}
        return (self.seat in active and not (others & active)
                and others <= self.match.left)

    def _on_link_lost(self):
        """Guest: the host's link is gone (or silent) without a result."""
        if self.finished or self._connection_lost:
            return
        self._connection_lost = True
        self._lost_reason = "link"
        self._pause = False
        try:
            self.audio.play("game_over")
        except Exception:       # noqa: BLE001 - audio is optional
            pass

    # ------------------------------------------------------------------ match flow
    def _finish_match(self):
        """Host: settle the ranking and tell everyone still connected."""
        if self.finished or self.match is None:
            return
        lives = {seat: self._lives_of(seat) for seat in self.seats}
        ranking = self.match.ranking(self.names, lives)
        reason = TIMEOUT if self.match.clock.expired() else CLEAR
        self._apply_ranking(ranking, reason, broadcast=True)

    def _apply_ranking(self, ranking, reason, broadcast):
        if self.finished:
            return
        self.ranking = tuple(ranking)
        self.result_reason = reason
        self._frozen_remaining = self._remaining()
        self._pause = False
        self._connection_lost = False    # a late ranking still replaces the lost card
        if broadcast and self.is_host:
            self._send({"type": "result", "reason": reason,
                        "ranking": [entry.to_dict() for entry in self.ranking]})
        try:
            mine = next((e for e in self.ranking if e.seat == self.seat), None)
            self.audio.play("win" if mine is not None and mine.rank == 1 else "game_over")
        except Exception:       # noqa: BLE001 - audio is optional
            pass
        self._refresh_ui()

    def _on_local_event(self, event):
        kind = event.get("kind")
        sounds = {"life_lost": "life_lost", "checkpoint": "life", "shockwave": "shockwave",
                  "extratime": "extratime", "shield": "shield", "unbound": "unbound",
                  "money": "money", "shield_used": "shield_break"}
        if kind in sounds:
            try:
                self.audio.play(sounds[kind])
            except Exception:       # noqa: BLE001 - audio is optional
                pass
        if kind == "life_lost":
            self._send_event(kind, reason=event.get("reason", ""), lives=event.get("lives", 0))
        elif kind == "eliminated":
            self._standing["eliminated"].add(self.seat)
            self._send_event(kind)
            if self.is_host and self.match is not None:
                self.match.declare_eliminated(self.seat)
                if self.match.resolved():
                    self._finish_match()
        elif kind == "cleared":
            self._standing["cleared"][self.seat] = self.duration - self._remaining()
            self._send_event(kind, remaining=self._remaining(),
                             clear_time=self.duration - self._remaining())
            if self.is_host and self.match is not None:
                self.match.claim_clear(self.seat, self._remaining())
                if self.match.resolved():
                    self._finish_match()
            try:
                self.audio.play("win")
            except Exception:       # noqa: BLE001
                pass
        elif kind == "checkpoint":
            self._send_event(kind)
        self._send_state(force=True)

    def _rematch_clicked(self):
        """Rematch goes back to the lobby: ready up again, pick a new map."""
        if not self._link_alive or self._returned:
            return
        self.audio.play("click")
        self._back_to_lobby(announce=True)

    def _back_to_lobby(self, announce=True, players=None):
        """Hand the link back to the lobby (everyone sees the ready screen)."""
        if self._returned:
            return
        self._returned = True
        link = self.link
        self.link = None                 # the lobby owns the link from here on
        from .versus_lobby import VersusLobbyScene, players_to_message

        seat_names = {}
        if players:
            seat_names = {seat: info["name"] for seat, info in players.items()}
        else:
            for seat, name in self.names.items():
                if seat == self.seat or not self.is_host:
                    seat_names[seat] = name
                elif _is_server(link) and seat not in self.departed:
                    if self._identity_map:
                        transport = self._identity_map.get(seat)
                        if transport is not None and transport in link.seats():
                            seat_names[seat] = name
                    elif not self._renumbered and seat in link.seats():
                        # Before a migration the numbers agree; after one an
                        # identity is only present through its mapped
                        # connection, never because a raw seat matches.
                        seat_names[seat] = name
        lobby = VersusLobbyScene(self.manager, peer=link, seat=self.seat,
                                 names=seat_names, map_choice=self.map_choice,
                                 duration=self.duration,
                                 seat_map=dict(self._seat_map),
                                 renumbered=self._renumbered)
        if self.is_host and _is_server(link):
            # Tell the guests to come back too, carrying the real roster, and
            # list only the seats that are still connected.
            roster = {seat: {"name": name, "ready": False}
                      for seat, name in seat_names.items()}
            link.broadcast({"type": "lobby", "players": players_to_message(roster)})
            lobby.players = roster
        elif announce and link is not None:
            link.send({"type": "lobby"})
        self.manager.switch(lobby)

    def _leave_match(self):
        self.audio.play("click")
        if (self.is_host and not self.finished
                and self._other_active_seats()):
            self._start_migration()      # keep the match going for the others
            return
        if not self.finished:
            self._send_event("left")
        self._finish_leave()

    def _finish_leave(self):
        self._migration = None
        link, self.link = self.link, None
        if link is not None:
            try:
                link.flush()
            except Exception:       # noqa: BLE001 - a dead link never stops leaving
                pass
            link.close()
        from .menu import MenuScene
        self.manager.switch(MenuScene(self.manager))

    # ---------------------------------------------------------------- migration
    def _other_active_seats(self):
        """The seats still playing beside me (the ones a host role can go to).

        After a migration only a player that claimed its seat has a live
        connection: electing an unclaimed one would never be answered.
        """
        candidates = [s for s in self.seats
                      if s != self.seat and s in self.others and s not in self.departed]
        if self._claimed:
            return [s for s in candidates if s in self._claimed]
        return candidates

    def _start_migration(self):
        """Host is leaving: ask a random player to take the referee role."""
        import random

        new_host = random.choice(self._other_active_seats())
        self._migration = {"seat": new_host, "deadline": self.now() + 4.0,
                           "address": None, "tried": set()}
        self._send({"type": "migrate_probe", "seat": new_host})

    def _retry_migration(self):
        """Try another successor when the first one never answered."""
        if self._migration.get("address"):
            return False                # this one answered: nothing to retry
        tried = self._migration.setdefault("tried", set())
        tried.add(self._migration.get("seat"))
        candidates = [s for s in self._other_active_seats() if s not in tried]
        if not candidates:
            return False
        import random

        self._migration.update(seat=random.choice(candidates),
                               deadline=self.now() + 4.0, address=None)
        self._send({"type": "migrate_probe", "seat": self._migration["seat"]})
        return True

    def _migration_state(self):
        """Everything the new host needs to continue the match."""
        if self.match is not None:
            cleared = dict(self.match.cleared)
            eliminated = set(self.match.eliminated)
            left = set(self.match.left)
        else:
            cleared = dict(self._standing["cleared"])
            eliminated = set(self._standing["eliminated"])
            left = set(self._standing["left"])
        left.add(self.seat)              # the old host is on its way out
        players = []
        for seat in self.seats:
            players.append({"seat": seat, "name": self._name_of(seat),
                            "clear": cleared.get(seat),
                            "eliminated": seat in eliminated,
                            "left": seat in left,
                            "lives": self._lives_of(seat)})
        return {"duration": self.duration, "remaining": self._remaining(),
                "players": players}

    def _start_relay(self):
        """A player asked to be the successor: open the listener they can join."""
        if self._migration_server is None:
            from ..versus_net import VersusServer
            self._migration_server = VersusServer(port=0)
        if self._migration_server.error:
            self._send({"type": "migrate_address", "seat": self.seat, "address": ""})
            return
        self._send({"type": "migrate_address", "seat": self.seat,
                    "address": f"{local_ip()}:{self._migration_server.port}"})

    def _on_migration_message(self, message, from_seat):
        kind = message.get("type")
        if kind == "migrate_probe" and not self.is_host and not self._migrated:
            if message.get("seat") == self.seat:
                self._start_relay()
        elif kind == "migrate_address" and self.is_host and self._migration is not None:
            if self._seat_map.get(from_seat, from_seat) != self._migration["seat"]:
                return                  # only the chosen successor answers
            address = str(message.get("address") or "")
            if not address:
                return
            self._migration["address"] = address
            self._send({"type": "migrate", "host": self._migration["seat"],
                        "address": address, "state": self._migration_state()})
            self._finish_leave()
        elif kind == "migrate":
            self._on_migrate(message)
        elif kind == "resume" and self.is_host and self._migrated:
            self._on_resume(from_seat, message)
        elif kind == "resume_ok" and self._resuming is not None:
            self._apply_resume(message)

    def _on_migrate(self, message):
        if self.is_host:
            return                      # a host only ever hands over, never takes
        if self._resuming is not None:
            return                      # already reconnecting: one handover at a time
        host_seat = message.get("host")
        address = str(message.get("address") or "")
        state = message.get("state")
        if not isinstance(state, dict) or not address:
            return
        if host_seat == self.seat:
            self._become_host(state)
        else:
            self._start_resume(address)

    def _start_resume(self, address):
        """Reconnect to the new host and ask for a seat there."""
        from ..versus_net import VersusGuest, parse_address
        try:
            host, port = parse_address(address)
        except ValueError:
            self._on_link_lost()
            return
        old, self.link = self.link, VersusGuest(host, port)
        self._resuming = {"deadline": self.now() + 8.0, "sent": False,
                          "seat_was": self.seat}
        if old is not None:
            old.close()

    def _poll_resume(self):
        link = self.link
        if link is None:
            self._resuming = None
            self._on_link_lost()
            return
        for message in link.poll():
            if message.get("type") == "resume_denied":
                # The new host no longer has this seat (it may have timed out):
                # stop waiting and show the neutral lost-connection card.
                self._resuming = None
                self._on_link_lost()
                return
            if message.get("type") == "resume_ok":
                try:
                    self._apply_resume(message)
                except Exception:   # noqa: BLE001 - a bad resume never quits the game
                    log.exception("bad resume answer: %r", message)
                    self._resuming = None
                    self._on_link_lost()
                return
            try:
                self._on_message(message, None)
            except Exception:       # noqa: BLE001 - one bad message is dropped
                log.exception("versus message dropped while resuming: %r", message)
        if not link.connected and not getattr(link, "waiting", False):
            self._resuming = None
            self._on_link_lost()
            return
        if link.connected and not self._resuming["sent"]:
            self._resuming["sent"] = True
            link.send({"type": "resume", "name": self._name_of(self._resuming["seat_was"]),
                       "seat_was": self._resuming["seat_was"]})
        if self.now() > self._resuming["deadline"]:
            self._resuming = None
            self._on_link_lost()

    def _become_host(self, state):
        """This player is the new referee: renumber the seats and take over."""
        if self.is_host:
            return
        old_link, relay = self.link, self._migration_server
        if relay is None:
            return
        self.link = relay
        self._migration_server = None
        self.is_host = True
        players = [p for p in state.get("players") or [] if isinstance(p, dict)
                   and isinstance(p.get("seat"), int)]
        mapping = {}
        for entry in players:
            if entry["seat"] == self.seat:
                mapping[self.seat] = 0
        for entry in players:
            if entry["seat"] not in mapping:
                mapping[entry["seat"]] = len(mapping)
        self._migration_map = mapping
        self.seat = 0
        self.me.seat = 0
        self.names = {mapping[e["seat"]]: str(e.get("name") or "Player")[:24] for e in players}
        self.names.setdefault(0, "Player")
        self.seats = tuple(sorted(self.names))
        self.others = {s: OpponentView(self.level) for s in self.seats if s != 0}
        self._heard = {}
        duration = _number(state.get("duration"))
        if duration is not None and duration > 0:
            self.duration = max(1.0, min(3600.0, duration))
        remaining = _number(state.get("remaining"))
        self.clock = MatchClock(self.duration, now=self.now)
        self.clock.start(max(0.0, min(self.duration, remaining
                                      if remaining is not None else self.duration)))
        self.match = MatchState(self.clock, self.seats)
        for entry in players:
            new = mapping.get(entry["seat"])
            if new is None:
                continue
            clear = _number(entry.get("clear"))
            if clear is not None:
                self.match.cleared[new] = clear
            if entry.get("eliminated"):
                self.match.eliminated.add(new)
            if entry.get("left"):
                self.match.left.add(new)
        self.departed = {mapping[s] for s in self.departed if s in mapping}
        self.departed |= set(self.match.left) - {0}
        self._standing = {
            "cleared": {mapping[s]: t for s, t in self._standing["cleared"].items()
                        if s in mapping},
            "eliminated": {mapping[s] for s in self._standing["eliminated"] if s in mapping},
            "left": {mapping[s] for s in self._standing["left"] if s in mapping},
        }
        # Watched last: the old host just left and must not be the one shown.
        self._pick_watched(force=True)
        self._migrated = True
        self._renumbered = True         # seats were renumbered around the new host
        self._connection_lost = False
        self._zero_since = None
        self._resuming = None
        self._migration = None
        self._claimed = {0}             # identity seats whose owner reconnected
        self._unclaimed = {}            # transport seat -> connected since
        self._claim_deadline = self.now() + RESUME_TIMEOUT_S
        self._seat_map = {}
        self._identity_map = {}
        for entry in players:
            new = mapping.get(entry["seat"])
            view = self.others.get(new) if new is not None else None
            if view is not None:
                try:
                    view.lives = max(0, int(entry.get("lives") or 0))
                except (TypeError, ValueError, OverflowError):
                    pass
        self._clock_sync = None
        self._last_heard = self.now()
        self._link_alive = True
        if old_link is not None:
            old_link.close()

    def _on_resume(self, transport_seat, message):
        """New host: a player reconnected - give them their renamed seat back.

        A resume is accepted at most once per identity and never for a seat
        that was already marked gone: a departed player must not come back as
        a ghost on the roster.  A refused resume is answered at once, so the
        player does not sit in "reconnecting" until its deadline.
        """
        if transport_seat is None or not isinstance(message, dict):
            return
        if transport_seat in self._seat_map:
            return                      # this connection already has a player
        seat_was = message.get("seat_was")
        if isinstance(seat_was, bool) or not isinstance(seat_was, int):
            self._deny_resume(transport_seat)
            return
        new = self._migration_map.get(seat_was)
        if (new is None or new == 0
                or new in self._claimed or new in self.departed
                or (self.match is not None and new in self.match.left)):
            self._deny_resume(transport_seat)
            return
        self._claimed.add(new)
        if set(self._migration_map.values()) - {0} <= self._claimed:
            self._claim_deadline = None     # everybody is back: no expiry needed
        self._seat_map[transport_seat] = new
        self._identity_map[new] = transport_seat
        self._unclaimed.pop(transport_seat, None)
        self.names.setdefault(new, str(message.get("name") or "Player")[:24])
        self._heard[transport_seat] = self.now()
        standing = {"cleared": {}, "eliminated": [], "left": []}
        if self.match is not None:
            standing = {"cleared": {str(s): t for s, t in self.match.cleared.items()},
                        "eliminated": sorted(self.match.eliminated),
                        "left": sorted(self.match.left)}
        self._send({"type": "resume_ok", "seat": new,
                    "players": [{"seat": s, "name": self._name_of(s)} for s in self.seats],
                    "duration": self.duration, "remaining": self._remaining(),
                    "standing": standing},
                   transport_seat)

    def _deny_resume(self, transport_seat):
        """New host: tell a reconnecting player its seat is gone."""
        self._send({"type": "resume_denied"}, transport_seat)

    def _apply_resume(self, message):
        seat = message.get("seat")
        if isinstance(seat, bool) or not isinstance(seat, int) or not 0 < seat < MAX_PLAYERS:
            return                      # a resumed guest is never the host
        self.seat = seat
        self.me.seat = seat
        self.is_host = False
        names = {}
        for entry in message.get("players") or []:
            if isinstance(entry, dict) and isinstance(entry.get("seat"), int):
                names[entry["seat"]] = str(entry.get("name") or "Player")[:24]
        self.names = names or {seat: "Player"}
        self.names.setdefault(seat, "Player")
        self.seats = tuple(sorted(self.names))
        self.others = {s: OpponentView(self.level) for s in self.seats if s != seat}
        self._heard = {}
        duration = _number(message.get("duration"))
        if duration is not None and duration > 0:
            self.duration = max(1.0, min(3600.0, duration))
        remaining = _number(message.get("remaining"))
        self._clock_sync = (self.now(), max(0.0, min(self.duration, remaining
                                                     if remaining is not None else self.duration)))
        self.departed = set()
        self._standing = {"cleared": {}, "eliminated": set(), "left": set()}
        standing = message.get("standing")
        if isinstance(standing, dict):
            cleared = standing.get("cleared")
            if isinstance(cleared, dict):
                for key, value in cleared.items():
                    try:
                        self._standing["cleared"][int(key)] = _number(value)
                    except (TypeError, ValueError):
                        continue
            for key in ("eliminated", "left"):
                value = standing.get(key)
                if isinstance(value, (list, tuple)):
                    for seat_left in value:
                        if isinstance(seat_left, int) and not isinstance(seat_left, bool):
                            self._standing[key].add(seat_left)
        self.departed = set(self._standing["left"]) - {self.seat}
        if self.seat in self._standing["left"]:
            # The host says this seat is already gone: never resume a ghost.
            self._resuming = None
            self._on_link_lost()
            return
        self._pick_watched(force=True)  # after departed is known
        self._connection_lost = False
        self._zero_since = None
        self._resuming = None
        self._migration = None
        self._migrated = False
        # The old host's transport numbering means nothing on the new one.
        self._seat_map = {}
        self._identity_map = {}
        self._renumbered = False
        self._last_heard = self.now()
        self._link_alive = True

    def _update_migration(self):
        """Drive a handover (leaving host, new host or reconnecting player)."""
        if self._migration is not None and self.now() > self._migration["deadline"]:
            if not self._retry_migration():
                self._finish_leave()
            return
        if self._resuming is not None:
            self._poll_resume()
        if self._migrated and self.is_host:
            link = self.link
            if link is not None and _is_server(link):
                link.take_joins()        # players are known by their resume message
                for transport in link.seats():
                    if transport not in self._seat_map:
                        self._unclaimed.setdefault(transport, self.now())
            self._update_identity_watchdog()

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

    # ------------------------------------------------------------------ draw
    def draw(self, surface):
        surface.fill(config.BG)
        self._draw_header(surface)
        self._draw_pane(surface, self.me_pane, self.me_editor, self.me_renderer, local=True)
        if self._window_visible:
            self._draw_opponent_window(surface)
        if self._pause:
            self._draw_pause(surface)
        if self._connection_lost:
            self._draw_lost(surface)
        elif self.finished:
            self._draw_result(surface)

    # --- header -------------------------------------------------------------
    def _draw_header(self, surface):
        bar = pygame.Rect(0, 0, config.WINDOW_W, px(HEADER_H))
        pygame.draw.rect(surface, config.PANEL_BG, bar)
        # One line for both labels: stacked, the CJK font's taller line box
        # makes the two lines overlap even when the glyphs do not.
        name_rect = draw_text(surface, fit_text(self.level.name, px(320), 17, kind="bold"),
                              (px(16), px(4)), 17, config.TEXT, kind="bold")
        draw_text(surface, "Cloud Match", (name_rect.right + px(8), name_rect.centery),
                  12, config.ACCENT, kind="bold", anchor="midleft")

        remaining = self._remaining()
        color = (config.DANGER if remaining <= 30 else
                 config.WARNING if remaining <= 60 else config.TEXT)
        draw_text(surface, fmt_match_clock(remaining),
                  (config.WINDOW_W // 2, px(2)), 34, color, kind="mono", anchor="midtop")
        share = 0.0 if self.duration <= 0 else max(0.0, min(1.0, remaining / self.duration))
        track = pygame.Rect(px(16), bar.bottom - px(5), bar.w - px(32), px(3))
        pygame.draw.rect(surface, config.GRID_MAJOR, track, border_radius=px(2))
        fill = track.copy()
        fill.w = round(track.w * share)
        pygame.draw.rect(surface, color, fill, border_radius=px(2))

        self.focus_button.label = "Hide" if self._window_visible else "Show"
        self.focus_button.draw(surface)
        dot = (self.focus_button.rect.left - px(14), px(20))
        alive = self._link_alive
        pygame.draw.circle(surface, config.SUCCESS if alive else config.DANGER, dot, px(5))
        draw_text(surface, "LAN", (dot[0] - px(8), dot[1]), 13, config.TEXT_DIM,
                  anchor="midright")
        self._draw_roster(surface)

    def _roster_chips(self):
        """[(seat, rect)] of the roster chips in the header (for drawing and clicks)."""
        chips = []
        x = px(16)
        y = px(44)
        w, h, gap = px(178), px(24), px(6)
        for seat in self.seats:
            chips.append((seat, pygame.Rect(x, y, w, h)))
            x += w + gap
        return chips

    def _draw_roster(self, surface):
        for seat, rect in self._roster_chips():
            phase = self._phase_of(seat)
            color = PHASE_COLORS.get(phase, config.TEXT_DIM)
            mine = seat == self.seat
            watched = seat == self.watched
            if seat in self.departed:
                color = config.TEXT_FAINT
            bg = (22, 30, 54) if watched else (16, 22, 42)
            pygame.draw.rect(surface, bg, rect, border_radius=px(4))
            edge = config.ACCENT if watched else (config.PANEL_EDGE if not mine else color)
            pygame.draw.rect(surface, edge, rect, max(1, px(1)), border_radius=px(4))
            label = fit_text(verbatim(self._name_of(seat)), rect.w - px(52), 13)
            draw_text(surface, label, (rect.x + px(8), rect.centery), 13,
                      config.TEXT if not mine else config.ACCENT, anchor="midleft")
            lives = "-" if seat in self.departed else str(self._lives_of(seat))
            draw_text(surface, lives, (rect.right - px(8), rect.centery), 13, color,
                      kind="bold", anchor="midright")

    # --- panes --------------------------------------------------------------
    def _draw_pane(self, surface, pane, editor, renderer, local):
        surface.set_clip(pane)
        pygame.draw.rect(surface, (13, 18, 34), pane)
        pygame.draw.rect(surface, LOCAL_BORDER, pane, max(1, px(1)))
        self._draw_map(surface, renderer, local)
        self._draw_name_row(surface, pane, local)
        editor.draw(surface)
        self.run_button.draw(surface)
        self._draw_status(surface, pane, editor, local)
        surface.set_clip(None)

    def _draw_opponent_window(self, surface):
        """The floating small window on the player you watch.

        Drag its title bar to move it, wheel over it to resize it, F2 to hide
        it: your own playfield always keeps the full screen.
        """
        win = self._window
        surface.set_clip(win)
        layer = pygame.Surface(win.size, pygame.SRCALPHA)
        layer.fill((8, 12, 26, 228))
        surface.blit(layer, win.topleft)
        pygame.draw.rect(surface, OPPONENT_BORDER, win, max(1, px(1)))
        # Title bar: who, how they are doing, and a drag grip.
        bar = pygame.Rect(win.x, win.y, win.w, px(TITLE_H))
        pygame.draw.rect(surface, (20, 26, 46), bar)
        view = self.watched_view
        name = self._name_of(self.watched) if self.watched is not None else "…"
        draw_text(surface, "OPPONENT", (bar.x + px(8), bar.centery), 12, (200, 170, 255),
                  kind="bold", anchor="midleft")
        draw_text(surface, fit_text(verbatim(name), bar.w - px(220), 13),
                  (bar.x + px(78), bar.centery), 13, config.TEXT, anchor="midleft")
        phase = view.phase if view is not None else WAITING
        if bar.w >= px(430):
            draw_text(surface, self._phase_label(phase), (bar.right - px(80), bar.centery), 12,
                      PHASE_COLORS.get(phase, config.TEXT_DIM), kind="bold", anchor="midright")
        for offset in (4, 8, 12):
            pygame.draw.circle(surface, config.TEXT_FAINT, (bar.x + px(offset), bar.centery),
                               px(1))
        self._draw_map(surface, self.opp_renderer, local=False)
        line_y = self.opp_map.bottom + px(6)
        for prefix, text in (("Fx", view.fx_text if view else ""),
                             ("Fy", view.fy_text if view else "")):
            shown = f"{prefix} = {text}" if text else f"{prefix} ="
            draw_text(surface, fit_text(verbatim(shown), win.w - px(16), 13),
                      (win.x + px(8), line_y), 13,
                      config.SYN_VARIABLE if text else config.TEXT_FAINT, kind="mono")
            line_y += px(17)
        surface.set_clip(None)

    def _draw_map(self, surface, renderer, local):
        if local:
            view = self.me
            version = (view.fx_text, view.fy_text, view.section)
        else:
            view = self.watched_view
            version = ((view.fx_text, view.fy_text, view.section)
                       if view is not None else ("", "", 0))
        field = view.field if view is not None else None
        renderer.draw_base(surface, field=field, version=version)
        if view is None:
            return
        level = view.level
        total = section_count(self.level)
        section = view.section
        launch = view.launch_pos if local else None
        if local:
            pickups, holes = view.pickups, view.holes
        else:
            taken = set(map(tuple, view.taken))
            pickups = [SimpleNamespace(center=s.center, radius=s.radius, kind=s.kind,
                                       consumed=tuple(s.center) in taken)
                       for s in getattr(level, "pickups", ())]
            holes = getattr(level, "holes", ())
            destroyed = set(map(tuple, view.destroyed))
            if destroyed:
                level = replace(level, obstacles=tuple(
                    o for o in getattr(level, "obstacles", ())
                    if tuple(o.center) not in destroyed))
        renderer.draw_section(surface, level, section, total, pickups, holes, launch,
                              self._t, self.ship)
        if local:
            points = view.trail_points()
            breaks = getattr(view.flight, "trail_breaks", ()) if view.flight else ()
            renderer.draw_path(surface, points, breaks)
        else:
            renderer.draw_path(surface, view.trail)
        pos = view.position if local else view.pos
        renderer.draw_ship(surface, pos, view.heading, self.ship)
        if local and view.flight is not None:
            renderer.draw_velocity(surface, pos, (view.flight.vx, view.flight.vy))

    def _draw_name_row(self, surface, pane, local):
        panel = panel_rect(pane, self.me_map if local else self.opp_map)
        x, y = panel.x, panel.y + px(12)
        color = config.ACCENT if local else (200, 170, 255)
        who = "YOU" if local else "OPPONENT"
        draw_text(surface, who, (x, y), 13, color, kind="bold", anchor="midleft")
        name_x = x + px(78)
        name = self._name_of(self.seat) if local else (
            self._name_of(self.watched) if self.watched is not None else "…")
        draw_text(surface, fit_text(verbatim(name), px(180), 16),
                  (name_x, y), 16, config.TEXT, anchor="midleft")
        phase = self._phase_of(self.seat) if local else (
            self.watched_view.phase if self.watched_view is not None else WAITING)
        draw_text(surface, self._phase_label(phase), (name_x + px(188), y), 13,
                  PHASE_COLORS.get(phase, config.TEXT_DIM), kind="bold", anchor="midleft")
        self._draw_lives(surface, panel.right, self._lives_of(self.seat) if local
                         else (self.watched_view.lives if self.watched_view else 0), y)

    def _draw_lives(self, surface, right, lives, y):
        from .. import sprites

        value = _number(lives)
        lives = 0 if value is None else max(0, int(value))
        max_lives = max(lives, int(_number(getattr(self.level, "lives", 0)) or 0))
        shown = min(max_lives, 8)
        size = px(15)
        for index in range(shown):
            center = (right - (shown - index) * (size + px(3)), y)
            try:
                sprites.draw_ship_icon(surface, center, size, self.ship, alive=index < lives)
            except Exception:   # noqa: BLE001 - an icon never stops the match
                pygame.draw.circle(surface, config.SUCCESS if index < lives else config.TEXT_FAINT,
                                   center, px(4))
        if max_lives > shown:
            draw_text(surface, f"×{lives}", (right - shown * (size + px(3)) - px(6), y),
                      13, config.TEXT_DIM, anchor="midright")

    def _phase_label(self, phase):
        return {FLIGHT: "FLYING", CLEARED: "CLEARED", ELIMINATED: "OUT OF LIVES",
                WAITING: "WAITING"}.get(phase, "EDITING")

    def _draw_status(self, surface, pane, editor, local):
        panel = panel_rect(pane, self.me_map if local else self.opp_map)
        y = editor.rect.bottom + px(12)
        left = panel.x
        view = self.me if local else self.watched_view
        phase = view.phase if view is not None else WAITING
        color, text = config.TEXT_DIM, ""
        if phase == FLIGHT:
            text = t("Flight time left: {seconds} s", seconds=f"{view.time_left:.1f}")
            color = config.WARNING
            track = pygame.Rect(left, y + px(18), panel.w, px(4))
            pygame.draw.rect(surface, config.GRID_MAJOR, track, border_radius=px(2))
            limit = max(1e-6, _number(getattr(view.level, "time_limit", None)) or 1e-6)
            fill = track.copy()
            fill.w = round(track.w * max(0.0, min(1.0, view.time_left / limit)))
            pygame.draw.rect(surface, config.WARNING, fill, border_radius=px(2))
        elif phase == CLEARED:
            text, color = "Cleared! You can leave (Esc) or keep watching.", config.SUCCESS
            if not local:
                text = "Cleared!"
        elif phase == ELIMINATED:
            text, color = "Out of lives - watching the others", config.DANGER
        elif view is not None and not view.valid:
            text, color = "Fix the formula to launch", config.DANGER
        elif local:
            text = "Enter: launch · Esc: menu · F2: focus · F3: next player"
        else:
            text = "Editing their field…"
        draw_text(surface, text, (left, y), 14, color)

    # --- overlays -----------------------------------------------------------
    def _draw_pause(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = pygame.Rect(0, 0, px(560), px(420))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.PANEL_EDGE, card, max(1, px(1)), border_radius=px(8))
        draw_text(surface, "MENU", (card.centerx, card.y + px(28)), 34, config.TEXT,
                  kind="bold", anchor="center")
        draw_text(surface, "The match clock keeps running.", (card.centerx, card.y + px(66)),
                  15, config.WARNING, anchor="center")
        # Where everyone stands right now - shown before you leave early.
        draw_text(surface, "STANDING", (card.x + px(40), card.y + px(96)), 12,
                  config.TEXT_FAINT, kind="bold")
        y = card.y + px(120)
        for entry in self._provisional_ranking():
            color = (config.SUCCESS if entry.rank == 1 else
                     config.TEXT if entry.status != LEFT else config.TEXT_FAINT)
            if entry.seat == self.seat:
                row = pygame.Rect(card.x + px(30), y - px(10), card.w - px(60), px(26))
                pygame.draw.rect(surface, (24, 32, 56), row, border_radius=px(4))
            draw_text(surface, str(entry.rank), (card.x + px(44), y), 15, color,
                      kind="bold", anchor="midleft")
            draw_text(surface, fit_text(verbatim(entry.name), px(260), 15),
                      (card.x + px(72), y), 15, color, anchor="midleft")
            if entry.status == CLEARED and entry.clear_time is not None:
                detail = t("cleared at {time}", time=fmt_match_clock(entry.clear_time))
            elif entry.status == LEFT:
                detail = "left the match"
            elif entry.status == ELIMINATED:
                detail = "out of lives"
            else:
                detail = "playing"
            draw_text(surface, detail, (card.right - px(40), y), 13, config.TEXT_DIM,
                      anchor="midright")
            y += px(28)
        draw_text(surface, "Esc: resume", (card.centerx, card.y + px(250)), 14,
                  config.TEXT_DIM, anchor="center")
        self.resume_button.draw(surface)
        self.leave_button.draw(surface)

    def _draw_result(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 210))
        surface.blit(shade, (0, 0))
        card = self._overlay_card()
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        draw_text(surface, "RANKING", (card.centerx, card.y + px(26)), 38, config.TEXT,
                  kind="bold", anchor="center")
        y = card.y + px(78)
        for entry in self.ranking:
            color = (config.SUCCESS if entry.rank == 1 else
                     config.TEXT if entry.status != LEFT else config.TEXT_FAINT)
            if entry.seat == self.seat:
                row = pygame.Rect(card.x + px(30), y - px(12), card.w - px(60), px(34))
                pygame.draw.rect(surface, (24, 32, 56), row, border_radius=px(4))
            draw_text(surface, str(entry.rank), (card.x + px(52), y), 20, color,
                      kind="bold", anchor="midleft")
            draw_text(surface, fit_text(verbatim(entry.name), px(300), 17),
                      (card.x + px(92), y), 17, color, anchor="midleft")
            if entry.status == CLEARED and entry.clear_time is not None:
                detail = t("cleared at {time}", time=fmt_match_clock(entry.clear_time))
            elif entry.status == LEFT:
                detail = "left the match"
            elif entry.status == ELIMINATED:
                detail = "out of lives"
            else:
                detail = "did not clear"
            draw_text(surface, detail, (card.right - px(52), y), 15, config.TEXT_DIM,
                      anchor="midright")
            y += px(40)
        draw_text(surface, t("Match clock: {clock}", clock=fmt_match_clock(self._remaining())),
                  (card.centerx, card.y + px(268)), 15, config.TEXT_DIM, anchor="center")
        if not self._link_alive:
            note = "The host left" if not self.is_host else "Opponent disconnected"
            draw_text(surface, note, (card.centerx, card.y + px(296)), 15,
                      config.DANGER, anchor="center")
        if self.is_host:
            self.rematch_button.enabled = True
            self.rematch_button.draw(surface)
        else:
            draw_text(surface, "The host can start a rematch",
                      (card.centerx, card.y + px(330)), 15, config.TEXT_DIM, anchor="center")
        self.menu_button.draw(surface)

    def _overlay_card(self):
        """The card shared by the ranking and the lost-connection screens."""
        card = pygame.Rect(0, 0, px(680), px(420))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2 - px(10))
        return card

    def _draw_lost(self, surface):
        """The guest's link died without a result: say so, award nothing."""
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 210))
        surface.blit(shade, (0, 0))
        card = self._overlay_card()
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.DANGER, card, max(1, px(2)), border_radius=px(8))
        draw_text(surface, "CONNECTION LOST", (card.centerx, card.y + px(60)), 40,
                  config.DANGER, kind="bold", anchor="center")
        draw_text(surface, "The match ended without a result.", (card.centerx, card.y + px(130)),
                  17, config.TEXT, anchor="center")
        draw_text(surface, "The host may have quit or crashed; nothing is awarded.",
                  (card.centerx, card.y + px(160)), 15, config.TEXT_DIM, anchor="center")
        if getattr(self, "_lost_reason", "link") == "timeout":
            draw_text(surface, "The clock ran out and no ranking arrived from the host.",
                      (card.centerx, card.y + px(190)), 15, config.WARNING, anchor="center")
        self.menu_button.draw(surface)

    def on_exit(self):
        if self._migration_server is not None:
            self._migration_server.close()
            self._migration_server = None
        if self.link is not None:
            self.link.close()
            self.link = None


__all__ = ["VersusScene"]
