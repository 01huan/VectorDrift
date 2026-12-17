"""Community levels: the Levels tab of the shared Community page.

Reads from the public ``community_levels`` Supabase table (anybody may read),
so no login is required to browse.  Opening a card downloads the level JSON,
registers it for this session and starts the level.  A community level is not
the player's own: it never joins the player's custom levels.

The shared browser (search, sort, filter, pagination, cards, tab bar) lives
in :mod:`vector_drift.scenes.community_browser` and is used identically by the
Functions tab; this module only carries what is specific to levels.

The rules live in :mod:`vector_drift.community_browse`; this module only
draws them.
"""

from __future__ import annotations

import pygame

from .. import data
from ..community_browse import (
    DEFAULT_PICKUP_KIND,
    PICKUP_KINDS,
    PICKUP_LABELS,
    SORT_DEFAULT_DESCENDING,
    SORT_NEWEST,
    SORT_TABLE,
    CommunityLevelInfo,
    filter_levels,
    level_info,
)
from ..config import px
from ..data import LevelSpec
from ..ui import Button, TextInput
from ..account import community
from .community_browser import (
    _EXTRA_W,
    _EXTRA_X,
    _FILTER_Y,
    _MIN_INPUT_GAP,
    _MIN_INPUT_W,
    _MIN_INPUT_X,
    _TOOLBAR_Y,
    CommunityBrowserScene,
    draw_level_card,
    draw_level_preview,
    level_star_rects,
    level_thumb_rect,
)

_EDITOR_ID_SPACE = 1000     # the level editor hands out ids starting here


def _profile_level_ids(session) -> set:
    """Every level id the saved profile still references.

    The same pools the level editor allocator avoids (see
    ``level_editor_files._build_spec``): a recycled id would inherit the dead
    level's records / paid-answer / reward state.
    """
    if session is None:
        return set()
    pools = (
        getattr(session, "custom_level_ids", ()) or (),
        getattr(session, "records", ()) or (),              # dict keys
        getattr(session, "clear_rewarded_levels", ()) or (),
        getattr(session, "paid_answer_levels", ()) or (),
        getattr(session, "collected_money_pickups", ()) or (),
    )
    ids = set()
    for pool in pools:
        for item in pool:
            # pools of (level_id, x, y[, ...]) keys unpack to ints too
            candidate = item[0] if isinstance(item, (tuple, list)) and item else item
            try:
                ids.add(int(candidate))
            except (TypeError, ValueError, OverflowError):
                continue
    return ids


def _fresh_editor_id(session) -> int:
    """A fresh editor id for a local copy, unused by built-ins and the profile."""
    taken = _profile_level_ids(session)
    high_water = _EDITOR_ID_SPACE
    if session is not None:
        try:
            high_water = int(getattr(session, "next_custom_level_id", _EDITOR_ID_SPACE)
                             or _EDITOR_ID_SPACE)
        except (TypeError, ValueError, OverflowError):
            pass
    candidate = max(_EDITOR_ID_SPACE, high_water)

    def in_use(candidate: int) -> bool:
        if candidate < _EDITOR_ID_SPACE:
            return True
        if candidate in data.CUSTOM_LEVELS or candidate in taken:
            return True
        return any(getattr(level, "id", None) == candidate for level in data.LEVELS)

    while in_use(candidate):
        candidate += 1
    return candidate


def _editable_local_id(level_data, session) -> int:
    """The id the local editable copy of a published level may keep.

    Keeping the original ``level_data.id`` lets the level editor's existing
    "re-upload updates the same community row" behaviour work: saving the
    edit syncs the published row instead of creating a duplicate.  The
    original id is only reused when it is a plausible editor id (>= 1000)
    and unused; otherwise a fresh editor id is handed out.
    """
    raw = level_data.get("id") if isinstance(level_data, dict) else None
    try:
        rid = int(raw)
    except (TypeError, ValueError, OverflowError):
        rid = None

    taken = _profile_level_ids(session)

    def in_use(candidate: int) -> bool:
        if candidate < _EDITOR_ID_SPACE:
            return True
        if candidate in data.CUSTOM_LEVELS or candidate in taken:
            return True
        return any(getattr(level, "id", None) == candidate for level in data.LEVELS)

    if rid is not None and not in_use(rid):
        return rid
    return _fresh_editor_id(session)


class CommunityLevelsScene(CommunityBrowserScene):
    kind = "levels"
    content_label = "levels"
    back_label = "Back"

    def _default_back_target(self):
        from .level_editor_menu import LevelEditorMenuScene

        return LevelEditorMenuScene

    # ------------------------------------------------------------------ hooks

    def _default_sort_key(self):
        return SORT_NEWEST

    @staticmethod
    def _default_direction(sort_key: str) -> bool:
        return SORT_DEFAULT_DESCENDING.get(sort_key, False)

    def _sort_table(self):
        return SORT_TABLE

    def _build_extra_widgets(self):
        self.sort_key = SORT_NEWEST
        self.descending = True
        self.pickup_kind = DEFAULT_PICKUP_KIND
        self.pickup_button = Button((px(_EXTRA_X), px(_TOOLBAR_Y), px(_EXTRA_W), px(30)),
                                    "Pickup: Money", style="plain", font_size=14)
        self.min_plays_input = TextInput(
            (px(_MIN_INPUT_X), px(_FILTER_Y), px(_MIN_INPUT_W), px(28)),
            "plays", font_size=13, numeric=True, on_change=self._on_filter_changed)
        self.min_clears_input = TextInput(
            (px(_MIN_INPUT_X + _MIN_INPUT_W + _MIN_INPUT_GAP), px(_FILTER_Y), px(_MIN_INPUT_W), px(28)),
            "clears", font_size=13, numeric=True, on_change=self._on_filter_changed)
        self.min_clearers_input = TextInput(
            (px(_MIN_INPUT_X + 2 * (_MIN_INPUT_W + _MIN_INPUT_GAP)), px(_FILTER_Y), px(_MIN_INPUT_W), px(28)),
            "players", font_size=13, numeric=True, on_change=self._on_filter_changed)

    def _extra_inputs(self):
        return (self.min_plays_input, self.min_clears_input, self.min_clearers_input)

    def _extra_state(self):
        return {"pickup_kind": self.pickup_kind}

    def _restore_extra_state(self, state):
        kind = state.get("pickup_kind")
        if kind in PICKUP_KINDS:
            self.pickup_kind = kind

    def _reset_extra_filters(self):
        self.pickup_kind = DEFAULT_PICKUP_KIND

    def _handle_extra_event(self, event):
        if self.pickup_button.handle_event(event) == "click":
            self.audio.play("click")
            self._cycle_pickup_kind()
            return True
        return False

    def _cycle_pickup_kind(self):
        """Next pickup kind for the "how many of this pickup" sort."""
        try:
            index = PICKUP_KINDS.index(self.pickup_kind)
        except ValueError:
            index = 0
        self.pickup_kind = PICKUP_KINDS[(index + 1) % len(PICKUP_KINDS)]
        self._on_filter_changed()

    def _draw_extra_toolbar(self, surface):
        self.pickup_button.label = f"Pickup: {PICKUP_LABELS.get(self.pickup_kind, self.pickup_kind)}"
        self.pickup_button.draw(surface)

    def _draw_extra_filters(self, surface):
        self.min_plays_input.draw(surface)
        self.min_clears_input.draw(surface)
        self.min_clearers_input.draw(surface)

    def _filter_caption(self):
        return "At least"

    # ---------------------------------------------------------------- data hooks

    def _fetch_rows(self, on_success, on_error):
        community.fetch_community_levels(on_success=on_success, on_error=on_error)

    def _on_loaded(self, rows):
        super()._on_loaded(rows)
        # A downloaded community level stays available for the rest of the
        # session (LAN Match can pick it as a map), not only once it is
        # opened for play.  The fetch callback runs on a background thread, so
        # it only hands the rows over: update() registers them on the main
        # thread, which is the one reading the registry while drawing.
        self._pending_community_rows = list(self.levels)

    def update(self, dt):
        super().update(dt)
        rows = getattr(self, "_pending_community_rows", None)
        if rows is None:
            return
        self._pending_community_rows = None
        data.register_downloaded_community_levels(rows)

    def _delete_row(self, row_id, account, on_success, on_error):
        community.delete_community_level(row_id, account, on_success=on_success, on_error=on_error)

    def _info_for_row(self, row):
        return level_info(row)

    def _filter_infos(self, infos):
        return filter_levels(
            infos,
            name_query=self.name_input.text,
            uploader_query=self.uploader_input.text,
            min_plays=self._min_count(self.min_plays_input),
            min_clears=self._min_count(self.min_clears_input),
            min_clearers=self._min_count(self.min_clearers_input),
            sort_key=self.sort_key,
            descending=self.descending,
            pickup_kind=self.pickup_kind,
        )

    def _manage_rect(self, rect):
        return self._card_button_rect(rect, 52)

    def _engagement_api(self):
        from ..account import community

        return (community.fetch_level_engagement,
                community.set_level_favorite,
                community.set_level_rating)

    def _favorite_rect(self, rect, row=None):
        """The ♥ (favorite) button: first on owned cards, next to the import."""
        owner = self._is_owner(row) if row is not None else False
        return self._card_button_rect(rect, 78 if owner else 26)

    def _import_rect(self, rect, row=None):
        """The ↓ (import) button: the slot before the favorite on owned cards."""
        owner = self._is_owner(row) if row is not None else False
        return self._card_button_rect(rect, 104 if owner else 52)

    def _card_star_rects(self, rect):
        """The five rating stars in the bottom-right corner of the card."""
        return level_star_rects(rect)

    def _import_action(self, row):
        """The import action: save a private copy into your custom levels.

        The published level is never modified and the local copy always gets
        a fresh editor id, so importing never overwrites or shadows any
        existing custom level — not even one of your own.  A name that is
        already taken in the player's library is suffixed with (2), (3), ...
        instead of creating a duplicate.
        """
        if not isinstance(row, dict):
            self.status = "Invalid level data: cannot import."
            return
        level_data = row.get("level_data")
        if not isinstance(level_data, dict):
            self.status = "Invalid level data: cannot import."
            return
        local_id = _fresh_editor_id(self.session)
        try:
            spec = data.level_spec_from_public(level_data, local_id)
        except (ValueError, TypeError, OverflowError) as exc:
            self.status = f"Invalid level data: {exc}"
            return
        custom = list(getattr(self.session, "custom_levels", ()) or [])
        final_name = data.unique_level_name(spec.name, custom)
        if final_name != spec.name:
            spec = data.level_spec_from_public({**level_data, "name": final_name}, local_id)
        try:
            data.register_custom_level(spec)
        except ValueError as exc:
            self.status = f"Cannot import: {exc}"
            return
        if all(getattr(item, "id", None) != spec.id for item in custom):
            custom.append(spec)
            self.session.custom_levels = custom
        ids = set(getattr(self.session, "custom_level_ids", set()) or set())
        ids.add(spec.id)
        self.session.custom_level_ids = ids
        try:
            from ..account.integration import save_progress
            save_progress(self.manager.account, self.session)
        except Exception:  # noqa: BLE001 - importing must not block the page
            pass
        self.status = f"Imported “{spec.name}” into your custom levels."
        self._dirty = True

    def _edit(self, lvl):
        """Open a local, editable copy of a level the user published.

        The copy is added to the player's own custom levels (it is never an
        alias of the published row); keeping the original ``level_data.id``
        when it is free lets the level editor sync the published row on
        save through the existing machinery.  If no local id is reusable the
        copy gets a fresh id and re-publishing creates a new row.
        """
        if not self._is_owner(lvl):
            self.status = "You can only edit your own uploads."
            return
        level_data = lvl.get("level_data") if isinstance(lvl, dict) else None
        if not isinstance(level_data, dict):
            self.status = "Invalid level data: cannot open the editor."
            return
        custom = list(getattr(self.session, "custom_levels", ()) or [])
        try:
            local_id = _editable_local_id(level_data, self.session)
            # The copy must not repeat a name from the library (the level with
            # the copy's own id is the one being edited): the editor refuses
            # to save a duplicate, and a fresh id is not that level's own.
            name = data.unique_level_name(
                level_data.get("name"),
                [item for item in custom if getattr(item, "id", None) != local_id])
            spec = data.level_spec_from_public({**level_data, "name": name}, local_id)
        except (ValueError, TypeError, OverflowError) as exc:
            self.status = f"Invalid level data: {exc}"
            return
        try:
            data.register_custom_level(spec)
        except ValueError as exc:
            self.status = f"Cannot edit: {exc}"
            return
        if all(getattr(item, "id", None) != spec.id for item in custom):
            custom.append(spec)
            self.session.custom_levels = custom
        ids = set(getattr(self.session, "custom_level_ids", set()) or set())
        ids.add(spec.id)
        self.session.custom_level_ids = ids
        try:
            from ..account.integration import save_progress
            save_progress(self.manager.account, self.session)
        except Exception:  # noqa: BLE001 - saving the copy must not block the editor
            pass
        self.status = f"Editing “{spec.name}” — a local copy. Save re-publishes your upload."
        from .level_editor import LevelEditorScene
        self.manager.switch(LevelEditorScene(self.manager, level=spec))

    def _primary_action(self, row):
        self._open(row)

    # ------------------------------------------------------------------ cards

    def _open(self, lvl: dict):
        level_id = data.community_level_id(lvl.get("id"))
        try:
            spec = self._deserialize(lvl.get("level_data") or {}, level_id)
        except (ValueError, TypeError, OverflowError) as exc:
            self.status = f"Invalid level data: {exc}"
            return
        # A community level belongs to another player: it is registered in the
        # community registry only.  It is never added to the player's own
        # custom levels, so playing it does not put it into the level editor
        # list (and does not save it with the profile).
        data.register_community_level(spec)
        data.remember_community_row(spec.id, lvl)
        self.session.level_id = spec.id
        self.session.fx_text = self.session.fy_text = ""
        self.session.blocks = []
        self.session.random_seed = None
        self.session.level_source = "community"
        from .game import GameScene
        self.manager.switch(GameScene(self.manager))

    def _deserialize(self, d: dict, level_id: int) -> LevelSpec:
        """Validate public ``level_data`` into a spec with a local id.

        The uploader-supplied ``id`` is ignored: ``level_id`` is generated
        locally from the remote row UUID (see ``data.community_level_id``), so
        a crafted integer can never become a global level id.
        """
        return data.level_spec_from_public(d, level_id)

    # ------------------------------------------------------------------ preview

    def _preview_spec(self, lvl: dict):
        """The validated spec of a row, cached (parsing is not free)."""
        if not isinstance(lvl, dict):
            return None
        key = str(lvl.get("id") or "")
        if key and key in self._preview_cache:
            return self._preview_cache[key]
        try:
            spec = data.level_spec_from_public(lvl.get("level_data") or {}, 0)
        except (ValueError, TypeError, OverflowError):
            spec = None
        if key:
            self._preview_cache[key] = spec
        return spec

    def _draw_preview(self, surface, lvl: dict, rect: pygame.Rect):
        """Draw a tiny preview of the level layout inside ``rect``.

        The public ``level_data`` is validated first; an invalid row just
        leaves the empty preview instead of raising while the player browses.
        """
        draw_level_preview(surface, self._preview_spec(lvl), level_thumb_rect(rect))

    # -------------------------------------------------------------------- draw

    def _draw_card(self, surface, lvl: dict, info: CommunityLevelInfo, rect: pygame.Rect,
                   del_rect=None, manage_rect=None, fav_rect=None, import_rect=None, stars=None):
        """One level card: the shared community card, plus its action buttons."""
        row_id = str(lvl.get("id") or "") if isinstance(lvl, dict) else ""
        draw_level_card(surface, rect, info, self._preview_spec(lvl),
                        owner=self._is_owner(lvl), stars=stars)
        # Management buttons (only for the uploader) + engagement buttons.
        self._draw_owner_buttons(surface, lvl, del_rect, manage_rect)
        self._draw_favorite_button(surface, fav_rect,
                                   row_id in self._my_favorites if row_id else False)
        self._draw_import_button(surface, import_rect)


# Aliases (the scene is reachable under a few names in tests and scripts).
CommunityLevelScene = CommunityLevelsScene
CommunityBrowserLevelsScene = CommunityLevelsScene
