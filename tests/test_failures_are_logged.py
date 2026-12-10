"""Failures that must not stop play are still written to the log."""

import logging

from vector_drift.account import community_common, integration


class _BrokenClient:
    def table(self, name):
        raise ConnectionError("offline")


def test_engagement_fetch_failure_is_logged_and_empty(caplog):
    with caplog.at_level(logging.WARNING, logger=community_common.__name__):
        favorites, ratings = community_common.fetch_engagement(
            _BrokenClient(), "fav_table", "rating_table", "level_id", "user-1")
    assert (favorites, ratings) == ([], {})
    messages = [r.getMessage() for r in caplog.records]
    assert any("fav_table" in m for m in messages)
    assert any("rating_table" in m for m in messages)


class _Slotted:
    __slots__ = ("sync_status",)


def test_a_session_that_refuses_a_field_is_logged_not_raised(caplog):
    session = _Slotted()
    with caplog.at_level(logging.DEBUG, logger=integration.__name__):
        integration._set_quietly(session, "cloud_save_pending", True)
        integration._set_quietly(session, "sync_status", "idle")
    assert session.sync_status == "idle"
    assert any("cloud_save_pending" in r.getMessage() for r in caplog.records)
