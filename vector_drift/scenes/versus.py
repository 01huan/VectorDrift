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
                            RankEntry, Snapshot, fmt_match_clock, load_level)
from ..versus_player import OpponentView, VersusPlayer
from .base import Scene
from .versus_layout import (DIVIDER_H, HEADER_H, OPPONENT_SHARE, clamp_share, divider_y,
                            is_compact, map_rect, pane_heights, panel_rect, share_from_divider)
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


def _is_server(link):
    """The hosting side: the real VersusServer, or a test double with its role."""
    return getattr(link, "role", "") == "host"


class VersusScene(Scene):
    music = "challenge"

    def __init__(self, manager, link, map_choice, seat, names, duration=None,
                 now=time.monotonic):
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
        self.duration = float(duration if duration is not None else config.VERSUS_MATCH_SECONDS)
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
        self._heard = {s: self.now() for s in self.seats}
        self._link_alive = link is not None
        self._connection_lost = False
        self._zero_since = None
        self._returned = False
        self._lost_reason = "link"       # why a guest's match ended without a result
        preferences = getattr(manager, "preferences", None)
        self._share = clamp_share(getattr(preferences, "versus_split", OPPONENT_SHARE))
        self._focus = getattr(preferences, "versus_focus", False) is True
        self._pause = False
        self._dragging = False
        self._drag_at = 0.0
        self.departed = set()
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
        self.them_editor = CodeEditor((0, 0), px(100), title="OPPONENT FIELD")
        self.them_editor.enabled = False
        self.them_editor.focused = False

        self.run_button = IconButton((0, 0, px(24), px(22)), "play", color=(137, 209, 133))
        self.focus_button = Button((0, 0, px(96), px(30)), "Focus", style="plain", font_size=14)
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
        self.resume_button.rect.midbottom = (cx - px(100), config.WINDOW_H // 2 + px(90))
        self.leave_button.rect = pygame.Rect(0, 0, px(180), px(44))
        self.leave_button.rect.midbottom = (cx + px(100), config.WINDOW_H // 2 + px(90))

    # ------------------------------------------------------------------ layout
    def _relayout(self):
        area = config.WINDOW_H - px(HEADER_H)
        opp_h, me_h = pane_heights(self._share, self._focus, area)
        top = px(HEADER_H)
        self.opp_pane = pygame.Rect(0, top, config.WINDOW_W, opp_h)
        if self._focus:
            self.me_pane = pygame.Rect(0, top + opp_h, config.WINDOW_W, me_h)
            self.divider_rect = pygame.Rect(0, 0, 0, 0)
        else:
            self.me_pane = pygame.Rect(0, top + opp_h + px(DIVIDER_H), config.WINDOW_W, me_h)
            self.divider_rect = pygame.Rect(0, divider_y(self._share), config.WINDOW_W,
                                           px(DIVIDER_H))
            self.opp_map = map_rect(self.opp_pane)
            self.opp_renderer.set_rect(self.opp_map)
            if not is_compact(self.opp_pane.height):
                self._place_pane_widgets(self.opp_pane, self.opp_map, self.them_editor,
                                        remote=True)
        self.me_map = map_rect(self.me_pane)
        self.me_renderer.set_rect(self.me_map)
        self._place_pane_widgets(self.me_pane, self.me_map, self.me_editor, remote=False)

    def _place_pane_widgets(self, pane, map_, editor, remote):
        if self._focus and remote:
            return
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
        if self.is_host:
            for seat, message in link.poll():
                self._heard[seat] = self.now()
                try:
                    self._on_message(message, seat)
                except Exception:   # noqa: BLE001 - one bad message is dropped
                    log.exception("versus message dropped: %r", message)
                if self._returned:
                    return
            for seat in list(link.seats()):
                if not link.connected(seat):
                    self._on_seat_gone(seat)
                elif self.now() - self._heard.get(seat, self.now()) > WATCHDOG_S:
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
            self._link_alive = link.connected
            if not self._link_alive or self.now() - self._last_heard > WATCHDOG_S:
                self._on_link_lost()

    def _on_message(self, message, from_seat=None):
        kind = message.get("type")
        if kind == "state":
            if from_seat is not None:
                message = dict(message, seat=from_seat)    # trust the transport seat
            try:
                snapshot = Snapshot.from_dict(message)
            except ValueError:
                return
            if snapshot.seat == self.seat:
                return
            view = self.others.get(snapshot.seat)
            if view is not None:
                view.apply(snapshot)
                if snapshot.seat == self.watched:
                    self._sync_opponent_editor()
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
        seat = from_seat if from_seat is not None else message.get("seat")
        if isinstance(seat, bool) or not isinstance(seat, int):
            return
        if seat == self.seat:
            return
        kind = message.get("kind")
        self._heard[seat] = self.now()
        if kind == "left":
            self.departed.add(seat)
            self.others.pop(seat, None)      # a leaver is no longer watchable
            self._pick_watched(force=True)
            if self.is_host and self.match is not None:
                self.match.declare_left(seat)
                if _is_server(self.link):
                    self.link.drop(seat)
                self._relay({"type": "event", "seat": seat, "kind": "left"})
                if self._match_should_end():
                    self._finish_match()
        elif kind == "cleared" and self.is_host and self.match is not None:
            if self.match.claim_clear(seat, message.get("remaining")):
                self._relay({"type": "event", "seat": seat, "kind": "cleared"})
            if self._match_should_end():
                self._finish_match()
        elif kind == "eliminated" and self.is_host and self.match is not None:
            self.match.declare_eliminated(seat)
            self._relay({"type": "event", "seat": seat, "kind": "eliminated"})
            if self._match_should_end():
                self._finish_match()
        elif kind in ("launch", "life_lost", "checkpoint"):
            self._relay(message, exclude=from_seat)

    def _on_seat_gone(self, seat):
        """Host: one guest's link is gone (closed or silent)."""
        if seat in self.departed:
            return
        self.departed.add(seat)
        if _is_server(self.link):
            self.link.drop(seat)
        self._heard.pop(seat, None)
        if self.others.pop(seat, None) is not None:
            self._pick_watched(force=True)
        if self.match is not None:
            self.match.declare_left(seat)
            self._relay({"type": "event", "seat": seat, "kind": "left"})
            if self._match_should_end():
                self._finish_match()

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
        return not active or active == {self.seat}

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

    def _sync_opponent_editor(self):
        view = self.watched_view
        lines = [view.fx_text, view.fy_text] if view is not None else ["", ""]
        if list(self.them_editor.lines) != lines:
            self.them_editor.set_lines(lines, record=False)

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
            self._send_event(kind)
            if self.is_host and self.match is not None:
                self.match.declare_eliminated(self.seat)
                if self.match.resolved():
                    self._finish_match()
        elif kind == "cleared":
            self._send_event(kind, remaining=self._remaining())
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
                elif _is_server(link) and seat in link.seats():
                    seat_names[seat] = name
        lobby = VersusLobbyScene(self.manager, peer=link, seat=self.seat,
                                 names=seat_names, map_choice=self.map_choice,
                                 duration=self.duration)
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
        if not self.finished:
            self._send_event("left")
        if self.link is not None:
            self.link.close()
        from .menu import MenuScene
        self.manager.switch(MenuScene(self.manager))

    # ------------------------------------------------------------------ input
    def handle_event(self, event):
        if self.finished or self._connection_lost:
            self._result_event(event)
            return
        if self._pause:
            self._pause_event(event)
            return
        if self._divider_event(event):
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F3:
            self._cycle_watched()
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for seat, rect in self._roster_chips():
                if rect.collidepoint(event.pos):
                    if seat != self.seat and seat in self.others:
                        self.watched = seat
                        self._sync_opponent_editor()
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
            self._toggle_focus()
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._pause = True
            self.audio.play("click")
            return
        if self.focus_button.handle_event(event) == "click":
            self._toggle_focus()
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

    def _divider_event(self, event):
        if self._focus:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.divider_rect.inflate(0, px(8)).collidepoint(event.pos):
                self._dragging = True
                self._drag_at = 0.0
                return True
        elif event.type == pygame.MOUSEMOTION and self._dragging:
            self._share = share_from_divider(event.pos[1])
            if time.monotonic() - self._drag_at >= DRAG_REBUILD_S:
                self._drag_at = time.monotonic()
                self._relayout()
            return True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._dragging:
            self._dragging = False
            self._relayout()
            self._remember_layout()
            return True
        return False

    def _remember_layout(self):
        """Keep the split and focus habit for the next launch (local settings)."""
        preferences = getattr(self.manager, "preferences", None)
        if preferences is None:
            return
        preferences.versus_split = float(self._share)
        preferences.versus_focus = bool(self._focus)
        try:
            preferences.save()
        except Exception:           # noqa: BLE001 - a setting never stops a match
            log.debug("versus layout preference not saved", exc_info=True)

    def _toggle_focus(self):
        self.audio.play("click")
        self._focus = not self._focus
        self.focus_button.label = "Split" if self._focus else "Focus"
        self._relayout()
        self._remember_layout()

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
            return
        if self.resume_button.handle_event(event) == "click":
            self.audio.play("click")
            self._pause = False
        elif self.leave_button.handle_event(event) == "click":
            self._leave_match()

    def _result_event(self, event):
        if not self._connection_lost:
            if self.rematch_button.handle_event(event) == "click":
                self._rematch_clicked()
                return
        if self.menu_button.handle_event(event) == "click":
            self._leave_match()

    # ------------------------------------------------------------------ update
    def update(self, dt):
        self._t += dt
        self._poll()
        if not self.finished and not self._connection_lost:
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
        if self._focus:
            self._draw_opponent_strip(surface)
        else:
            self._draw_pane(surface, self.opp_pane, self.them_editor, self.opp_renderer,
                            local=False)
            self._draw_divider(surface)
        self._draw_pane(surface, self.me_pane, self.me_editor, self.me_renderer, local=True)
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
        draw_text(surface, self.level.name, (px(16), px(4)), 17, config.TEXT, kind="bold")
        draw_text(surface, "Cloud Match", (px(16), px(24)), 12, config.ACCENT, kind="bold")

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

        self.focus_button.label = "Split" if self._focus else "Focus"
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
        if not local and (self.watched is None or is_compact(pane.height)):
            self._draw_compact_opponent(surface, pane)
            surface.set_clip(None)
            return
        pygame.draw.rect(surface, (13, 18, 34), pane)
        border = LOCAL_BORDER if local else OPPONENT_BORDER
        pygame.draw.rect(surface, border, pane, max(1, px(1)))
        self._draw_map(surface, renderer, local)
        self._draw_name_row(surface, pane, local)
        if not (self._focus and not local):
            editor.draw(surface)
            if local:
                self.run_button.draw(surface)
            self._draw_status(surface, pane, editor, local)
        surface.set_clip(None)

    def _draw_compact_opponent(self, surface, pane):
        """The small-window opponent view: live map, formulas and status only."""
        pygame.draw.rect(surface, (13, 18, 34), pane)
        pygame.draw.rect(surface, OPPONENT_BORDER, pane, max(1, px(1)))
        view = self.watched_view
        self._draw_map(surface, self.opp_renderer, local=False)
        panel = panel_rect(pane, self.opp_map)
        y = panel.y + px(10)
        draw_text(surface, "OPPONENT", (panel.x, y), 12, (200, 170, 255), kind="bold",
                  anchor="midleft")
        name = self._name_of(self.watched) if self.watched is not None else "…"
        draw_text(surface, fit_text(verbatim(name), px(170), 13),
                  (panel.x + px(74), y), 13, config.TEXT, anchor="midleft")
        phase = view.phase if view is not None else WAITING
        draw_text(surface, self._phase_label(phase), (panel.x + px(260), y), 12,
                  PHASE_COLORS.get(phase, config.TEXT_DIM), kind="bold", anchor="midleft")
        self._draw_lives(surface, panel.right, self._lives_of(self.watched)
                         if self.watched is not None else 0, y)
        line_y = y + px(16)
        for prefix, text in (("Fx", view.fx_text if view else ""),
                             ("Fy", view.fy_text if view else "")):
            shown = f"{prefix} = {text}" if text else f"{prefix} ="
            draw_text(surface, fit_text(verbatim(shown), panel.w - px(4), 13),
                      (panel.x, line_y), 13,
                      config.SYN_VARIABLE if text else config.TEXT_FAINT, kind="mono")
            line_y += px(17)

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

        lives = max(0, int(lives))
        max_lives = max(lives, int(self.level.lives))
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
            limit = max(1e-6, float(view.level.time_limit))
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

    def _draw_opponent_strip(self, surface):
        strip = self.opp_pane
        pygame.draw.rect(surface, (13, 18, 34), strip)
        pygame.draw.rect(surface, OPPONENT_BORDER, strip, max(1, px(1)))
        view = self.watched_view
        x, y = strip.x + px(18), strip.centery
        draw_text(surface, "OPPONENT", (x, y), 13, (200, 170, 255), kind="bold", anchor="midleft")
        name = self._name_of(self.watched) if self.watched is not None else "…"
        draw_text(surface, fit_text(verbatim(name), px(200), 16), (x + px(104), y), 16,
                  config.TEXT, anchor="midleft")
        phase = view.phase if view is not None else WAITING
        draw_text(surface, self._phase_label(phase), (x + px(320), y), 13,
                  PHASE_COLORS.get(phase, config.TEXT_DIM), kind="bold", anchor="midleft")
        self._draw_lives(surface, x + px(540), view.lives if view else 0, y)
        draw_text(surface, "F2: show the split", (strip.right - px(16), y), 13,
                  config.TEXT_FAINT, anchor="midright")

    def _draw_divider(self, surface):
        rect = self.divider_rect
        hover = rect.collidepoint(pygame.mouse.get_pos()) or self._dragging
        pygame.draw.rect(surface, config.PANEL_BG, rect)
        color = config.ACCENT if hover else config.PANEL_EDGE
        pygame.draw.line(surface, color, (rect.x, rect.centery), (rect.right, rect.centery),
                         max(1, px(2)))
        cx = rect.centerx
        for offset in (-px(18), 0, px(18)):
            pygame.draw.circle(surface, color, (cx + offset, rect.centery), px(3))

    # --- overlays -----------------------------------------------------------
    def _draw_pause(self, surface):
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((5, 8, 18, 200))
        surface.blit(shade, (0, 0))
        card = pygame.Rect(0, 0, px(520), px(300))
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.PANEL_EDGE, card, max(1, px(1)), border_radius=px(8))
        draw_text(surface, "MENU", (card.centerx, card.y + px(36)), 34, config.TEXT,
                  kind="bold", anchor="center")
        draw_text(surface, "The match clock keeps running.", (card.centerx, card.y + px(84)),
                  16, config.WARNING, anchor="center")
        draw_text(surface, "Esc: resume", (card.centerx, card.y + px(112)), 14,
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
            draw_text(surface, "Opponent disconnected",
                      (card.centerx, card.y + px(296)), 15, config.DANGER, anchor="center")
        self.rematch_button.enabled = self._link_alive
        self.rematch_button.draw(surface)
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
        if self.link is not None:
            self.link.close()
            self.link = None


__all__ = ["VersusScene"]
