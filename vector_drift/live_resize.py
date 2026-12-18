"""Redraw the window while Windows drags its edge (live resize).

Dragging a window edge on Windows runs the system's own size-move loop
inside the message dispatch: ``pygame.event.get()`` does not return until the
mouse is released, so the game loop cannot redraw and the new part of the
window stays black.  The window procedure is still called during that loop,
so a small hook on it redraws the last frame, scaled and letterboxed into the
new size, every time the size changes.

The hook only redraws what is already there: a copy of the canvas taken when
the drag began.  It never touches the game (no update, no input, no layout of
the real canvas); the game loop re-lays the canvas out from the queued resize
events as soon as the drag ends.

The logic (when to redraw, the re-entry guard, never raising) lives in
``LiveResize`` and ``draw_frame``; ``Win32SizeMoveHook`` only forwards the
window messages to it and is the one part that needs a real window.
"""

import logging
import sys

log = logging.getLogger(__name__)

# Window messages (winuser.h).
WM_SIZE = 0x0005
WM_WINDOWPOSCHANGED = 0x0047
WM_ENTERSIZEMOVE = 0x0231
WM_EXITSIZEMOVE = 0x0232
GWLP_WNDPROC = -4


def fit_rect(window_size, canvas_size):
    """(x, y, w, h): ``canvas_size`` scaled to fit ``window_size``, centred.

    The same letterbox the game uses (GameDisplay.resize).  None for a window
    with no area (minimized) or an empty canvas.
    """
    width, height = window_size
    cw, ch = canvas_size
    if width <= 0 or height <= 0 or cw <= 0 or ch <= 0:
        return None
    factor = min(width / cw, height / ch)
    w, h = max(1, round(cw * factor)), max(1, round(ch * factor))
    return (width - w) // 2, (height - h) // 2, w, h


def draw_frame(display, frame, background):
    """Paint ``frame`` letterboxed on ``display``; True when something was drawn."""
    import pygame

    from .surface_scale import smoothscale_into

    rect = fit_rect(display.get_size(), frame.get_size())
    if rect is None:
        return False
    target = pygame.Rect(rect)
    display.fill(background)
    if target.size == frame.get_size():
        display.blit(frame, target)
    else:
        scaled = frame if frame.get_bitsize() in (24, 32) else frame.convert(display)
        smoothscale_into(scaled, display.subsurface(target))
    return True


class LiveResize:
    """When to redraw during a size-move loop, without ever raising.

    ``snapshot()`` returns a copy of the last frame (called once, when the
    drag begins), ``redraw(frame, window_size)`` paints it and flips the
    window, and ``enabled()`` says whether live resizing applies right now
    (a resizable window).  All three come from the caller, so this class can
    be tested without a window.
    """

    def __init__(self, snapshot, redraw, enabled=lambda: True):
        self._snapshot = snapshot
        self._redraw = redraw
        self._enabled = enabled
        self.frame = None           # the copy taken when the drag began
        self.in_size_move = False
        self.busy = False           # a redraw is running (re-entry guard)
        self.last_size = None       # the window size drawn last
        self.redraws = 0

    def begin(self):
        """WM_ENTERSIZEMOVE: a drag (move or resize) starts."""
        self.in_size_move = False
        self.frame = None
        self.last_size = None
        try:
            if not self._enabled():
                return
            self.frame = self._snapshot()
        except Exception:           # noqa: BLE001 - a hook must never raise
            log.debug("live resize: no snapshot", exc_info=True)
            self.frame = None
        self.in_size_move = self.frame is not None

    def end(self):
        """WM_EXITSIZEMOVE: the game loop takes over again."""
        self.in_size_move = False
        self.frame = None
        self.last_size = None

    def size_changed(self, window_size):
        """The window has a new size; True when the frame was redrawn."""
        if not self.in_size_move or self.busy or self.frame is None:
            return False
        try:
            size = (int(window_size[0]), int(window_size[1]))
        except Exception:           # noqa: BLE001
            return False
        if size == self.last_size or size[0] <= 0 or size[1] <= 0:
            return False
        self.busy = True
        try:
            drawn = bool(self._redraw(self.frame, size))
        except Exception:           # noqa: BLE001 - a hook must never raise
            log.debug("live resize: redraw failed", exc_info=True)
            drawn = False
        finally:
            self.busy = False
        if drawn:
            self.last_size = size
            self.redraws += 1
        return drawn


class Win32SizeMoveHook:
    """Subclass a window's procedure to feed a LiveResize (Windows only).

    The original procedure always runs first and its result is always
    returned: SDL (and pygame's own resize watch) see the message exactly as
    before, and the redraw happens after pygame has the new window surface.
    """

    def __init__(self, hwnd, live, window_size):
        import ctypes
        from ctypes import wintypes

        self.hwnd = hwnd
        self.live = live
        self._window_size = window_size
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        lresult = ctypes.c_ssize_t
        self._proc_type = ctypes.WINFUNCTYPE(lresult, wintypes.HWND, wintypes.UINT,
                                             wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_void_p)
        user32.SetWindowLongPtrW.restype = ctypes.c_void_p
        user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
        user32.GetWindowLongPtrW.restype = ctypes.c_void_p
        user32.CallWindowProcW.argtypes = (ctypes.c_void_p, wintypes.HWND, wintypes.UINT,
                                           wintypes.WPARAM, wintypes.LPARAM)
        user32.CallWindowProcW.restype = lresult
        self._user32 = user32
        # Kept on the instance: a collected callback would be a dangling
        # function pointer inside the window.
        self._proc = self._proc_type(self._wndproc)
        self._proc_address = ctypes.cast(self._proc, ctypes.c_void_p).value
        ctypes.set_last_error(0)
        old = user32.SetWindowLongPtrW(hwnd, GWLP_WNDPROC, self._proc_address)
        if not old:
            raise OSError(ctypes.get_last_error(), "SetWindowLongPtrW failed")
        self._old = old
        self.installed = True

    def _wndproc(self, hwnd, msg, wparam, lparam):
        result = self._user32.CallWindowProcW(self._old, hwnd, msg, wparam, lparam)
        try:
            if msg == WM_ENTERSIZEMOVE:
                self.live.begin()
            elif msg == WM_EXITSIZEMOVE:
                self.live.end()
            elif msg in (WM_SIZE, WM_WINDOWPOSCHANGED) and self.live.in_size_move:
                size = self._window_size()
                if size is not None:
                    self.live.size_changed(size)
        except Exception:           # noqa: BLE001 - never let an error out of a window procedure
            pass
        return result

    def uninstall(self):
        """Give the window its own procedure back; True when it was restored.

        When something else subclassed the window after us, our procedure
        stays in its chain: the hook then stays alive (kept by the caller)
        and only stops redrawing.
        """
        self.live.end()
        if not self.installed:
            return True
        try:
            current = self._user32.GetWindowLongPtrW(self.hwnd, GWLP_WNDPROC)
            if current != self._proc_address:
                return False
            self._user32.SetWindowLongPtrW(self.hwnd, GWLP_WNDPROC, self._old)
        except Exception:           # noqa: BLE001
            return False
        self.installed = False
        return True


def client_size(hwnd):
    """(width, height) of a window's client area, or None."""
    import ctypes
    from ctypes import wintypes

    rect = wintypes.RECT()
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.right - rect.left, rect.bottom - rect.top


def supported():
    """Live resize hooks exist on Windows only."""
    return sys.platform == "win32"
