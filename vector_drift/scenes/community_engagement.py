"""Community favourites and five-star ratings: fetching the caller's own,
toggling a favourite and rating a card.
"""

from __future__ import annotations


class CommunityEngagementMixin:
    """CommunityBrowserScene methods: see the module docstring."""

    def _engagement_api(self):
        """The (fetch, set_favorite, set_rating) functions of this content type.

        Each entry point is resolved lazily (at call time) so tests can
        monkeypatch the account module's attributes.
        """
        raise NotImplementedError

    def _fetch_engagement(self):
        """Load the signed-in player's own favorites and ratings."""
        account = getattr(self.manager, "account", None)
        # Like the rows, only the newest request may write the local state.
        self._engagement_request_id += 1
        request_id = self._engagement_request_id

        def on_ok(payload):
            if request_id != self._engagement_request_id:
                return
            if not isinstance(payload, dict):
                return
            favorites = payload.get("favorites") or []
            ratings = payload.get("ratings") or {}
            self._my_favorites = {str(item) for item in favorites if item}
            clean = {}
            for key, value in ratings.items():
                try:
                    clean[str(key)] = int(value)
                except (TypeError, ValueError):
                    continue
            self._my_ratings = clean
            self._dirty = True

        try:
            self._engagement_api()[0](account, on_success=on_ok, on_error=lambda exc: None)
        except Exception:  # noqa: BLE001 - a missing engagement service never breaks browsing
            pass

    def _is_logged_in(self) -> bool:
        account = getattr(self.manager, "account", None)
        return (account is not None and account.is_authenticated()
                and account.current_user is not None)

    def _toggle_favorite(self, row):
        """Favorite (or unfavorite) one row; guests are asked to log in."""
        account = getattr(self.manager, "account", None)
        row_id = str((row or {}).get("id") or "") if isinstance(row, dict) else ""
        if not row_id:
            return
        if not self._is_logged_in():
            self.status = f"Please log in to favorite {self.content_label}."
            return
        wanted = row_id not in self._my_favorites
        # Apply the click before the server answers: a second click must
        # toggle the row again instead of counting the same change twice.
        self._apply_favorite(row, row_id, wanted)
        self._info_cache.pop(row_id, None)
        self._dirty = True
        self._after_favorite(row)

        def on_ok(_result=None):
            pass  # the local state was already updated optimistically

        def on_err(exc):
            # Revert only when no later click has changed the row since.
            if (row_id in self._my_favorites) == wanted:
                self._apply_favorite(row, row_id, not wanted)
                self._info_cache.pop(row_id, None)
                self._dirty = True
                self._after_favorite(row)
            self.status = f"Could not update your favorite: {exc}"

        try:
            self._engagement_api()[1](row_id, wanted, account,
                                      on_success=on_ok, on_error=on_err)
        except Exception as exc:  # noqa: BLE001 - the button must never break the page
            on_err(exc)

    def _apply_favorite(self, row, row_id, wanted):
        """Set the local favorite state (optimistically, and to revert it)."""
        if wanted:
            self._my_favorites.add(row_id)
        else:
            self._my_favorites.discard(row_id)
        delta = 1 if wanted else -1
        row["favorite_count"] = max(0, int(row.get("favorite_count") or 0) + delta)

    def _rate(self, row, stars: int):
        """Rate one row 1..5 stars; guests are asked to log in."""
        account = getattr(self.manager, "account", None)
        row_id = str((row or {}).get("id") or "") if isinstance(row, dict) else ""
        if not row_id:
            return
        if not self._is_logged_in():
            self.status = f"Please log in to rate {self.content_label}."
            return
        old = self._my_ratings.get(row_id)
        if old == stars:
            return
        # Apply the new rating before the server answers: a second click
        # must update this rating, not create another one.
        self._apply_rating(row, row_id, old, stars)
        self._info_cache.pop(row_id, None)
        self._dirty = True
        self._after_rate(row)

        def on_ok(_result=None):
            pass  # the local state was already updated optimistically

        def on_err(exc):
            # Revert only when no later click has changed the row since.
            if self._my_ratings.get(row_id) == stars:
                self._apply_rating(row, row_id, stars, old)
                self._info_cache.pop(row_id, None)
                self._dirty = True
                self._after_rate(row)
            self.status = f"Could not save your rating: {exc}"

        try:
            self._engagement_api()[2](row_id, stars, account,
                                      on_success=on_ok, on_error=on_err)
        except Exception as exc:  # noqa: BLE001 - the stars must never break the page
            on_err(exc)

    def _apply_rating(self, row, row_id, old, new):
        """Set the local rating (optimistically, and to revert it)."""
        if new is None:
            self._my_ratings.pop(row_id, None)
        else:
            self._my_ratings[row_id] = new
        rating_count = int(row.get("rating_count") or 0)
        rating_total = int(row.get("rating_total") or 0)
        if old is None and new is not None:
            rating_count += 1
            rating_total += new
        elif old is not None and new is None:
            rating_count -= 1
            rating_total -= old
        elif old is not None and new is not None:
            rating_total = rating_total - old + new
        row["rating_count"] = max(0, rating_count)
        row["rating_total"] = max(0, rating_total)

    def _after_favorite(self, row) -> None:
        """Hook: extra work after a favorite toggled (overlay rebuilds, ...)."""

    def _after_rate(self, row) -> None:
        """Hook: extra work after a rating was saved (overlay refresh, ...)."""
