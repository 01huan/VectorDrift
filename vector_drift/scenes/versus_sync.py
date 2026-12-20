"""LAN Match: messages on the wire, the host's referee duties and the match
flow.
"""

from __future__ import annotations

import logging

from .. import config
from ..versus_match import CLEAR, FLIGHT, HOST_SEAT, MAX_PLAYERS, TIMEOUT, RankEntry, Snapshot
from .versus_shared import UNCLAIMED_TIMEOUT_S, WATCHDOG_S, _is_server, _number

log = logging.getLogger(__name__)


class VersusSyncMixin:
    """VersusScene methods: see the module docstring."""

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
                elif not self.finished and now - self._heard.get(seat, now) > WATCHDOG_S:
                    # After the result nobody needs to send anything any more:
                    # only a closed socket still means the guest is gone.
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
            ranking = message.get("ranking")
            for item in ranking if isinstance(ranking, (list, tuple)) else ():
                try:
                    entries.append(RankEntry.from_dict(item))
                except ValueError:
                    continue
            if entries:
                self._apply_ranking(entries, str(message.get("reason") or ""), broadcast=False)
        elif kind == "lobby" and not self.is_host:
            # Only a host sends it; a guest's message is not the host's word.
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
        if not 0 <= seat < MAX_PLAYERS:
            return                      # a peer cannot name an invented seat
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
                                 duration=self.duration, preview=self.preview_enabled,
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
