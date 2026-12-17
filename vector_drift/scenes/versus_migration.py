"""LAN Match host handover: when the host leaves, a remaining player becomes
host and the others reconnect to it.
"""

from __future__ import annotations

import logging

from ..versus_match import MAX_PLAYERS, MatchClock, MatchState, wire_preview
from ..versus_net import local_ip
from ..versus_player import OpponentView
from .versus_shared import RESUME_TIMEOUT_S, _is_server, _number

log = logging.getLogger(__name__)


class VersusMigrationMixin:
    """VersusScene methods: see the module docstring."""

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
                "preview": self.preview_enabled, "players": players}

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
        if not isinstance(state, dict) or not isinstance(state.get("players"), list):
            return                      # a malformed handover changes nothing
        players = [p for p in state["players"] if isinstance(p, dict)
                   and isinstance(p.get("seat"), int) and not isinstance(p.get("seat"), bool)]
        old_link, relay = self.link, self._migration_server
        if relay is None:
            return
        self.link = relay
        self._migration_server = None
        self.is_host = True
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
        self.preview_enabled = wire_preview(state.get("preview"))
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
                    "preview": self.preview_enabled,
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
        self.preview_enabled = wire_preview(message.get("preview"))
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
