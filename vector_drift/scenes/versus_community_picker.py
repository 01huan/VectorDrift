"""LAN Match: picking a community map is browsing the Community page.

The Community category of the map picker can hold hundreds of levels, so
it offers the same screen as the Community page itself - search by name
or uploader, sort order, filters and paging - instead of a second,
smaller browser.  The lobby hosts an instance of that page as an overlay:
the room and the LAN connection stay alive underneath, and a card click
registers the level for this session and selects it as the match map.
"""

from __future__ import annotations

import pygame

from .. import data
from .community_levels import CommunityLevelsScene


class VersusCommunityPickerScene(CommunityLevelsScene):
    """The Community Levels page, hosted inside the LAN Match lobby.

    ``lobby`` is the VersusLobbyScene that opened it.  This is not a
    manager scene of its own: Back and a card click both return to it.
    """

    def __init__(self, manager, lobby):
        self.lobby = lobby
        self._closed = False
        self._offline_fallback_pending = False
        super().__init__(manager)

    # ------------------------------------------------------- room navigation

    def _close(self):
        """Leave the page and give the lobby back its picker."""
        if self._closed:
            return
        self._closed = True
        self.lobby._close_community_picker()

    def _go_back(self):
        self._close()

    def handle_event(self, event):
        # Escape leaves the page for the lobby picker, unless the sort
        # dropdown is open: that one closes itself first.
        if (event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE
                and not self.sort_menu.open):
            self._close()
            return
        super().handle_event(event)

    def _switch_category(self, kind):
        # The Functions tab has no meaning while picking a LAN map.
        return

    def _draw_tabs(self, surface):
        self.tab_functions.enabled = False
        super()._draw_tabs(surface)

    def _state_store(self):
        """Search / sort kept per lobby, never shared with the Community page."""
        store = getattr(self.lobby, "_community_picker_state", None)
        if store is None:
            store = {}
            self.lobby._community_picker_state = store
        return store

    # ------------------------------------------------------------ the pick

    def _on_error(self, exc):
        super()._on_error(exc)
        # Offline is normal in a LAN room: when the public table cannot be
        # reached, the community levels already downloaded this session stay
        # browsable (the lobby keeps them selectable too).  The fetch
        # callback runs on a worker thread, so it only asks for the
        # fallback; update() reads the shared registry on the main thread.
        self._offline_fallback_pending = True

    def update(self, dt):
        super().update(dt)
        if not getattr(self, "_offline_fallback_pending", False):
            return
        if self.levels:
            self._offline_fallback_pending = False   # a load succeeded
            return
        cached = list(data.COMMUNITY_ROWS.values())
        if cached:
            # The rows may have been registered a frame after the failure:
            # keep waiting until there is something to show.
            self._offline_fallback_pending = False
            self.levels = cached
            self._dirty = True

    def _primary_action(self, row):
        """A card click: select the level as the LAN map, then return."""
        level_data = row.get("level_data") if isinstance(row, dict) else None
        if not isinstance(level_data, dict):
            self.status = "Invalid level data: cannot open."
            self.audio.play("error")
            return
        try:
            level_id = data.community_level_id(row.get("id"))
            spec = self._deserialize(level_data, level_id)
        except (ValueError, TypeError, OverflowError) as exc:
            self.status = f"Invalid level data: {exc}"
            self.audio.play("error")
            return
        data.register_community_level(spec)
        data.remember_community_row(spec.id, row)
        # _select_map_choice() plays the click / error itself.
        if self.lobby._pick_community_map(spec.id):
            self._close()
            return
        # The lobby rejected it (a level too big for the wire): say why and
        # stay on the page so another map can be picked.
        self.status = self.lobby.error or "This map is too big to send"

    def _edit(self, row):
        """Editing would leave the room for the editor: point at the page."""
        self.status = "Edit your upload from the Community page."
        self.audio.play("error")


__all__ = ["VersusCommunityPickerScene"]
