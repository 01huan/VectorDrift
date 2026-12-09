"""Cloud Match lobby: host or join a match, with a nickname and up to 4 players.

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
  ``start`` and all open the split-screen match.

The map picker groups the maps into categories - fixed campaign levels,
generated (Random Drift) levels, the player's own levels and the community
levels downloaded this session - and the generated ones can be tuned
(templates on/off, screens, time limit, lives, target size).  The tuning
travels with the map choice, so every machine builds the same layout.
Opening the picker refreshes the community category from the public table
(the Cloud Match itself still needs no account, internet or Supabase: when
the refresh fails, the levels already downloaded stay selectable).

Messages in the lobby (see versus_match for the shared wire helpers)::

    guest -> host  {"type": "join", "protocol": 3, "name": "..."}
    host  -> guest {"type": "welcome", "protocol": 3, "seat": 1, "name": "...",
                    "map": {...}, "duration": 300.0, "players": [...]}
    host  -> all   {"type": "players", "players": [...]}
    host  -> all   {"type": "map", "map": {...}}
    host  -> all   {"type": "duration", "duration": 300.0}
    either -> host {"type": "ready", "ready": true}
    host  -> all   {"type": "start", "map": {...}, "duration": 300.0,
                    "players": [...]}
    host  -> guest {"type": "error", "error": "protocol" | "full" | "started"}

The roster is keyed by *identity* seat (what the player is called on every
screen); the TCP connection is a *transport* seat that may differ after a host
migration.  ``seat_map`` (transport -> identity) is the only bridge between
them: a connection that never introduced itself is never renamed into a
player.
"""

from __future__ import annotations

import logging
import math
import time

import pygame

from .. import config, render
from ..config import px
from ..i18n import t, translate, verbatim
from ..level_presets import (RANDOM_LEVEL_ID, RANDOM_SETTING_BOUNDS, get_preset,
                             random_settings_defaults, sanitize_random_settings)
from ..ui import Button, TextInput, draw_text, fit_text
from ..versus_match import (HOST_SEAT, MAP_CATEGORIES, MAX_PLAYERS, PROTOCOL_VERSION,
                            MapChoice, fmt_match_clock, load_level, map_label,
                            map_with_level, selectable_map_categories,
                            selectable_maps)
from ..versus_net import VersusGuest, VersusServer, local_ip, parse_address
from .base import Scene

log = logging.getLogger(__name__)

CARD_W, CARD_H = 760, 520
LIST_ROW_H = 30
JOIN_TIMEOUT_S = 20.0        # a connection that never introduces itself is dropped
DURATION_MIN, DURATION_MAX, DURATION_STEP = 60, 900, 30   # match clock, seconds
WIRE_DURATION_MIN, WIRE_DURATION_MAX = 1.0, 3600.0        # what a peer may send

PICKER_W, PICKER_H = 1120, 620      # the map picker panel (bigger than the lobby card)
PICKER_COLS, PICKER_ROWS = 4, 2     # level cards per page in the picker
PICKER_CARD_W, PICKER_CARD_H = 240, 184   # same card as the Community page
PICKER_GAP_X, PICKER_GAP_Y = 32, 14
CATEGORY_TITLES = {
    "fixed": "Fixed levels",
    "random": "Random levels",
    "custom": "Custom levels",
    "community": "Community levels",
}
# (settings key, label, low, high, step) of the tunable generated-map values.
RANDOM_PARAMS = (
    ("sections", "Screens", 1, 3, 1),
    ("time_limit", "Time limit", 5, 30, 1),
    ("lives", "Lives", 1, 9, 1),
    ("target_radius", "Target size", 0.5, 2.0, 0.1),
)


def player_name(session):
    """A starting nickname: the last one used, the profile's, or empty."""
    name = (getattr(session, "versus_nickname", None)
            or getattr(session, "display_name", None) or "")
    return str(name).strip()[:24]


def players_from_message(data):
    """Validate a players list from the wire: {seat: {"name", "ready"}}."""
    players = {}
    if not isinstance(data, (list, tuple)):
        return players
    for item in data[:MAX_PLAYERS]:
        if not isinstance(item, dict):
            continue
        seat = item.get("seat")
        if isinstance(seat, bool) or not isinstance(seat, int) or not 0 <= seat < MAX_PLAYERS:
            continue
        if seat in players:
            continue                # the first entry for a seat wins
        players[seat] = {"name": str(item.get("name") or "Player")[:24],
                         "ready": bool(item.get("ready"))}
    return players


def players_to_message(players):
    return [{"seat": seat, "name": info["name"], "ready": bool(info.get("ready"))}
            for seat, info in sorted(players.items())]


def wire_duration(value):
    """A finite match duration from the wire, or None (Infinity is not one)."""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    return max(WIRE_DURATION_MIN, min(WIRE_DURATION_MAX, value))


class VersusLobbyScene(Scene):
    music = "menu"

    def __init__(self, manager, peer=None, seat=None, names=None, map_choice=None,
                 duration=None, seat_map=None, renumbered=None):
        super().__init__(manager)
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
        self._random_seed = None
        self.picker_open = False
        self._picker_page = 0
        self._picker_hits = []
        self._community_fetch = None  # None | loading | loaded | done | failed
        self._community_rows = None   # fetched rows waiting for the main thread
        self._map_card_cache = {}     # (level id, seed, day) -> (spec, card info)
        self._rebuild_maps()
        self.players = {}             # identity seat -> {"name": str, "ready": bool}
        initial = wire_duration(duration) if duration is not None else None
        self.duration = (initial if initial is not None
                         else float(config.VERSUS_MATCH_SECONDS))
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
                self.map_choice = map_choice
                if map_choice.random_settings is not None:
                    self.random_settings = dict(map_choice.random_settings)
                    self._random_seed = map_choice.seed
            self.mode = "ready"
            self._join_sent = True
            self._rebuild_maps()

    # ------------------------------------------------------------------ helpers
    @property
    def is_host(self):
        return self.seat == HOST_SEAT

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

    def _place_map_buttons(self, y):
        self.prev_map_button.rect = pygame.Rect(self.card.x + px(150), y, px(44), px(40))
        self.next_map_button.rect = pygame.Rect(self.card.right - px(194), y, px(44), px(40))

    def _place_time_buttons(self, y):
        self.time_prev_button.rect = pygame.Rect(self.card.x + px(150), y, px(44), px(40))
        self.time_next_button.rect = pygame.Rect(self.card.right - px(194), y, px(44), px(40))

    def _place_picker_widgets(self):
        card = self.picker_card
        gap = px(8)
        width = (card.w - px(64) - 3 * gap) // 4
        x = card.x + px(32)
        for category in MAP_CATEGORIES:
            self.category_buttons[category].rect = pygame.Rect(
                x, card.y + px(54), width, px(30))
            x += width + gap

    # ------------------------------------------------------------------ map selection
    def _tuned_random_choice(self, seed=None):
        """The generated-map choice carrying the host's tuning."""
        import random as _random

        if seed is not None:
            self._random_seed = seed
        if self._random_seed is None:
            self._random_seed = _random.SystemRandom().randint(0, 2 ** 31 - 1)
        settings = (sanitize_random_settings(self.random_settings)
                    if self.random_settings is not None else None)
        return MapChoice(RANDOM_LEVEL_ID, seed=self._random_seed, random_settings=settings)

    def _rebuild_maps(self):
        """Group the selectable maps by category (keeping the current tuning)."""
        self._map_card_cache.clear()   # the choices (and their data) may have changed
        self.map_categories = selectable_map_categories(self.session,
                                                        previous=self.map_choice)
        if self.random_settings is not None:
            choices = self.map_categories.setdefault("random", [])
            fresh = self._tuned_random_choice(
                seed=choices[0].seed
                if choices and choices[0].level_id == RANDOM_LEVEL_ID else None)
            if choices:
                choices[0] = fresh
            else:
                choices.append(fresh)
        self.map_choices = list(self.map_categories.get(self.map_category, ()))
        self.map_index = (self.map_choices.index(self.map_choice)
                          if self.map_choice in self.map_choices else -1)

    def _select_map_choice(self, choice):
        if not self._map_fits(choice):
            self.error = "This map is too big to send"
            self.audio.play("error")
            return False
        self.map_choice = choice
        choices = self.map_categories.setdefault(self.map_category, [])
        if choice not in choices:
            choices.insert(0, choice)
        self.map_index = choices.index(choice)
        self.category_index[self.map_category] = self.map_index
        self._send({"type": "map", "map": choice.to_dict()})
        self.audio.play("click")
        return True

    def _select_category(self, category):
        if category not in MAP_CATEGORIES:
            return
        self.map_category = category
        if category == "random" and self.random_settings is None:
            self.random_settings = random_settings_defaults(get_preset(RANDOM_LEVEL_ID))
        self._rebuild_maps()
        choices = self.map_categories.get(category) or []
        if not choices:
            self._picker_page = 0
            return
        index = self.category_index.get(category, 0)
        if self.map_choice in choices:
            index = choices.index(self.map_choice)
        index = max(0, min(index, len(choices) - 1))
        # Show the page that holds the map about to be selected.
        self._picker_page = index // self._picker_per_page
        self._select_map_choice(choices[index])

    def _cycle_map(self, step):
        if any(info["ready"] for info in self.players.values()):
            return                      # a chosen map is locked once someone is ready
        self._rebuild_maps()
        choices = self.map_choices
        if not choices:
            return
        index = self.map_index
        for _ in range(len(choices)):
            index = (index + step) % len(choices)
            choice = choices[index]
            if self._map_fits(choice):
                self._select_map_choice(choice)
                return
        self.error = "This map is too big to send"
        self.audio.play("error")

    def _cycle_duration(self, step):
        if not self.is_host or any(info["ready"] for info in self.players.values()):
            return                      # locked once someone is ready
        self.duration = max(DURATION_MIN, min(DURATION_MAX,
                                             self.duration + step * DURATION_STEP))
        self._send({"type": "duration", "duration": float(self.duration)})
        self.audio.play("click")

    def _map_fits(self, choice):
        """Whether a map's message fits the wire (a huge custom level may not)."""
        from ..versus_match import encode_message
        try:
            encode_message({"type": "map", "map": choice.to_dict()})
        except (TypeError, ValueError):
            return False
        return True

    # ------------------------------------------------------------------ picker
    def _refresh_community_maps(self):
        """Ask the cloud for the Community map list, in the background.

        The lobby must not trust the local cache alone: a player who opens
        the game and goes straight to Cloud Match has downloaded nothing yet,
        so every picker open asks the public table again.  The callback only
        stores the rows: they are registered and the categories rebuilt in
        :meth:`update` on the main thread, never on the fetch thread (the
        registries are read while drawing).  On failure the levels already
        known this session stay selectable.
        """
        if self._community_fetch == "loading":
            return
        self._community_fetch = "loading"

        def on_ok(rows):
            self._community_rows = rows
            self._community_fetch = "loaded"

        def on_err(_exc):
            self._community_fetch = "failed"

        try:
            from ..account import community as community_module
            community_module.fetch_community_levels(on_success=on_ok, on_error=on_err)
        except Exception:  # noqa: BLE001 - offline / unconfigured keeps the cache
            self._community_fetch = "failed"

    def _apply_community_rows(self):
        """Main thread: register the fetched rows and rebuild the map list."""
        if self._community_fetch != "loaded":
            return
        rows, self._community_rows = self._community_rows, None
        try:
            from .. import data
            data.register_downloaded_community_levels(rows)
        except Exception:  # noqa: BLE001 - a broken refresh never breaks the lobby
            self._community_fetch = "failed"
            return
        self._community_fetch = "done"
        self._map_card_cache.clear()     # new rows: rebuild the cards from them
        self._rebuild_maps()
        # The list may have grown: keep the page on the selected map and
        # forget the old hit rects so a click cannot resolve against the
        # list that is no longer shown.
        choices = self.map_categories.get(self.map_category) or []
        if self.map_choice in choices:
            self._picker_page = choices.index(self.map_choice) // self._picker_per_page
        self._picker_hits = []

    def _open_picker(self):
        if not self.is_host or any(info["ready"] for info in self.players.values()):
            return
        self.audio.play("click")
        self.picker_open = True
        self.error = ""
        self._picker_hits = []          # nothing from a previous page can be clicked
        # The community list is cloud data: refresh it instead of trusting
        # whatever the local cache happens to hold.
        self._refresh_community_maps()
        self._rebuild_maps()
        choices = self.map_categories.get(self.map_category) or []
        if self.map_choice in choices:
            self._picker_page = choices.index(self.map_choice) // self._picker_per_page

    @property
    def _picker_per_page(self):
        """Cards on one picker page: one row for random (the tuning needs room)."""
        return PICKER_COLS if self.map_category == "random" else PICKER_COLS * PICKER_ROWS

    def _picker_card_rect(self, slot: int) -> pygame.Rect:
        """The rect of card ``slot`` on the picker page."""
        row, col = divmod(slot, PICKER_COLS)
        total_w = PICKER_COLS * px(PICKER_CARD_W) + (PICKER_COLS - 1) * px(PICKER_GAP_X)
        x0 = self.picker_card.centerx - total_w // 2
        y0 = self.picker_card.y + px(96)
        return pygame.Rect(x0 + col * px(PICKER_CARD_W + PICKER_GAP_X),
                           y0 + row * px(PICKER_CARD_H + PICKER_GAP_Y),
                           px(PICKER_CARD_W), px(PICKER_CARD_H))

    def _picker_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.picker_open = False
            return
        if self.picker_done.handle_event(event) == "click":
            self.picker_open = False
            self.audio.play("click")
            return
        for category, button in self.category_buttons.items():
            if button.handle_event(event) == "click":
                self._select_category(category)
                return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for action, rect in self._picker_hits:
                if rect.collidepoint(event.pos):
                    self._picker_action(action)
                    return
        elif event.type == pygame.MOUSEWHEEL:
            self._turn_picker_page(-1 if event.y > 0 else 1)

    def _picker_action(self, action):
        kind = action[0]
        if kind == "select":
            choices = self.map_categories.get(self.map_category) or []
            index = action[1]
            if 0 <= index < len(choices):
                self._select_map_choice(choices[index])
        elif kind == "page":
            self._turn_picker_page(action[1])
        elif kind == "template":
            self._toggle_template(action[1])
        elif kind == "param":
            self._step_random_param(action[1], action[2])

    def _turn_picker_page(self, step):
        choices = self.map_categories.get(self.map_category) or []
        pages = max(1, -(-len(choices) // self._picker_per_page))
        page = max(0, min(self._picker_page + step, pages - 1))
        if page != self._picker_page:
            self._picker_page = page
            self._picker_hits = []     # the old page's rects must not resolve
            self.audio.play("click")

    def _toggle_template(self, index):
        base = get_preset(RANDOM_LEVEL_ID)
        count = len(base.templates)
        enabled = set(self.random_settings.get("templates")
                      or range(count))
        if index in enabled:
            if len(enabled) <= 1:
                self.audio.play("error")
                return              # at least one template must stay on
            enabled.discard(index)
        else:
            enabled.add(index)
        self.random_settings["templates"] = sorted(i for i in enabled if i < count)
        self._apply_random_settings()

    def _step_random_param(self, key, direction):
        bounds = RANDOM_SETTING_BOUNDS.get(key)
        if bounds is None:
            return
        low, high = bounds
        step = next((s for k, _l, _lo, _hi, s in RANDOM_PARAMS if k == key), 1)
        value = float(self.random_settings.get(key, low)) + direction * step
        value = max(float(low), min(float(high), value))
        if key in ("sections", "lives"):
            value = int(round(value))
        else:
            value = round(value, 1)
        self.random_settings[key] = value
        self._apply_random_settings()

    def _apply_random_settings(self):
        choice = self._tuned_random_choice()
        self.map_categories["random"] = [choice]
        self.map_category = "random"
        self._map_card_cache.clear()    # the label carries the new tuning
        self._select_map_choice(choice)

    # ------------------------------------------------------------------ flow
    def _to_menu(self):
        self.audio.play("click")
        if self.peer is not None:
            self.peer.close()
            self.peer = None
        from .menu import MenuScene
        self.manager.switch(MenuScene(self.manager))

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
        """Leave the room but stay in the Cloud Match screens."""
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
                               seat_map=dict(self.seat_map))
        except Exception:   # noqa: BLE001 - a bad map must not quit the game
            log.exception("could not open the Cloud Match")
            self.peer = peer
            self.error = "Could not start the match"
            self._started = False
            return False
        self.manager.switch(scene)
        return True

    # ------------------------------------------------------------------ events
    def handle_event(self, event):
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
        if (self.is_host and not any(info["ready"] for info in self.players.values())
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
        if self.leave_button.handle_event(event) == "click":
            self._leave_room()
            return
        if self.ready_button.handle_event(event) == "click":
            self._toggle_ready()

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
            self.map_choice = choice
            duration = wire_duration(message.get("duration"))
            if duration is not None:
                self.duration = duration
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
        elif kind == "map" and not self.is_host:
            choice = self._accept_map(message.get("map"))
            if choice is not None:
                self.map_choice = choice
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
            self.map_choice = choice
            duration = wire_duration(message.get("duration"))
            if duration is not None:
                self.duration = duration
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
        elif kind == "error":
            self.error = ("The other player runs a different game version"
                          if message.get("error") == "protocol"
                          else "The match is full" if message.get("error") == "full"
                          else "The match has already started"
                          if message.get("error") == "started"
                          else str(message.get("error")))

    def update(self, dt):
        self._poll_network()
        self._apply_community_rows()
        if self._start_pending and self.peer is not None:
            self._start_pending = False
            self._open_match()
        else:
            self._start_pending = False

    # ------------------------------------------------------------------ draw
    def draw(self, surface):
        surface.blit(self.background, (0, 0))
        if self.picker_open:
            self._draw_picker(surface)
            return
        draw_text(surface, "Cloud Match", (config.WINDOW_W // 2, px(70)), 46, config.TEXT,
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
        if self.is_host:
            # The address stays visible once players join: latecomers can still join.
            draw_text(surface, t("Room"), (self.card.centerx - px(100), self.card.y + px(58)),
                      15, config.TEXT_DIM, anchor="midright")
            draw_text(surface, verbatim(self._address()),
                      (self.card.centerx - px(86), self.card.y + px(58)), 18, config.TEXT,
                      kind="mono", anchor="midleft")
        self._draw_map_row(surface, self.card.y + px(82))
        if self.is_host and not any(info["ready"] for info in self.players.values()):
            self._place_map_buttons(self.card.y + px(98))
            self.prev_map_button.draw(surface)
            self.next_map_button.draw(surface)
            self._place_choose_button(self.card.y + px(150))
            self.choose_map_button.draw(surface)
        self._draw_time_row(surface, self.card.y + px(196))
        if self.is_host and not any(info["ready"] for info in self.players.values()):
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

    # --- picker drawing -------------------------------------------------------
    def _draw_picker(self, surface):
        card = self.picker_card
        pygame.draw.rect(surface, config.PANEL_BG, card, border_radius=px(8))
        pygame.draw.rect(surface, config.PANEL_EDGE, card, max(1, px(1)), border_radius=px(8))
        draw_text(surface, "SELECT MAP", (card.centerx, card.y + px(24)), 22,
                  config.TEXT, kind="bold", anchor="center")
        for category, button in self.category_buttons.items():
            button.style = "primary" if category == self.map_category else "plain"
            button.draw(surface)
        self._picker_hits = []
        choices = self.map_categories.get(self.map_category) or []
        per_page = self._picker_per_page
        pages = max(1, -(-len(choices) // per_page))
        self._picker_page = max(0, min(self._picker_page, pages - 1))
        if not choices:
            draw_text(surface, self._community_status_text() or "No levels in this category yet",
                      (card.centerx, card.y + px(240)), 16, config.TEXT_FAINT,
                      anchor="center")
        for slot in range(per_page if choices else 0):
            index = self._picker_page * per_page + slot
            if index >= len(choices):
                break
            rect = self._picker_card_rect(slot)
            choice = choices[index]
            self._draw_picker_card(surface, choice, rect,
                                   selected=choice == self.map_choice)
            self._picker_hits.append((("select", index), rect))
        # Paging.
        page_y = card.y + px(490)
        prev = pygame.Rect(card.x + px(32), page_y, px(34), px(24))
        nxt = pygame.Rect(card.right - px(66), page_y, px(34), px(24))
        for rect, glyph in ((prev, "‹"), (nxt, "›")):
            pygame.draw.rect(surface, (16, 22, 42), rect, border_radius=px(4))
            draw_text(surface, glyph, rect.center, 16,
                      config.TEXT_DIM if pages > 1 else config.TEXT_FAINT, anchor="center")
            self._picker_hits.append((("page", -1 if rect is prev else 1), rect))
        draw_text(surface, f"{self._picker_page + 1} / {pages}",
                  (card.centerx, page_y + px(12)), 13, config.TEXT_FAINT, anchor="center")
        if self.map_category == "random":
            self._draw_random_panel(surface, card.y + px(296))
        status = self._community_status_text()
        if status and choices:
            draw_text(surface, status, (card.centerx, card.y + px(540)), 12,
                      config.TEXT_FAINT, anchor="center")
        self.picker_done.draw(surface)

    def _draw_picker_card(self, surface, choice, rect, selected=False):
        """One map card: the Community page card, filled from the map's data."""
        from .community_browser import draw_level_card, level_star_rects

        spec, info = self._map_card_data(choice)
        engagement = self.map_category == "community"
        stars = level_star_rects(rect) if engagement else None
        draw_level_card(surface, rect, info, spec, stars=stars,
                        show_engagement=engagement, show_layout=spec is not None)
        if selected:
            pygame.draw.rect(surface, config.ACCENT, rect, max(2, px(2)),
                             border_radius=px(6))

    def _map_card_data(self, choice):
        """(spec, info) of one map card, parsed once per map instead of per frame."""
        key = (choice.level_id, choice.seed, choice.daily_day)
        cached = self._map_card_cache.get(key)
        if cached is None:
            spec = self._map_preview_spec(choice)
            cached = (spec, self._map_card_info(choice, spec))
            self._map_card_cache[key] = cached
        return cached

    def _map_card_info(self, choice, spec):
        """The card text of one map choice (a community row when we have it)."""
        from ..community_browse import CommunityLevelInfo, level_info

        if self.map_category == "community":
            row = self._community_row(choice)
            if row is not None:
                return level_info(row)
        name = map_label(choice)
        if choice.level_id == config.DAILY_LEVEL_ID:
            # "Daily YYYY-MM-DD" is a pattern translation; the card renders
            # names verbatim, so translate it here.
            name = translate(name)
        time_limit, obstacles, pickups = self._spec_counts(spec)
        return CommunityLevelInfo(
            row_id=str(choice.level_id),
            name=name,
            uploader=self._map_uploader(choice),
            time_limit=time_limit,
            obstacle_count=obstacles,
            pickup_count=pickups,
        )

    @staticmethod
    def _spec_counts(spec):
        """(time limit, obstacles, pickups), summed over the sections like the browser."""
        if spec is None:
            return 0.0, 0, 0
        sections = getattr(spec, "sections", ()) or ()
        if sections:
            return (float(getattr(sections[0], "time_limit", 0.0) or 0.0),
                    sum(len(getattr(s, "obstacles", ()) or ()) for s in sections),
                    sum(len(getattr(s, "pickups", ()) or ()) for s in sections))
        return (float(getattr(spec, "time_limit", 0.0) or 0.0),
                len(getattr(spec, "obstacles", ()) or ()),
                len(getattr(spec, "pickups", ()) or ()))

    def _map_uploader(self, choice):
        """The uploader line of a map without a public row (translated UI labels)."""
        if choice.snapshot is not None:
            return t("Shared") if self.map_category == "community" else t("Custom level")
        if choice.level_id == RANDOM_LEVEL_ID:
            return t("Generated")
        return t("Built-in")

    def _community_row(self, choice):
        from .. import data

        try:
            return data.COMMUNITY_ROWS.get(int(choice.level_id))
        except (TypeError, ValueError, OverflowError):
            return None

    def _map_preview_spec(self, choice):
        """The level drawn in a map card (None when building it is too costly)."""
        if choice.snapshot is not None:
            try:
                from ..data_serialization import custom_level_from_snapshot
                return custom_level_from_snapshot(choice.snapshot)
            except (ValueError, TypeError, KeyError, OverflowError):
                return None
        if choice.level_id == config.DAILY_LEVEL_ID:
            return None                 # generating the day's map while drawing is too slow
        from ..level_presets import is_dynamic_level
        if is_dynamic_level(choice.level_id):
            return None                 # a random layout is generated when the match starts
        try:
            from .. import data
            return data.get_level(choice.level_id)
        except Exception:  # noqa: BLE001 - an unknown map just has no thumbnail
            return None

    def _community_status_text(self):
        """The refresh state line shown in the picker ('' when nothing to say)."""
        if self.map_category != "community":
            return ""
        if self._community_fetch in ("loading", "loaded"):
            return "Refreshing community levels…"
        if self._community_fetch == "failed":
            return "Could not refresh community levels"
        return ""

    def _draw_random_panel(self, surface, y):
        card = self.picker_card
        base = get_preset(RANDOM_LEVEL_ID)
        draw_text(surface, "Templates", (card.x + px(32), y), 14, config.TEXT_FAINT,
                  kind="bold")
        enabled = set(self.random_settings.get("templates", range(len(base.templates))))
        gap = px(8)
        width = (card.w - px(64) - 2 * gap) // 3
        for index, template in enumerate(base.templates):
            col, row = index % 3, index // 3
            rect = pygame.Rect(card.x + px(32) + col * (width + gap),
                               y + px(18) + row * px(32), width, px(28))
            on = index in enabled
            pygame.draw.rect(surface, (30, 44, 70) if on else (16, 22, 42),
                             rect, border_radius=px(4))
            pygame.draw.rect(surface, config.ACCENT if on else config.PANEL_EDGE,
                             rect, max(1, px(1)), border_radius=px(4))
            draw_text(surface, fit_text(template.name, rect.w - px(12), 12),
                      (rect.x + px(6), rect.centery), 12,
                      config.TEXT if on else config.TEXT_FAINT, anchor="midleft")
            self._picker_hits.append((("template", index), rect))
        params_y = y + px(18) + 2 * px(32) + px(6)
        col_w = (card.w - px(64)) // 2
        for index, (key, label, low, high, step) in enumerate(RANDOM_PARAMS):
            col, row = index % 2, index // 2
            x = card.x + px(32) + col * col_w
            row_y = params_y + row * px(30)
            value = self.random_settings.get(key, low)
            draw_text(surface, label, (x, row_y + px(12)), 13, config.TEXT_DIM,
                      anchor="midleft")
            minus = pygame.Rect(x + col_w - px(96), row_y, px(26), px(24))
            plus = pygame.Rect(x + col_w - px(58), row_y, px(26), px(24))
            for rect, glyph, direction in ((minus, "−", -1), (plus, "+", 1)):
                pygame.draw.rect(surface, (16, 22, 42), rect, border_radius=px(4))
                draw_text(surface, glyph, rect.center, 15, config.TEXT, anchor="center")
                self._picker_hits.append((("param", key, direction), rect))
            shown = (t("{seconds}s", seconds=f"{value:.0f}") if key == "time_limit"
                     else f"{value:.1f}" if key == "target_radius" else str(int(value)))
            draw_text(surface, shown, (x + col_w - px(128), row_y + px(12)), 13,
                      config.TEXT, kind="bold", anchor="midright")

    def on_exit(self):
        if self.peer is not None:
            self.peer.close()
            self.peer = None


__all__ = ["VersusLobbyScene", "player_name", "players_from_message", "players_to_message",
           "wire_duration"]
