"""LAN Match lobby: hosting and joining, the roster of seats and identities,
ready and start, and the lobby messages.
"""

from __future__ import annotations

import logging
import time

from ..versus_match import (HOST_SEAT, MAX_PLAYERS, PROTOCOL_VERSION, MapChoice, load_level,
                            selectable_maps, wire_preview)
from ..versus_net import VersusGuest, VersusServer, parse_address
from .versus_lobby_shared import (JOIN_TIMEOUT_S, players_from_message, players_to_message,
                                  wire_duration)

log = logging.getLogger(__name__)


class LobbyNetMixin:
    """VersusLobbyScene methods: see the module docstring."""

    def _start_hosting(self):
        if not self._can_enter():
            self.audio.play("error")
            return
        self.audio.play("click")
        nickname = self._nickname()
        self.session.versus_nickname = nickname
        self.mode = "host"
        self.seat = HOST_SEAT
        self.error = ""
        self._started = False
        self.players = {HOST_SEAT: {"name": nickname, "ready": False}}
        self.seat_map = {}
        self._identity_map = {}
        self._pending = {}
        self.peer = VersusServer()
        if self.peer.error:
            self.error = self.peer.error
            self.mode = "choose"
            self.peer = None

    def _start_joining(self):
        if not self._can_enter():
            self.audio.play("error")
            return
        self.audio.play("click")
        self.session.versus_nickname = self._nickname()
        self.mode = "join"
        self.seat = None
        self.error = ""
        self.status = ""
        self._join_sent = False

    def _connect(self):
        address = self.ip_input.text
        try:
            host, port = parse_address(address)
        except ValueError:
            self.error = "Enter the host address, for example 192.168.1.10"
            self.audio.play("error")
            return
        self.session.versus_address = address
        self.audio.play("click")
        self.error = ""
        self.status = "Connecting…"
        self._join_sent = False
        self.peer = VersusGuest(host, port)

    def _send(self, message, seat=None):
        if self.peer is None:
            return 0
        if getattr(self.peer, "role", "") == "host":
            if seat is None:
                return self.peer.broadcast(message)
            return 1 if self.peer.send(seat, message) else 0
        return 1 if self.peer.send(message) else 0

    def _broadcast_players(self):
        self._send({"type": "players", "players": players_to_message(self.players)})

    def _begin_ready(self):
        self.mode = "ready"
        self.status = ""
        self.error = ""

    # --- transport vs identity ------------------------------------------------
    def _identity_of(self, transport):
        """The player identity behind a connection, or None.

        A connection only owns a player once it introduced itself (its
        ``seat_map`` entry).  In a renumbered room - a rematch after a host
        migration - a bare TCP connection must never be renamed into a
        player just because its seat number matches one.
        """
        if transport is None:
            return None
        mapped = self.seat_map.get(transport)
        if mapped is not None:
            return mapped
        if self._renumbered or transport in self._pending:
            return None
        return transport

    def _free_identity(self):
        for identity in range(1, MAX_PLAYERS):
            if identity not in self.players and identity not in self._identity_map:
                return identity
        return None

    def _forget_transport(self, transport):
        """Drop one connection and the roster entry it owned (if any).

        A transport that was still pending (it never introduced itself) owns
        nobody: it is never renamed into a player by its seat number.  The
        ``transport == identity`` fallback only applies when no other
        connection already owns that identity.
        """
        pending = self._pending.pop(transport, None)
        identity = self.seat_map.get(transport)
        if (identity is None and pending is None and transport in self.players
                and not self._renumbered
                and transport not in self._identity_map
                and transport not in self.seat_map.values()):
            identity = transport        # pre-migration: the seat is the player
        if identity is not None:
            self._drop_identity(identity)
        if self.peer is not None and getattr(self.peer, "role", "") == "host":
            self.peer.drop(transport)
        return identity

    def _drop_identity(self, identity):
        """Remove a player and every mapping that points at it (no stale seats)."""
        self._identity_map.pop(identity, None)
        for transport, mapped in list(self.seat_map.items()):
            if mapped != identity:
                continue
            self.seat_map.pop(transport, None)
            self._pending.pop(transport, None)
            if self.peer is not None and getattr(self.peer, "role", "") == "host":
                self.peer.drop(transport)
        self.players.pop(identity, None)

    def _transport_of(self, identity):
        """The connection of an identity, falling back to the same number."""
        transport = self._identity_map.get(identity)
        if (transport is None and not self._renumbered
                and self.peer is not None and self.peer.connected(identity)):
            transport = identity
            self.seat_map[identity] = identity
            self._identity_map[identity] = identity
        return transport

    def _accept_map(self, data):
        """A map from the wire, or None when it is malformed or unknown here."""
        try:
            choice = MapChoice.from_dict(data)
        except ValueError:
            return None
        if choice.snapshot is not None:
            # A player-made/community level: make sure it builds before the
            # match opens on it (it is somebody else's data).
            try:
                load_level(choice)
            except (ValueError, KeyError, TypeError, OverflowError):
                self.error = "The other player picked a map this game version cannot build"
                return None
            return choice
        if choice.level_id not in selectable_maps():
            self.error = "The other player picked a map this game version does not have"
            return None
        return choice

    def _refuse_map(self):
        self._start_pending = False     # a refused start must not open a match later
        self.error = self.error or "The other player picked a map this game version does not have"
        if self.peer is not None:
            self.peer.close()
        self.mode = "join" if not self.is_host else "choose"

    def _leave_room(self):
        """Leave the room but stay in the LAN Match screens."""
        self.audio.play("click")
        if self.peer is not None:
            self.peer.close()
            self.peer = None
        self.players = {}
        self._pending = {}
        self.seat_map = {}
        self._identity_map = {}
        self._started = False
        self._join_sent = False
        self.error = ""
        self.status = ""
        if self.is_host:
            self.mode = "choose"
        else:
            self.seat = None
            self.mode = "join"          # the address is kept for a retry

    def _toggle_ready(self):
        self.audio.play("click")
        if self.mode != "ready":
            return
        mine = self.players.setdefault(self.seat, {"name": self._nickname(), "ready": False})
        mine["ready"] = not mine["ready"]
        if self.is_host:
            self._broadcast_players()
            self._maybe_start()
        else:
            self._send({"type": "ready", "ready": mine["ready"]})

    def _toggle_preview(self):
        """Host: turn the match's trajectory preview on or off for everyone."""
        if not self.is_host or any(info["ready"] for info in self.players.values()):
            return                      # locked once someone is ready, like map and time
        self.preview_enabled = not self.preview_enabled
        self._send({"type": "preview", "enabled": self.preview_enabled})
        self.audio.play("click")

    def _maybe_start(self):
        """The host starts when every connected player is ready (at least two)."""
        if not self.is_host or self._started or len(self.players) < 2:
            return
        if all(info["ready"] for info in self.players.values()):
            self._host_start()

    def _host_start(self):
        if self._started:
            return
        targets = []
        for identity in sorted(self.players):
            if identity == self.seat:
                continue
            transport = self._transport_of(identity)
            if transport is None or self.peer is None or not self.peer.connected(transport):
                # Never start for half a room: the others would open a match
                # this host does not join.
                self.error = "Waiting for a player to reconnect"
                return
            targets.append(transport)
        # Connections that never introduced themselves are not part of the
        # room: refuse them now, so no half-welcomed player is left hanging
        # on a link the match scene takes over.
        for transport in list(self.peer.seats()):
            if transport not in targets:
                self._send({"type": "error", "error": "started"}, transport)
                self._forget_transport(transport)
        message = {"type": "start", "map": self.map_choice.to_dict(),
                   "duration": float(self.duration),
                   "preview": self.preview_enabled,
                   "players": players_to_message(self.players)}
        self._started = True
        sent = [transport for transport in targets if self._send(message, transport)]
        if len(sent) < len(targets) or not self._open_match():
            # The start went out (or failed halfway) but no match opened here:
            # send the started players back to the lobby so nobody is
            # stranded in a half-started match.
            for transport in sent:
                self._send({"type": "lobby",
                            "players": players_to_message(self.players)}, transport)
            self._started = False
            self.error = self.error or "Could not start the match for every player"
            return

    def _open_match(self):
        peer = self.peer
        self.peer = None                  # the match scene owns the link now
        from .versus import VersusScene
        names = {seat: info["name"] for seat, info in self.players.items()}
        try:
            scene = VersusScene(self.manager, peer, self.map_choice, self.seat,
                               names, duration=self.duration,
                               preview_enabled=self.preview_enabled,
                               seat_map=dict(self.seat_map))
        except Exception:   # noqa: BLE001 - a bad map must not quit the game
            log.exception("could not open the LAN Match")
            self.peer = peer
            self.error = "Could not start the match"
            self._started = False
            return False
        self.manager.switch(scene)
        return True

    # ------------------------------------------------------------------ network
    def _poll_network(self):
        peer = self.peer
        if peer is None:
            return
        if self.is_host:
            for seat in peer.take_joins():
                # A connection is only a candidate until it introduces itself.
                self._pending[seat] = time.monotonic()
            for seat, message in peer.poll():
                self._on_message(message, seat)
                if self.peer is not peer:
                    return
            for seat in list(self._pending):
                if seat not in peer.seats():
                    self._pending.pop(seat, None)
                elif time.monotonic() - self._pending[seat] > JOIN_TIMEOUT_S:
                    self._pending.pop(seat, None)
                    self._forget_transport(seat)   # silent seat: free it for someone real
            for seat in list(peer.seats()):
                if not peer.connected(seat):
                    if self._forget_transport(seat) is not None:
                        self._broadcast_players()
                        self._maybe_start()
            if peer.error and not peer.seats():
                # The listener itself failed: nothing can be hosted any more.
                self.error = peer.error
                peer.close()
                self.peer = None
                self.mode = "choose"
            return
        for message in peer.poll():
            self._on_message(message, None)
            if self.peer is not peer:
                return
        if not self._join_sent and peer.connected:
            self._join_sent = True
            self.status = ""
            self._send({"type": "join", "protocol": PROTOCOL_VERSION,
                        "name": self._nickname()})
        if peer.connected or getattr(peer, "waiting", False):
            return                      # still connecting, or the host is silent
        if peer.error:
            self.error = peer.error
        elif self.mode == "join" and not self.error:
            # A reason the host sent first (room full, match started) wins.
            self.error = "The connection was closed"
        peer.close()
        self.peer = None
        self.status = ""
        self._join_sent = False
        if self.mode == "ready":
            self.error = self.error or "Opponent disconnected"
            self.mode = "choose"

    def _on_message(self, message, seat=None):
        kind = message.get("type")
        if kind == "join" and self.is_host and seat is not None:
            transport = seat
            if message.get("protocol") != PROTOCOL_VERSION:
                self._send({"type": "error", "error": "protocol"}, transport)
                self._forget_transport(transport)
                return
            identity = self.seat_map.get(transport)
            if identity is None:
                identity = self._free_identity()
                if identity is None:
                    self._send({"type": "error", "error": "full"}, transport)
                    self._forget_transport(transport)
                    return
                self.seat_map[transport] = identity
                self._identity_map[identity] = transport
            self._pending.pop(transport, None)
            name = str(message.get("name") or "Player")[:24]
            self.players[identity] = {"name": name, "ready": False}
            self._send({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": identity,
                        "name": self.players.get(HOST_SEAT, {}).get("name", ""),
                        "map": self.map_choice.to_dict(),
                        "duration": float(self.duration),
                        "preview": self.preview_enabled,
                        "players": players_to_message(self.players)}, transport)
            self._broadcast_players()
            self._begin_ready()
        elif kind == "welcome" and not self.is_host:
            if message.get("protocol") != PROTOCOL_VERSION:
                self.error = "The other player runs a different game version"
                if self.peer is not None:
                    self.peer.close()
                return
            seat = message.get("seat")
            if isinstance(seat, bool) or not isinstance(seat, int) or not 0 < seat < MAX_PLAYERS:
                self.error = "The host sent an invalid seat"
                if self.peer is not None:
                    self.peer.close()
                return
            self.seat = seat
            self.players = players_from_message(message.get("players"))
            self.players.setdefault(seat, {"name": self._nickname(), "ready": False})
            choice = self._accept_map(message.get("map"))
            if choice is None:
                self._refuse_map()
                return
            self._adopt_map_choice(choice)
            duration = wire_duration(message.get("duration"))
            if duration is not None:
                self.duration = duration
            self.preview_enabled = wire_preview(message.get("preview"))
            self._begin_ready()
        elif kind == "players" and not self.is_host:
            # The host owns the roster: a guest never rewrites the host's list.
            self.players = players_from_message(message.get("players"))
            if self.seat is not None:
                self.players.setdefault(self.seat, {"name": self._nickname(), "ready": False})
            if self.mode == "ready":
                self._maybe_start()
        elif kind == "duration" and not self.is_host:
            duration = wire_duration(message.get("duration"))
            if duration is not None:
                self.duration = duration
        elif kind == "preview" and not self.is_host:
            self.preview_enabled = wire_preview(message.get("enabled"))
        elif kind == "map" and not self.is_host:
            choice = self._accept_map(message.get("map"))
            if choice is not None:
                self._adopt_map_choice(choice)
        elif kind == "ready" and self.is_host and seat is not None:
            identity = self._identity_of(seat)
            if identity is not None and identity in self.players:
                self.players[identity]["ready"] = bool(message.get("ready"))
                self._broadcast_players()
                self._maybe_start()
        elif kind == "start" and not self.is_host:
            if self.seat is None:
                return                  # not welcomed yet: never guess a seat
            choice = self._accept_map(message.get("map"))
            if choice is None:
                self._refuse_map()
                return
            self._adopt_map_choice(choice)
            duration = wire_duration(message.get("duration"))
            if duration is not None:
                self.duration = duration
            self.preview_enabled = wire_preview(message.get("preview"))
            players = players_from_message(message.get("players"))
            if players:
                self.players = players
                self.players.setdefault(self.seat, {"name": self._nickname(), "ready": False})
            # Open at the end of this poll batch: a "lobby" message that
            # follows a rolled-back start must be able to cancel it.
            self._start_pending = True
        elif kind == "lobby" and not self.is_host:
            if self.seat is None:
                return                  # not welcomed yet: there is no roster row for me
            self._start_pending = False
            players = players_from_message(message.get("players"))
            if players:
                self.players = players
                self.players.setdefault(self.seat, {"name": self._nickname(), "ready": False})
            self._begin_ready()
        elif kind == "error" and not self.is_host:
            # Only the host hands out errors (full, protocol, started); a
            # guest's text is not the host's word, and it is kept short so a
            # peer cannot make the lobby draw a huge string every frame.
            self.error = ("The other player runs a different game version"
                          if message.get("error") == "protocol"
                          else "The match is full" if message.get("error") == "full"
                          else "The match has already started"
                          if message.get("error") == "started"
                          else str(message.get("error"))[:200])
