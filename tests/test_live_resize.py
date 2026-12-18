"""Live resize: when the last frame is redrawn while Windows drags the window edge."""

import sys

import pygame
import pytest

from vector_drift import live_resize
from vector_drift.live_resize import LiveResize, draw_frame, fit_rect


# --- fit_rect -----------------------------------------------------------------

def test_fit_rect_letterboxes_a_wider_window():
    assert fit_rect((1600, 720), (1280, 720)) == (160, 0, 1280, 720)


def test_fit_rect_letterboxes_a_taller_window():
    assert fit_rect((1280, 1000), (1280, 720)) == (0, 140, 1280, 720)


def test_fit_rect_scales_down():
    assert fit_rect((640, 360), (1280, 720)) == (0, 0, 640, 360)


@pytest.mark.parametrize("window", [(0, 0), (0, 500), (500, 0), (-1, 10)])
def test_fit_rect_has_no_rect_for_a_window_without_area(window):
    assert fit_rect(window, (1280, 720)) is None


# --- draw_frame ---------------------------------------------------------------

def test_draw_frame_scales_the_frame_into_the_letterbox():
    frame = pygame.Surface((128, 72))
    frame.fill((200, 10, 10))
    display = pygame.Surface((300, 100))
    display.fill((0, 0, 0))
    assert draw_frame(display, frame, (1, 2, 3))
    x, y, w, h = fit_rect((300, 100), (128, 72))
    assert display.get_at((x + w // 2, y + h // 2))[:3] == (200, 10, 10)
    assert display.get_at((1, 50))[:3] == (1, 2, 3)            # the margins
    assert display.get_at((298, 50))[:3] == (1, 2, 3)


def test_draw_frame_keeps_the_margins_on_the_generic_smoothscale(generic_smoothscale):
    # The code path macOS arm64 runs with pygame: it wrote a frame scaled up
    # into the letterbox over the margins (the macos-latest / Python 3.11 job).
    frame = pygame.Surface((128, 72))
    frame.fill((200, 10, 10))
    display = pygame.Surface((300, 100))
    assert draw_frame(display, frame, (1, 2, 3))
    x, y, w, h = fit_rect((300, 100), (128, 72))
    assert display.get_at((x + w // 2, y + h // 2))[:3] == pytest.approx((200, 10, 10), abs=3)
    assert display.get_at((1, 50))[:3] == (1, 2, 3)
    assert display.get_at((298, 50))[:3] == (1, 2, 3)


def test_draw_frame_copies_a_frame_of_the_same_size():
    frame = pygame.Surface((64, 36))
    frame.fill((5, 200, 5))
    display = pygame.Surface((64, 36))
    assert draw_frame(display, frame, (0, 0, 0))
    assert display.get_at((63, 35))[:3] == (5, 200, 5)


def test_draw_frame_draws_nothing_on_an_empty_display():
    assert not draw_frame(pygame.Surface((0, 0)), pygame.Surface((10, 10)), (0, 0, 0))


# --- LiveResize ---------------------------------------------------------------

class _Recorder:
    def __init__(self, result=True, error=None):
        self.calls = []
        self.result = result
        self.error = error

    def __call__(self, frame, size):
        self.calls.append((frame, size))
        if self.error is not None:
            raise self.error
        return self.result


def _live(redraw=None, snapshot=lambda: "frame", enabled=lambda: True):
    redraw = redraw or _Recorder()
    return LiveResize(snapshot, redraw, enabled), redraw


def test_nothing_is_redrawn_outside_a_size_move_loop():
    live, redraw = _live()
    assert not live.size_changed((800, 600))
    assert redraw.calls == []


def test_every_new_size_during_the_drag_redraws_the_snapshot():
    live, redraw = _live()
    live.begin()
    assert live.size_changed((800, 600))
    assert live.size_changed((820, 600))
    assert redraw.calls == [("frame", (800, 600)), ("frame", (820, 600))]
    assert live.redraws == 2


def test_the_same_size_twice_is_drawn_once():
    # WM_SIZE and WM_WINDOWPOSCHANGED both report one change.
    live, redraw = _live()
    live.begin()
    live.size_changed((800, 600))
    assert not live.size_changed((800, 600))
    assert len(redraw.calls) == 1


def test_the_snapshot_is_taken_once_when_the_drag_begins():
    taken = []
    live, redraw = _live(snapshot=lambda: taken.append(1) or "frame")
    live.begin()
    live.size_changed((800, 600))
    live.size_changed((900, 600))
    assert taken == [1]


def test_end_stops_the_redraws_and_drops_the_snapshot():
    live, redraw = _live()
    live.begin()
    live.end()
    assert not live.size_changed((800, 600))
    assert live.frame is None and redraw.calls == []


def test_a_new_drag_draws_again_at_a_size_drawn_before():
    live, redraw = _live()
    live.begin()
    live.size_changed((800, 600))
    live.end()
    live.begin()
    assert live.size_changed((800, 600))


def test_a_disabled_window_is_left_to_the_game_loop():
    # Fullscreen: not resizable, so no snapshot and no redraw.
    snapshots = []
    live, redraw = _live(snapshot=lambda: snapshots.append(1) or "frame", enabled=lambda: False)
    live.begin()
    assert not live.in_size_move
    assert not live.size_changed((800, 600))
    assert snapshots == [] and redraw.calls == []


def test_a_failing_snapshot_disables_the_drag_without_raising():
    def broken():
        raise pygame.error("surface lost")

    live, redraw = _live(snapshot=broken)
    live.begin()
    assert not live.in_size_move
    assert not live.size_changed((800, 600))


def test_a_failing_enabled_check_does_not_raise():
    def broken():
        raise RuntimeError("no display")

    live, redraw = _live(enabled=broken)
    live.begin()
    assert not live.in_size_move


def test_a_failing_redraw_is_swallowed_and_tried_again_at_the_next_size():
    redraw = _Recorder(error=pygame.error("window surface is invalid"))
    live, _ = _live(redraw=redraw)
    live.begin()
    assert not live.size_changed((800, 600))
    assert not live.busy                      # the guard is released
    redraw.error = None
    assert live.size_changed((800, 600))      # not recorded as drawn before


def test_a_redraw_that_draws_nothing_is_not_counted():
    live, _ = _live(redraw=_Recorder(result=False))
    live.begin()
    assert not live.size_changed((800, 600))
    assert live.redraws == 0 and live.last_size is None


def test_a_size_change_during_a_redraw_does_not_reenter():
    inner = []

    def redraw(frame, size):
        inner.append(live.size_changed((size[0] + 10, size[1])))   # e.g. flip pumping a message
        return True

    live = LiveResize(lambda: "frame", redraw)
    live.begin()
    assert live.size_changed((800, 600))
    assert inner == [False]


@pytest.mark.parametrize("size", [(0, 600), (800, 0), None, ("a", "b")])
def test_an_unusable_size_is_ignored(size):
    live, redraw = _live()
    live.begin()
    assert not live.size_changed(size)
    assert redraw.calls == []


# --- the Win32 window-procedure hook -------------------------------------------

@pytest.mark.skipif(sys.platform != "win32", reason="Windows window procedures")
def test_the_win32_hook_forwards_size_move_messages_and_uninstalls():
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateWindowExW.argtypes = (wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                       wintypes.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                       wintypes.HINSTANCE, wintypes.LPVOID)
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.SendMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.DestroyWindow.argtypes = (wintypes.HWND,)
    user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetWindowLongPtrW.restype = ctypes.c_void_p
    hwnd = user32.CreateWindowExW(0, "STATIC", "live resize test", 0, 0, 0, 10, 10,
                                  None, None, None, None)
    assert hwnd
    original = user32.GetWindowLongPtrW(hwnd, live_resize.GWLP_WNDPROC)
    redraw = _Recorder()
    live = LiveResize(lambda: "frame", redraw)
    sizes = iter([(640, 360), (700, 360)])
    try:
        hook = live_resize.Win32SizeMoveHook(hwnd, live, lambda: next(sizes))
        user32.SendMessageW(hwnd, live_resize.WM_ENTERSIZEMOVE, 0, 0)
        assert live.in_size_move
        user32.SendMessageW(hwnd, live_resize.WM_SIZE, 0, 0)
        user32.SendMessageW(hwnd, live_resize.WM_SIZE, 0, 0)
        user32.SendMessageW(hwnd, live_resize.WM_EXITSIZEMOVE, 0, 0)
        assert not live.in_size_move
        assert redraw.calls == [("frame", (640, 360)), ("frame", (700, 360))]
        assert hook.uninstall()
        assert user32.GetWindowLongPtrW(hwnd, live_resize.GWLP_WNDPROC) == original
    finally:
        user32.DestroyWindow(hwnd)
