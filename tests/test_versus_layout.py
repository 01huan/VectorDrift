"""Floating opponent window geometry."""

import pygame
import pytest

from vector_drift.scenes import versus_layout as layout


def test_the_play_area_is_below_the_header():
    area = layout.play_area_rect()
    assert area.top == pygame.Rect(0, 0, 0, layout.HEADER_H).h
    assert area.width > 0 and area.height > 0


def test_the_default_window_sits_inside_the_top_right():
    area = layout.play_area_rect()
    rect = layout.default_window_rect(area)
    assert area.contains(rect)
    assert rect.right <= area.right and rect.top >= area.top


def test_the_window_is_clamped_inside_the_area():
    area = layout.play_area_rect()
    rect = layout.clamp_window_rect(pygame.Rect(-500, -500, 200, 100), area)
    assert area.contains(rect)
    assert rect.w >= pygame.Rect(0, 0, layout.WINDOW_MIN_W, 0).w
    rect = layout.clamp_window_rect(pygame.Rect(5000, 5000, 5000, 5000), area)
    assert area.contains(rect)


def test_window_prefs_round_trip():
    area = layout.play_area_rect()
    rect = layout.default_window_rect(area)
    saved = layout.window_to_prefs(rect, False, area)
    back, visible = layout.window_from_prefs(saved, area)
    assert visible is False
    assert back.topleft == rect.topleft
    assert back.w == rect.w


def test_bad_prefs_fall_back_to_the_default():
    area = layout.play_area_rect()
    rect, visible = layout.window_from_prefs({"w": "huge"}, area)
    assert visible is True
    assert rect == layout.default_window_rect(area)


def test_an_overflowing_saved_number_falls_back_to_the_default():
    area = layout.play_area_rect()
    rect, visible = layout.window_from_prefs({"y": 10 ** 400}, area)
    assert visible is True
    assert rect == layout.default_window_rect(area)


def test_the_map_keeps_its_aspect_inside_the_window():
    rect = layout.default_window_rect()
    map_ = layout.map_rect(rect)
    assert rect.contains(map_)
    assert map_.w / map_.h == pytest.approx(4 / 3, abs=0.03)
