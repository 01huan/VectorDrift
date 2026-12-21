"""LAN Match lobby: host or join a match, with a nickname and up to 4 players.

Flow
----
* Every player types a **nickname** first - it is the identity shown in the
  lobby, in the match roster and in the final ranking, so it is required
  before Host Match / Join Match can be used.
* The host picks a map and starts listening on ``config.VERSUS_PORT``; the
  address to type on the other machines is shown (LAN IPv4 + port).  Up to
  ``config.VERSUS_MAX_PLAYERS - 1`` guests can join.
* Guests connect to that address and introduce themselves with ``join``.
* Everyone sees the same map and the same player list and presses Ready.
  When every connected player is ready (at least two), the host sends
  ``start`` and all open the match.

The map picker groups the maps into categories - fixed campaign levels,
generated (Random Drift) levels, the player's own levels and the community
levels downloaded this session - and the generated ones can be tuned
(templates on/off, screens, time limit, lives, target size).  The tuning
travels with the map choice, so every machine builds the same layout.
The Community category opens the Community page itself (hosted over the
lobby, see ``versus_community_picker``), so community maps are browsed with
the same search, sort, filters and paging as anywhere else.  Opening the
picker refreshes the community category from the public table
(the LAN Match itself still needs no account, internet or Supabase: when
the refresh fails, the levels already downloaded stay selectable).

Messages in the lobby (see versus_match for the shared wire helpers)::

    guest -> host  {"type": "join", "protocol": 5, "name": "..."}
    host  -> guest {"type": "welcome", "protocol": 5, "seat": 1, "name": "...",
                    "map": {...}, "duration": 300.0, "preview": false,
                    "players": [...]}
    host  -> all   {"type": "players", "players": [...]}
    host  -> all   {"type": "map", "map": {...}}
    host  -> all   {"type": "duration", "duration": 300.0}
    host  -> all   {"type": "preview", "enabled": false}
    either -> host {"type": "ready", "ready": true}
    host  -> all   {"type": "start", "map": {...}, "duration": 300.0,
                    "preview": false, "players": [...]}
    host  -> guest {"type": "error", "error": "protocol" | "full" | "started"}

The roster is keyed by *identity* seat (what the player is called on every
screen); the TCP connection is a *transport* seat that may differ after a host
migration.  ``seat_map`` (transport -> identity) is the only bridge between
them: a connection that never introduced itself is never renamed into a
player.
"""

from __future__ import annotations

import logging

import pygame

from .. import config, render
from ..config import px
from ..i18n import t, verbatim
from ..level_presets import RANDOM_LEVEL_ID
from ..ui import Button, TextInput, draw_text, fit_text
from ..versus_match import (HOST_SEAT, MAP_CATEGORIES, MAX_PLAYERS, fmt_match_clock, map_label,
                            map_with_level, selectable_maps)
from ..versus_net import local_ip
from .base import Scene
from .versus_lobby_shared import (CARD_H, CARD_W, CATEGORY_TITLES, DURATION_MAX, DURATION_MIN,
                                  DURATION_STEP, JOIN_TIMEOUT_S, LIST_ROW_H, PICKER_CARD_H,
                                  PICKER_CARD_W, PICKER_COLS, PICKER_GAP_X, PICKER_GAP_Y,
                                  PICKER_H, PICKER_ROWS, PICKER_W, RANDOM_PARAMS,
                                  WIRE_DURATION_MAX, WIRE_DURATION_MIN, player_name,
                                  players_from_message, players_to_message, wire_duration)
from .versus_lobby_picker import LobbyPickerMixin
from .versus_lobby_net import LobbyNetMixin

log = logging.getLogger(__name__)


class VersusLobbyScene(LobbyNetMixin, LobbyPickerMixin, Scene):
    music = "menu"

    def __init__(self, manager, peer=None, seat=None, names=None, map_choice=None,
                 duration=None, seat_map=None, renumbered=None, preview=None):
        super().__init__(manager)
        from .. import tips
        tips.show(manager, tips.VERSUS)
        self.background = render.make_space_background(
            (config.WINDOW_W, config.WINDOW_H), seed=9, star_count=240)
        self.mode = "choose"          # choose | host | join | ready
        self.peer = None              # VersusServer (host) or VersusGuest (guest)
        self.seat = seat              # None until a guest is welcomed (0 = host)
        self.error = ""
        self.status = ""
        self.map_choice = map_with_level(selectable_maps()[0])
        self.map_choices = []
        self.map_index = 0
        self.map_categories = {}
        self.map_category = "fixed"
        self.category_index = {}
        self.random_settings = None   # tuned generated-map settings
        self.random_level_id = RANDOM_LEVEL_ID   # the generated map they belong to
        self._random_settings_by_level = {}       # each card's tuning, kept in the lobby
        self._random_seed = None
        self.picker_open = False
        self._picker_page = 0
        self._picker_hits = []
        self.community_picker = None  # the Community page hosted while picking
        self._community_picker_state = {}   # its search / sort, kept per lobby
        self._community_fetch = None  # None | loading | loaded | done | failed
        self._community_rows = None   # fetched rows waiting for the main thread
        self._map_card_cache = {}     # (level id, seed, day) -> (spec, card info)
        self._rebuild_maps()
        self.players = {}             # identity seat -> {"name": str, "ready": bool}
        initial = wire_duration(duration) if duration is not None else None
        self.duration = (initial if initial is not None
                         else float(config.VERSUS_MATCH_SECONDS))
        # The host's choice for the match: trajectory preview, off by default.
        self.preview_enabled = bool(preview)
        self._join_sent = False
        self._started = False
        self._start_pending = False   # guest: a start waiting for the end of the poll batch
        self._pending = {}            # transport seat -> when it connected (before its join)
        self._ip = None               # cached LAN address for the room display
        self.seat_map = dict(seat_map or {})   # transport -> identity
        self._identity_map = {identity: transport
                              for transport, identity in self.seat_map.items()}
        # A room that came back from a migrated match has two numbering
        # schemes: from then on only an introduced connection owns a player.
        # The caller knows the handover happened even when no resume arrived
        # yet (an empty seat map), so it can say so explicitly.
        self._renumbered = (bool(self.seat_map) if renumbered is None
                            else bool(renumbered))

        card = pygame.Rect(0, 0, px(CARD_W), px(CARD_H))
        # Slightly below centre: the header (title + subtitle) above it must
        # not run into the in-card titles of the ready / picker screens.
        card.center = (config.WINDOW_W // 2, config.WINDOW_H // 2 + px(30))
        self.card = card
        # The map picker is its own, bigger panel: a grid of level cards like
        # the Community page needs more room than the lobby card.
        picker = pygame.Rect(0, 0, px(PICKER_W), px(PICKER_H))
        picker.center = (config.WINDOW_W // 2, config.WINDOW_H // 2)
        self.picker_card = picker
        cx = card.centerx
        self.nick_input = TextInput((cx - px(200), card.y + px(92), px(400), px(40)),
                                    "Your nickname", font_size=16, max_length=24)
        self.nick_input.set_text(player_name(self.session))
        self.host_button = Button((cx - px(260), card.y + px(190), px(240), px(50)), "Host Match")
        self.join_button = Button((cx + px(20), card.y + px(190), px(240), px(50)),
                                  "Join Match", style="plain")
        self.back_button = Button((cx - px(120), card.bottom - px(66), px(240), px(44)),
                                  "Main Menu", style="plain", font_size=16)
        self.cancel_button = Button((cx - px(120), card.bottom - px(66), px(240), px(44)),
                                    "Cancel", style="plain", font_size=16)
        self.ip_input = TextInput((cx - px(200), card.y + px(150), px(400), px(40)),
                                  "192.168.1.10", font_size=16, max_length=40)
        self.ip_input.set_text(str(getattr(self.session, "versus_address", "") or ""))
        self.connect_button = Button((cx - px(100), card.y + px(206), px(200), px(44)),
                                     "Connect", font_size=16)
        self.ready_button = Button((cx - px(160), card.bottom - px(118), px(320), px(54)),
                                   "Ready", font_size=20)
        self.leave_button = Button((cx - px(120), card.bottom - px(52), px(240), px(36)),
                                   "Leave Room", style="plain", font_size=15)
        self.prev_map_button = Button((0, 0, px(44), px(40)), "‹", style="plain", font_size=18)
        self.next_map_button = Button((0, 0, px(44), px(40)), "›", style="plain", font_size=18)
        self.time_prev_button = Button((0, 0, px(44), px(40)), "‹", style="plain", font_size=18)
        self.time_next_button = Button((0, 0, px(44), px(40)), "›", style="plain", font_size=18)
        self.preview_button = Button((0, 0, px(190), px(30)), "Preview: Off",
                                     style="plain", font_size=14)
        self.preview_button.rect.topright = (card.right - px(16), card.y + px(44))
        self.choose_map_button = Button((0, 0, px(220), px(32)), "Choose map",
                                        style="plain", font_size=14)
        self.picker_done = Button((cx - px(100), picker.bottom - px(52), px(200), px(40)),
                                  "Done", font_size=16)
        self.category_buttons = {
            category: Button((0, 0, px(160), px(30)), t(CATEGORY_TITLES[category]),
                             style="plain", font_size=14)
            for category in MAP_CATEGORIES
        }
        self._place_map_buttons(self.card.y + px(250))
        self._place_picker_widgets()
        if peer is not None:
            # Back from a finished match: same link, same players, straight
            # to the ready screen so a new map can be picked and readied.
            self.peer = peer
            self.players = {s: {"name": str(n)[:24], "ready": False}
                            for s, n in (names or {}).items()}
            self.players.setdefault(self.seat, {"name": player_name(self.session), "ready": False})
            self.nick_input.set_text(self.players[self.seat]["name"])
            if map_choice is not None:
                self._adopt_map_choice(map_choice)
            self.mode = "ready"
            self._join_sent = True
            self._rebuild_maps()

    # ------------------------------------------------------------------ helpers
    @property
    def is_host(self):
        return self.seat == HOST_SEAT

    @property
    def _room_locked(self):
        """A ready player locks the map, match time and preview choices."""
        return any(info["ready"] for info in self.players.values())

    @property
    def port(self):
        return getattr(self.peer, "port", config.VERSUS_PORT)

    def _address(self):
        if self._ip is None:
            self._ip = local_ip()        # cached: it cannot change mid-scene
        return f"{self._ip}:{self.port}"

    def _nickname(self):
        return self.nick_input.text.strip()[:24]

    def _can_enter(self):
        return bool(self._nickname())

    def _place_side_buttons(self, prev, nxt, y):
        prev.rect = pygame.Rect(self.card.x + px(150), y, px(44), px(40))
        nxt.rect = pygame.Rect(self.card.right - px(194), y, px(44), px(40))

    def _place_map_buttons(self, y):
        self._place_side_buttons(self.prev_map_button, self.next_map_button, y)

    def _place_time_buttons(self, y):
        self._place_side_buttons(self.time_prev_button, self.time_next_button, y)

    def _place_picker_widgets(self):
        card = self.picker_card
        gap = px(8)
        width = (card.w - px(64) - 3 * gap) // 4
        x = card.x + px(32)
        for category in MAP_CATEGORIES:
            self.category_buttons[category].rect = pygame.Rect(
                x, card.y + px(54), width, px(30))
            x += width + gap

    # ------------------------------------------------------------------ flow
    def _to_menu(self):
        self.audio.play("click")
        if self.peer is not None:
            self.peer.close()
            self.peer = None
        from .menu import MenuScene
        self.manager.switch(MenuScene(self.manager))

    # ------------------------------------------------------------------ events
    def handle_event(self, event):
        if self.community_picker is not None:
            self.community_picker.handle_event(event)
            return
        if self.picker_open:
            self._picker_event(event)
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self._to_menu()
            return
        if self.mode == "choose":
            self._choose_event(event)
        elif self.mode == "host":
            self._host_event(event)
        elif self.mode == "join":
            self._join_event(event)
        elif self.mode == "ready":
            self._ready_event(event)

    def _choose_event(self, event):
        self.nick_input.handle_event(event)
        if self.host_button.handle_event(event) == "click":
            self._start_hosting()
        elif self.join_button.handle_event(event) == "click":
            self._start_joining()
        elif self.back_button.handle_event(event) == "click":
            self._to_menu()

    def _host_event(self, event):
        if (self.peer is not None and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1):
            if self.prev_map_button.rect.collidepoint(event.pos):
                self._cycle_map(-1)
                return
            if self.next_map_button.rect.collidepoint(event.pos):
                self._cycle_map(1)
                return
        if self.choose_map_button.handle_event(event) == "click":
            self._open_picker()
            return
        if self.cancel_button.handle_event(event) == "click":
            self._to_menu()

    def _join_event(self, event):
        if self.ip_input.handle_event(event):
            self.error = ""
        if (self.connect_button.handle_event(event) == "click"
                or (event.type == pygame.KEYDOWN and event.key == pygame.K_RETURN)):
            if self.peer is None:
                self._connect()
        if self.cancel_button.handle_event(event) == "click":
            self._to_menu()

    def _ready_event(self, event):
        if (self.is_host and not self._room_locked
                and event.type == pygame.MOUSEBUTTONDOWN and event.button == 1):
            if self.prev_map_button.rect.collidepoint(event.pos):
                self._cycle_map(-1)
                return
            if self.next_map_button.rect.collidepoint(event.pos):
                self._cycle_map(1)
                return
            if self.time_prev_button.rect.collidepoint(event.pos):
                self._cycle_duration(-1)
                return
            if self.time_next_button.rect.collidepoint(event.pos):
                self._cycle_duration(1)
                return
        if self.choose_map_button.handle_event(event) == "click":
            self._open_picker()
            return
        if self.preview_button.handle_event(event) == "click":
            self._toggle_preview()
            return
        if self.leave_button.handle_event(event) == "click":
            self._leave_room()
            return
        if self.ready_button.handle_event(event) == "click":
            self._toggle_ready()

    def update(self, dt):
        self._poll_network()
        self._apply_community_rows()
        if self.community_picker is not None:
            self.community_picker.update(dt)
        if self._start_pending and self.peer is not None:
            self._start_pending = False
            self._open_match()
        else:
            self._start_pending = False

    # ------------------------------------------------------------------ draw
    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        if self.community_picker is not None:
            # The Community page itself, hosted over the lobby: same screen.
            self.community_picker.draw(surface)
            return
        if self.picker_open:
            self._draw_picker(surface)
            return
        draw_text(surface, "LAN Match", (config.WINDOW_W // 2, px(70)), 46, config.TEXT,
                  kind="bold", anchor="center")
        draw_text(surface, "Two to four players · one map · one clock: 5 minutes to solve it",
                  (config.WINDOW_W // 2, px(118)), 17, config.ACCENT, anchor="center")
        pygame.draw.rect(surface, config.PANEL_BG, self.card, border_radius=px(8))
        pygame.draw.rect(surface, config.PANEL_EDGE, self.card, max(1, px(1)), border_radius=px(8))
        if self.mode == "choose":
            self._draw_choose(surface)
        elif self.mode == "host":
            self._draw_host(surface)
        elif self.mode == "join":
            self._draw_join(surface)
        else:
            self._draw_ready(surface)

    def _draw_nickname(self, surface, y):
        draw_text(surface, "Nickname", (self.nick_input.rect.x, y), 15, config.TEXT_DIM)
        self.nick_input.draw(surface)
        if not self._can_enter():
            draw_text(surface, "Type a nickname first", (self.nick_input.rect.right, y), 13,
                      config.WARNING, anchor="midright")

    def _draw_choose(self, surface):
        draw_text(surface, "Host a match on this computer, or join one",
                  (self.card.centerx, self.card.y + px(46)), 17, config.TEXT_DIM, anchor="center")
        self._draw_nickname(surface, self.nick_input.rect.y - px(24))
        can = self._can_enter()
        self.host_button.enabled = can
        self.join_button.enabled = can
        self.host_button.draw(surface)
        self.join_button.draw(surface)
        self.back_button.draw(surface)
        if self.error:
            # Above the buttons, never over them.
            draw_text(surface, self.error, (self.card.centerx, self.card.y + px(300)), 14,
                      config.DANGER, anchor="center")

    def _draw_host(self, surface):
        draw_text(surface, "HOSTING", (self.card.centerx, self.card.y + px(34)), 24,
                  config.SUCCESS, kind="bold", anchor="center")
        draw_text(surface, "The other players type this address:",
                  (self.card.centerx, self.card.y + px(66)), 16, config.TEXT_DIM, anchor="center")
        draw_text(surface, verbatim(self._address()), (self.card.centerx, self.card.y + px(96)),
                  28, config.TEXT, kind="mono", anchor="center")
        self._place_map_buttons(self.card.y + px(136))
        self._draw_map_row(surface, self.card.y + px(122))
        self.prev_map_button.draw(surface)
        self.next_map_button.draw(surface)
        self._place_choose_button(self.card.y + px(186))
        self.choose_map_button.draw(surface)
        self._draw_players(surface, self.card.y + px(240))
        if len(self.players) < 2:
            status = "Waiting for players…"
        elif self.peer is not None:
            status = "Players connected"
        else:
            status = ""
        draw_text(surface, status, (self.card.centerx, self.card.y + px(404)), 17,
                  config.ACCENT, anchor="center")
        if self.error:
            draw_text(surface, self.error, (self.card.centerx, self.card.y + px(426)), 15,
                      config.DANGER, anchor="center")
        self.cancel_button.draw(surface)

    def _place_choose_button(self, y):
        self.choose_map_button.rect = pygame.Rect(0, 0, px(220), px(32))
        self.choose_map_button.rect.center = (self.card.centerx, y)

    def _draw_map_row(self, surface, y):
        draw_text(surface, "Map", (self.card.centerx, y), 14, config.TEXT_FAINT, anchor="center")
        draw_text(surface, fit_text(map_label(self.map_choice), self.card.w - px(520), 18),
                  (self.card.centerx, y + px(26)), 18, config.TEXT, kind="bold", anchor="center")

    def _draw_players(self, surface, top, marks=True, row_h=LIST_ROW_H):
        left = self.card.x + px(120)
        right = self.card.right - px(120)
        draw_text(surface, "PLAYERS", (left, top), 13, config.TEXT_FAINT, kind="bold")
        y = top + px(22)
        for seat in sorted(self.players):
            info = self.players[seat]
            you = seat == self.seat
            color = config.ACCENT if you and row_h < LIST_ROW_H else (
                config.TEXT if you else config.TEXT_DIM)
            name = fit_text(verbatim(info["name"] or "…"), right - left - px(200), 16)
            draw_text(surface, f"{seat + 1}", (left, y), 14, config.TEXT_FAINT, kind="mono")
            name_rect = draw_text(surface, name, (left + px(28), y), 16, color)
            if you and row_h >= LIST_ROW_H:
                # Beside the name, never on a second line: the row is only
                # one text line taller than the name itself.
                draw_text(surface, t("(you)"), (name_rect.right + px(6), name_rect.centery),
                          11, config.ACCENT, anchor="midleft")
            if marks:
                mark = "Ready" if info["ready"] else "Not ready"
                draw_text(surface, mark, (right, y), 14,
                          config.SUCCESS if info["ready"] else config.TEXT_DIM, anchor="topright")
            y += row_h
        for seat in range(MAX_PLAYERS):
            if seat in self.players:
                continue
            draw_text(surface, f"{seat + 1}", (left, y), 14, config.TEXT_FAINT, kind="mono")
            draw_text(surface, "Free seat", (left + px(28), y), 14, config.TEXT_FAINT)
            y += row_h

    def _draw_join(self, surface):
        draw_text(surface, "JOIN A MATCH", (self.card.centerx, self.card.y + px(34)), 24,
                  config.ACCENT, kind="bold", anchor="center")
        draw_text(surface, "Host address", (self.ip_input.rect.x, self.ip_input.rect.y - px(24)),
                  15, config.TEXT_DIM)
        self.ip_input.draw(surface)
        self.connect_button.draw(surface)
        if self.error:
            draw_text(surface, self.error, (self.card.centerx, self.card.y + px(268)), 15,
                      config.DANGER, anchor="center")
        elif self.status:
            draw_text(surface, self.status, (self.card.centerx, self.card.y + px(268)), 16,
                      config.ACCENT, anchor="center")
        self.cancel_button.draw(surface)

    def _draw_ready(self, surface):
        draw_text(surface, "MATCH LOBBY", (self.card.centerx, self.card.y + px(26)), 24,
                  config.ACCENT, kind="bold", anchor="center")
        self._draw_preview_choice(surface)
        if self.is_host:
            # The address stays visible once players join: latecomers can still join.
            draw_text(surface, t("Room"), (self.card.centerx - px(100), self.card.y + px(58)),
                      15, config.TEXT_DIM, anchor="midright")
            draw_text(surface, verbatim(self._address()),
                      (self.card.centerx - px(86), self.card.y + px(58)), 18, config.TEXT,
                      kind="mono", anchor="midleft")
        self._draw_map_row(surface, self.card.y + px(82))
        if self.is_host and not self._room_locked:
            self._place_map_buttons(self.card.y + px(98))
            self.prev_map_button.draw(surface)
            self.next_map_button.draw(surface)
            self._place_choose_button(self.card.y + px(150))
            self.choose_map_button.draw(surface)
        self._draw_time_row(surface, self.card.y + px(196))
        if self.is_host and not self._room_locked:
            self._place_time_buttons(self.card.y + px(204))
            self.time_prev_button.draw(surface)
            self.time_next_button.draw(surface)
        self._draw_players(surface, self.card.y + px(250), row_h=24)
        if len(self.players) < 2:
            hint = "Waiting for another player…"
        elif self.is_host and not all(info["ready"] for info in self.players.values()):
            hint = "Waiting for everyone to be ready…"
        else:
            hint = ""
        if hint and not self.error:
            draw_text(surface, hint, (self.card.centerx, self.card.y + px(370)), 15,
                      config.TEXT_DIM, anchor="center")
        if self.error:
            # One line (about 21 px at this size), fully above the Ready
            # button whose top is bottom - 118.
            draw_text(surface, self.error, (self.card.centerx, self.card.y + px(374)), 15,
                      config.DANGER, anchor="center")
        mine = self.players.get(self.seat, {})
        self.ready_button.label = "Cancel Ready" if mine.get("ready") else "Ready"
        self.ready_button.style = "plain" if mine.get("ready") else "primary"
        self.ready_button.draw(surface)
        self.leave_button.draw(surface)

    def _draw_time_row(self, surface, y):
        draw_text(surface, "Match time", (self.card.centerx, y), 14, config.TEXT_FAINT,
                  anchor="center")
        draw_text(surface, fmt_match_clock(self.duration),
                  (self.card.centerx, y + px(26)), 20, config.TEXT, kind="bold",
                  anchor="center")

    def _draw_preview_choice(self, surface):
        """The trajectory preview switch: the host toggles it, guests see it."""
        locked = self._room_locked
        self.preview_button.enabled = self.is_host and not locked
        self.preview_button.label = ("Preview: On" if self.preview_enabled
                                     else "Preview: Off")
        self.preview_button.style = "primary" if self.preview_enabled else "plain"
        self.preview_button.draw(surface)

    def on_exit(self):
        if self.peer is not None:
            self.peer.close()
            self.peer = None


__all__ = ["VersusLobbyScene", "player_name", "players_from_message", "players_to_message",
           "wire_duration",
           # The lobby's constants live in versus_lobby_shared with the mixins
           # that use them; they stay readable here, as they always were.
           "CARD_H", "CARD_W", "CATEGORY_TITLES", "DURATION_MAX", "DURATION_MIN",
           "DURATION_STEP", "JOIN_TIMEOUT_S", "LIST_ROW_H", "PICKER_CARD_H", "PICKER_CARD_W",
           "PICKER_COLS", "PICKER_GAP_X", "PICKER_GAP_Y", "PICKER_H", "PICKER_ROWS", "PICKER_W",
           "RANDOM_PARAMS", "WIRE_DURATION_MAX", "WIRE_DURATION_MIN"]
