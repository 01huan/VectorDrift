"""LAN Match lobby: choosing the map and match time, the map picker with its
categories, cards and generated-map tuning.
"""

from __future__ import annotations

import pygame

from .. import config
from ..config import px
from ..i18n import t, translate
from ..level_presets import (RANDOM_SETTING_BOUNDS, get_preset,
                             is_dynamic_level, random_settings_defaults,
                             sanitize_random_settings)
from ..ui import draw_text, fit_text
from ..versus_match import MAP_CATEGORIES, MapChoice, map_label, selectable_map_categories
from .versus_lobby_shared import (DURATION_MAX, DURATION_MIN, DURATION_STEP, PICKER_CARD_H,
                                  PICKER_CARD_W, PICKER_COLS, PICKER_GAP_X, PICKER_GAP_Y,
                                  PICKER_ROWS, RANDOM_PARAMS)


class LobbyPickerMixin:
    """VersusLobbyScene methods: see the module docstring."""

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
        return MapChoice(self.random_level_id, seed=self._random_seed, random_settings=settings)

    def _rebuild_maps(self):
        """Group the selectable maps by category (keeping the current tuning)."""
        self._map_card_cache.clear()   # the choices (and their data) may have changed
        self.map_categories = selectable_map_categories(self.session,
                                                        previous=self.map_choice)
        if self.random_settings is not None:
            choices = self.map_categories.setdefault("random", [])
            index = next((i for i, choice in enumerate(choices)
                          if choice.level_id == self.random_level_id), None)
            fresh = self._tuned_random_choice(
                seed=choices[index].seed if index is not None else None)
            if index is not None:
                choices[index] = fresh
            else:
                choices.append(fresh)
        self.map_choices = list(self.map_categories.get(self.map_category, ()))
        self.map_index = (self.map_choices.index(self.map_choice)
                          if self.map_choice in self.map_choices else -1)

    def _adopt_map_choice(self, choice):
        """Follow a map chosen elsewhere (the host's message, a finished match).

        The tuning panel describes the generated map that is current, so the
        card id (and the tuning, when the choice carries it) moves with it.
        """
        if is_dynamic_level(choice.level_id):
            if (choice.level_id != self.random_level_id
                    and self.random_settings is not None):
                # Keep the tuning of the card being left ...
                self._random_settings_by_level[self.random_level_id] = dict(
                    self.random_settings)
                self.random_settings = None
            self.random_level_id = choice.level_id
            if choice.random_settings is not None:
                self.random_settings = dict(choice.random_settings)
            else:
                # No tuning on the wire: the panel shows the card's own
                # stored tuning (or its defaults), never another card's.
                stored = self._random_settings_by_level.get(choice.level_id)
                self.random_settings = (dict(stored) if stored is not None
                                        else random_settings_defaults(
                                            get_preset(choice.level_id)))
            if choice.seed is not None:
                self._random_seed = choice.seed
            self._map_card_cache.clear()   # a card may already be cached for this id
        self.map_choice = choice

    def _select_map_choice(self, choice):
        if not self._map_fits(choice):
            self.error = "This map is too big to send"
            self.audio.play("error")
            return False
        if is_dynamic_level(choice.level_id):
            self._adopt_map_choice(choice)
            tuned = self._tuned_random_choice(seed=choice.seed)
            choices = self.map_categories.setdefault(self.map_category, [])
            if choice in choices:
                choices[choices.index(choice)] = tuned
            choice = tuned
            self._map_card_cache.clear()   # the card label carries the new tuning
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
            self.random_settings = random_settings_defaults(get_preset(self.random_level_id))
        self._rebuild_maps()
        choices = self.map_categories.get(category) or []
        if category == "community":
            # Browsing community maps opens the Community page: the map
            # changes only when a card is clicked there, never just by
            # looking at the category.
            index = (choices.index(self.map_choice) if self.map_choice in choices
                     else self.category_index.get(category, 0))
            self._picker_page = index // self._picker_per_page if choices else 0
            self._open_community_picker()
            return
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

    def _open_community_picker(self):
        """Host the Community Levels page over the picker (search, sort, ...)."""
        if self.community_picker is not None:
            return
        from .versus_community_picker import VersusCommunityPickerScene
        self.community_picker = VersusCommunityPickerScene(self.manager, self)

    def _close_community_picker(self):
        self.community_picker = None
        self._picker_hits = []     # the old page's rects must not resolve a click
        # The page may have registered levels the grid did not know about.
        self._rebuild_maps()

    def _pick_community_map(self, level_id):
        """Select a community level (picked on the Community page) as the map."""
        self.map_category = "community"
        self._rebuild_maps()
        choices = self.map_categories.get("community") or []
        choice = next((c for c in choices if c.level_id == level_id), None)
        if choice is None:
            self.error = "This map is not available"
            self.audio.play("error")
            return False
        if not self._select_map_choice(choice):
            return False
        self.error = ""            # a pick that worked clears an old failure
        self._picker_page = choices.index(choice) // self._picker_per_page
        return True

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
        """Whether a map's messages fit the wire (a huge level may not).

        The map never travels alone: the start and welcome messages carry it
        with the full roster, so a map that only just fits the map message
        would still fail when the match starts.  The check uses the worst
        case (every seat filled, longest names, longest clock).
        """
        from ..versus_match import MAX_PLAYERS, PROTOCOL_VERSION, encode_message

        map_dict = choice.to_dict()
        # Names are capped at 24 characters, not bytes, and the wire is JSON:
        # a control character is escaped as \uXXXX (6 bytes), the true worst
        # case.  "false" is also a byte longer than "true".
        worst_name = "\x00" * 24
        players = [{"seat": seat, "name": worst_name, "ready": False}
                   for seat in range(MAX_PLAYERS)]
        messages = (
            {"type": "map", "map": map_dict},
            {"type": "start", "map": map_dict, "duration": 3600.0,
             "preview": False, "players": players},
            {"type": "welcome", "protocol": PROTOCOL_VERSION,
             "seat": MAX_PLAYERS - 1, "name": worst_name, "map": map_dict,
             "duration": 3600.0, "preview": False, "players": players},
        )
        try:
            for message in messages:
                encode_message(message)
        except (TypeError, ValueError):
            return False
        return True

    # ------------------------------------------------------------------ picker
    def _refresh_community_maps(self):
        """Ask the cloud for the Community map list, in the background.

        The lobby must not trust the local cache alone: a player who opens
        the game and goes straight to LAN Match has downloaded nothing yet,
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
        was_open = self.picker_open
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
        if self.map_category == "community" and not was_open:
            # Reopening with Community still selected shows the Community
            # page again, exactly as clicking the tab would.
            self._open_community_picker()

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
        base = get_preset(self.random_level_id)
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
        choices = self.map_categories.setdefault("random", [])
        for i, existing in enumerate(choices):
            if existing.level_id == choice.level_id:
                choices[i] = choice
                break
        else:
            choices.append(choice)
        self.map_category = "random"
        self._map_card_cache.clear()    # the label carries the new tuning
        self._select_map_choice(choice)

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
        if is_dynamic_level(choice.level_id):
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
        base = get_preset(self.random_level_id)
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
