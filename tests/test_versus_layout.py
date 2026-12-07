"""Split-screen geometry: pane heights, clamped divider, 4:3 map layout."""

import pygame
import pytest

from vector_drift.scenes import versus_layout as layout


def test_panes_fill_the_area_below_the_header():
    area = layout.play_area_height()
    opponent, mine = layout.pane_heights()
    assert opponent + mine == area - pygame.Rect(0, 0, 0, layout.DIVIDER_H).h


def test_the_opponent_never_gets_more_than_half():
    assert layout.pane_heights(share=0.9)[0] == layout.pane_heights(share=0.5)[0]
    assert layout.clamp_share(-1) == layout.MIN_OPPONENT_SHARE
    assert layout.clamp_share("x") == layout.OPPONENT_SHARE


def test_a_dragged_divider_round_trips_through_its_share():
    area = layout.play_area_height()
    for share in (0.3, 0.5, 0.42):
        y = layout.divider_y(share)
        assert layout.share_from_divider(y) == pytest.approx(layout.clamp_share(share), abs=0.01)
    assert layout.share_from_divider(0) == layout.MIN_OPPONENT_SHARE
    assert layout.share_from_divider(10 ** 6) == layout.MAX_OPPONENT_SHARE


def test_focus_mode_collapses_the_opponent_to_a_strip():
    area = layout.play_area_height()
    opponent, mine = layout.pane_heights(focus=True)
    assert opponent == layout.FOCUS_STRIP_H
    assert mine == area - opponent


def test_the_map_is_4_by_3_and_inside_its_pane():
    pane = pygame.Rect(0, 54, 1280, 328)
    rect = layout.map_rect(pane)
    assert rect.width / rect.height == pytest.approx(4 / 3, abs=0.02)
    assert pane.contains(rect)
    panel = layout.panel_rect(pane, rect)
    assert panel.right <= pane.right and panel.height <= pane.height
