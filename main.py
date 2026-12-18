"""Vector Drift - entry point.  Run:  python main.py"""

import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)


def set_mode(pygame, size, flags=0):
    """pygame.display.set_mode with a readable error message."""
    try:
        return pygame.display.set_mode(size, flags)
    except pygame.error as exc:
        raise RuntimeError(
            f"Vector Drift cannot open a {size[0]}x{size[1]} window: {exc}") from exc


# The last Window handed out by display_window(), kept alive on purpose:
# pygame 2.6's Window.from_display_module() stores a borrowed pointer to the
# Window object in the SDL window, and pygame.event.get() reads it back for
# every real window event. Freeing the object left that pointer dangling, and
# the next window event (e.g. after switching to fullscreen) crashed with an
# access violation. Each call stores the new object in the window, so keeping
# the latest one is enough.
_display_window_ref = None


def display_window():
    """The SDL window behind the display, or None (no window, old pygame)."""
    global _display_window_ref
    import warnings

    import pygame
    window_class = getattr(pygame, "Window", None)
    if window_class is None:
        try:
            from pygame._sdl2.video import Window as window_class
        except (ImportError, AttributeError):
            return None
    try:
        with warnings.catch_warnings():
            # pygame-ce deprecates mixing the display module and Window;
            # reading the window is the only cross-platform way to place it.
            warnings.simplefilter("ignore", DeprecationWarning)
            window = window_class.from_display_module()
    except (pygame.error, RuntimeError, AttributeError):
        # RuntimeError: pygame._sdl2.sdl2.error, raised by a video driver
        # without window support (the dummy driver of the official package).
        return None
    _display_window_ref = window
    return window


def _window_op(window, operation):
    """Run one Window operation, ignoring a driver that cannot do it.

    ``pygame._sdl2.sdl2.error`` is a ``RuntimeError``: the dummy video
    driver (tests, a headless machine) refuses window moves, and a window
    that cannot be placed must never stop the game.
    """
    try:
        operation()
    except (RuntimeError, AttributeError):
        pass


def fullscreen_set_mode(pygame, size):
    """set_mode for the borderless fullscreen window.

    An existing window is restored from the maximized/minimized state and
    pinned to the top-left corner: a maximized window is clamped to the work
    area and keeps its old position, which left the game smaller than the
    screen and cut off at the top.
    """
    window = display_window()
    if window is not None:
        _window_op(window, window.restore)
    display = set_mode(pygame, size, pygame.NOFRAME)
    if window is not None:
        _window_op(window, lambda: setattr(window, "position", (0, 0)))
    return display


def open_display():
    """Return (display, canvas, offset). The game draws on `canvas`, a
    WINDOW_W x WINDOW_H area centered on the display."""
    import pygame
    from vector_drift import config
    if config.FULLSCREEN:
        # A borderless window covering the desktop, not SDL's exclusive
        # fullscreen: the exclusive window gets special focus handling that
        # kept the Win+Shift+S snipping overlay from capturing the game.
        os.environ.setdefault("SDL_VIDEO_WINDOW_POS", "0,0")
        # config.SCREEN_SIZE is the only source of truth: the window and the
        # canvas are built from the same numbers, so the canvas can never be
        # bigger than the window (which would cut the game off).
        dw, dh = config.SCREEN_SIZE
        if not dw or not dh:
            # No desktop size (no video driver): fall back to a plain window.
            display = set_mode(pygame, (config.WINDOW_W, config.WINDOW_H), pygame.RESIZABLE)
            return display, display, (0, 0)
        display = fullscreen_set_mode(pygame, (dw, dh))
        # The OS may refuse the requested size (an ordinary window cannot
        # cover the taskbar): fit the canvas into what was really opened.
        dw, dh = display.get_size()
        w, h = min(config.WINDOW_W, dw), min(config.WINDOW_H, dh)
        offset = ((dw - w) // 2, (dh - h) // 2)
        display.fill(config.BG)
        return display, display.subsurface((*offset, w, h)), offset
    # A normal window: the user can drag, resize, minimize and maximize it.
    display = set_mode(pygame, (config.WINDOW_W, config.WINDOW_H), pygame.RESIZABLE)
    return display, display, (0, 0)


def margin_rects(display, canvas, offset):
    """The display areas outside the canvas (letterbox strips)."""
    dw, dh = display.get_size()
    cw, ch = canvas.get_size()
    ox, oy = offset
    rects = [(0, 0, dw, oy), (0, oy + ch, dw, dh - oy - ch), (0, oy, ox, ch), (ox + cw, oy, dw - ox - cw, ch)]
    return [r for r in rects if r[2] > 0 and r[3] > 0]


def to_canvas(event, offset):
    """Shift mouse positions from display to canvas coordinates."""
    import pygame
    MOUSE_EVENTS = (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)
    if offset == (0, 0) or event.type not in MOUSE_EVENTS:
        return event
    data = dict(event.dict)
    data["pos"] = (event.pos[0] - offset[0], event.pos[1] - offset[1])
    return pygame.event.Event(event.type, data)


class GameDisplay:
    """Keep the game canvas and mouse coordinates stable across display changes."""

    def __init__(self, mode, size):
        self.apply(mode, size)

    def apply(self, mode, size):
        import pygame

        try:
            self._apply(mode, size)
        except (RuntimeError, ValueError):
            # The display may already have changed before the layout failed
            # (set_mode succeeded, the rect did not fit): rebuild a drawable
            # target from the current display so the next frame cannot touch
            # a dangling surface, then report the failure.
            display = pygame.display.get_surface()
            if display is not None and hasattr(self, "target"):
                try:
                    self.resize()
                except (RuntimeError, ValueError):
                    pass
            raise

    def _apply(self, mode, size):
        import pygame
        from vector_drift import config

        canvas_size = config.WINDOW_W, config.WINDOW_H
        if mode == "auto" and size == 100:
            display, canvas, offset = open_display()
            if canvas.get_size() == canvas_size:
                fullscreen = bool(config.FULLSCREEN and all(config.SCREEN_SIZE))
                if not fullscreen:
                    self._place_window(display)
                self._attach(display, canvas, canvas, offset, resizable=not fullscreen)
                self.fullscreen = fullscreen
                return

        dw, dh = config.SCREEN_SIZE
        fullscreen = mode == "fullscreen" or (mode == "auto" and config.FULLSCREEN)
        fullscreen = fullscreen and bool(dw and dh)
        if fullscreen:
            os.environ.setdefault("SDL_VIDEO_WINDOW_POS", "0,0")
            bounds = dw, dh
        elif dw and dh:
            bounds = int(dw * 0.95), int(dh * 0.90)
        else:
            bounds = canvas_size
        factor = min(1.0, bounds[0] / canvas_size[0], bounds[1] / canvas_size[1]) * size / 100
        target_size = tuple(max(1, round(axis * factor)) for axis in canvas_size)
        if fullscreen:
            display = fullscreen_set_mode(pygame, bounds)
        else:
            display = set_mode(pygame, target_size, pygame.RESIZABLE)
            self._place_window(display)
        # The OS may clamp the window (a maximized window cannot grow past the
        # work area), so the target is fitted to what was really opened.
        win_w, win_h = display.get_size()
        factor = min(factor, win_w / canvas_size[0], win_h / canvas_size[1])
        target_size = tuple(max(1, round(axis * factor)) for axis in canvas_size)
        rect = pygame.Rect((0, 0), target_size)
        rect.center = display.get_rect().center
        target = display.subsurface(rect)
        canvas = target if target_size == canvas_size else pygame.Surface(canvas_size).convert(display)
        self._attach(display, canvas, target, rect.topleft, resizable=not fullscreen)
        self.fullscreen = fullscreen

    def _place_window(self, display):
        """Center the window after leaving fullscreen.

        The window is still at the fullscreen position (the top-left corner),
        where the title bar would sit above the screen and could not be
        grabbed.  Nothing happens when it was not fullscreen: the player's own
        window position is kept.
        """
        if not getattr(self, "fullscreen", False):
            return
        window = display_window()
        if window is None:
            return
        from vector_drift import config

        dw, dh = config.SCREEN_SIZE
        w, h = display.get_size()
        # Window.position is the client-area origin, so leave room for the
        # title bar above it (it scales with the display DPI).
        caption = round(40 * max(1.0, config.UI_SCALE))
        position = (max(0, (dw - w) // 2) if dw else caption,
                    max(caption, (dh - h) // 2) if dh else caption)
        _window_op(window, lambda: setattr(window, "position", position))

    def _attach(self, display, canvas, target, offset, resizable=False):
        self.display, self.canvas, self.target, self.offset = display, canvas, target, offset
        self.resizable = resizable
        self.window_size = display.get_size()
        self.margins = margin_rects(display, target, offset)
        self.input_scale = canvas.get_width() / target.get_width(), canvas.get_height() / target.get_height()

    def resize(self):
        """Fit the canvas to the current window size (the window is resizable).

        The window itself is the source of truth, not the event payload: a
        queued resize event can be older than the real window.  The game
        keeps drawing on the fixed WINDOW_W x WINDOW_H canvas; only the
        centered target area, the letterbox margins and the mouse mapping
        change.  Returns True when the canvas had to be detached from the
        display (the caller should then refresh any saved reference to it).
        """
        import pygame
        from vector_drift import config

        display = pygame.display.get_surface()
        if display is None:
            return False
        width, height = display.get_size()
        if width <= 0 or height <= 0:      # minimized: nothing to lay out
            return False
        canvas_size = config.WINDOW_W, config.WINDOW_H
        factor = min(width / canvas_size[0], height / canvas_size[1])
        target_size = tuple(max(1, round(axis * factor)) for axis in canvas_size)
        rect = pygame.Rect((0, 0), target_size)
        rect.center = display.get_rect().center
        # Always rebuild the target: the display's backing surface can be
        # swapped on a resize (even one that ends at the same size), which
        # would leave an older subsurface dangling.
        target = display.subsurface(rect)
        # The display itself (and a subsurface of it) changes size with the
        # window; keep a standalone canvas of the game's own size instead.
        detached = self.canvas is self.display or self.canvas.get_parent() is not None
        if detached:
            canvas = pygame.Surface(canvas_size).convert(display)
        else:
            canvas = self.canvas
        self._attach(display, canvas, target, rect.topleft, resizable=self.resizable)
        return detached

    def sync(self):
        """Re-lay out when the display changed without a handled event.

        A DPI or monitor change can resize the window while it is not
        resizable (fullscreen), where size events are ignored; the target
        would otherwise go stale.  Returns True when the canvas changed.
        """
        import pygame

        display = pygame.display.get_surface()
        if display is None or display.get_size() == self.window_size:
            return False
        return self.resize()

    def point(self, pos):
        x, y = pos
        ox, oy = self.offset
        sx, sy = self.input_scale
        return int((x - ox) * sx), int((y - oy) * sy)

    def event(self, event):
        import pygame

        if self.canvas is self.target:
            return to_canvas(event, self.offset)
        if event.type not in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            return event
        sx, sy = self.input_scale
        data = dict(event.dict)
        data["pos"] = self.point(event.pos)
        if "rel" in data:
            dx, dy = data["rel"]
            data["rel"] = (round(dx * sx), round(dy * sy))
        return pygame.event.Event(event.type, data)

    def present(self):
        import pygame
        from vector_drift import config
        from vector_drift.surface_scale import smoothscale_into

        for rect in self.margins:
            self.display.fill(config.BG, rect)
        if self.canvas is not self.target:
            if self.target.get_size() == self.canvas.get_size():
                self.target.blit(self.canvas, (0, 0))
            else:
                # The target is a subsurface of the window: see surface_scale.
                smoothscale_into(self.canvas, self.target)
        pygame.display.flip()


class LiveResizeLink:
    """Keep the live-resize window hook (vector_drift.live_resize) in step with the display.

    Windows only, and only for the resizable window: fullscreen, other
    platforms and any failure leave the game exactly as without it.  Call
    ``sync()`` after the display opens and after every display change, and
    ``close()`` before pygame quits.
    """

    def __init__(self, game_display):
        self.game_display = game_display
        self.hook = None
        self._retired = []          # hooks that could not be removed: kept alive

    def sync(self):
        try:
            self._sync()
        except Exception:           # noqa: BLE001 - live resizing is optional
            log.debug("live resize unavailable", exc_info=True)
            self._drop()

    def _sync(self):
        import pygame
        from vector_drift import live_resize

        if not live_resize.supported() or not getattr(self.game_display, "resizable", False):
            self._drop()
            return
        hwnd = pygame.display.get_wm_info().get("window")
        if not hwnd:
            self._drop()
            return
        if self.hook is not None and self.hook.installed and self.hook.hwnd == hwnd:
            return
        self._drop()
        live = live_resize.LiveResize(self._snapshot, self._redraw,
                                      enabled=lambda: getattr(self.game_display, "resizable", False))
        self.hook = live_resize.Win32SizeMoveHook(hwnd, live, lambda: live_resize.client_size(hwnd))

    def _snapshot(self):
        return self.game_display.canvas.copy()

    def _redraw(self, frame, size):
        import pygame
        from vector_drift import config
        from vector_drift.live_resize import draw_frame

        display = pygame.display.get_surface()
        # pygame swaps in the new window surface from its own resize watch;
        # a surface of another size means it has not yet, so wait.
        if display is None or display.get_size() != tuple(size):
            return False
        if not draw_frame(display, frame, config.BG):
            return False
        pygame.display.flip()
        return True

    def _drop(self):
        hook, self.hook = self.hook, None
        if hook is not None and not hook.uninstall():
            self._retired.append(hook)

    def close(self):
        self._drop()


def run_loop(manager, game_display, clock, fps):
    """Run frames until the game quits.

    A QUIT event already quit the scene (SceneManager.quit runs save_progress
    and the scene's on_exit), so the rest of that frame must not touch the
    scene again: an error there would run the whole quit path a second time.
    """
    import pygame
    from vector_drift.desktop import disable_ime

    # A resizable window reports its new size as a legacy VIDEORESIZE event
    # and as WINDOWSIZECHANGED; either one re-lays the canvas out.
    resize_events = {pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED}

    while manager.running:
        try:
            dt = clock.tick(fps) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.WINDOWFOCUSGAINED:
                    disable_ime()          # keep the IME detached after alt-tab
                if getattr(game_display, "resizable", False) and event.type in resize_events:
                    try:
                        if game_display.resize():
                            manager.screen = game_display.canvas
                    except (RuntimeError, ValueError):
                        # Keep the current layout: a window that cannot be
                        # resized must not end the game.
                        log.warning("could not resize the window", exc_info=True)
                    continue
                manager.handle_event(game_display.event(event))
                if not manager.running:
                    break
            if not manager.running:
                break
            # A size change that came without an event (e.g. a DPI change in
            # fullscreen) must not leave the target stale before drawing.
            sync = getattr(game_display, "sync", None)
            if sync is not None:
                try:
                    if sync():
                        manager.screen = game_display.canvas
                except (RuntimeError, ValueError):
                    log.warning("could not sync the display", exc_info=True)
            manager.update(dt)
            manager.draw(game_display.canvas)
            game_display.present()
        except Exception:
            # A scene bug must not kill the game: log it and quit cleanly
            # (save_progress runs as part of the quit path).
            log.exception("game loop stopped by an unexpected error")
            try:
                manager.quit()
            except Exception:
                pass
            break


def _sync_live_resize(manager):
    """Turn the live-resize hook on or off for the display just applied."""
    link = getattr(manager, "live_resize", None)
    if link is not None:
        link.sync()                 # on for the resizable window only


def apply_display(game_display, manager, mode, size):
    """Change the display from the Settings screen; never ends the game."""
    try:
        game_display.apply(mode, size)
    except (RuntimeError, ValueError):
        # A display that cannot be changed (e.g. clamped by the OS) must not
        # end the game.  The failed apply may still have replaced the canvas
        # while repairing the layout, so refresh the screen too.
        log.warning("could not change the display mode", exc_info=True)
        manager.screen = game_display.canvas
        _sync_live_resize(manager)
        return False
    manager.screen = game_display.canvas
    _sync_live_resize(manager)
    from vector_drift.desktop import disable_ime
    disable_ime()
    return True


def make_play_log(preferences):
    """The local play log in ~/.vector_drift, written while the preference is on."""
    from vector_drift.account.persistence import default_dir
    from vector_drift.play_log import PlayLog

    try:
        folder = default_dir()
    except OSError:
        folder = Path.home() / ".vector_drift"      # PlayLog retries, and never fails the game
    return PlayLog(folder / "play_log.jsonl", enabled=lambda: preferences.play_log)


def main():
    import pygame
    from vector_drift import config
    from vector_drift.audio import SoundBank
    from vector_drift.desktop import disable_ime
    from vector_drift.preferences import GamePreferences
    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.menu import MenuScene
    pygame.mixer.pre_init(44100, -16, 2, 512)
    pygame.init()
    if pygame.mixer.get_init() is None:
        try:
            pygame.mixer.init()
        except pygame.error:
            pass

    preferences = GamePreferences(Path.home() / ".vector_drift" / "game_settings.json")
    try:
        game_display = GameDisplay(preferences.display_mode, preferences.display_size)
    except (RuntimeError, ValueError) as exc:
        # A window that cannot be opened is a setup problem, not a crash:
        # explain it instead of dumping a traceback on the player.
        print(f"[ERROR] {exc}", file=sys.stderr)
        print("[ERROR] Try VECTOR_DRIFT_WINDOWED=1, or a smaller "
              "VECTOR_DRIFT_SCALE, and start the game again.", file=sys.stderr)
        return 1
    pygame.display.set_caption(config.TITLE)
    pygame.key.set_repeat(400, 35)
    disable_ime()
    clock = pygame.time.Clock()

    audio = SoundBank()
    audio.apply_preferences(preferences)

    try:
        from vector_drift.account import AccountManager
        account_manager = AccountManager()
    except Exception:  # noqa: BLE001 - the account subsystem is optional
        # Missing cloud packages must not stop the game: run as a guest.
        log.warning("account subsystem unavailable; running in guest mode", exc_info=True)
        account_manager = None
    manager = SceneManager(audio, account_manager=account_manager, preferences=preferences,
                           play_log=make_play_log(preferences))
    manager.log("app_start")
    manager.screen = game_display.canvas
    manager.map_display_point = game_display.point

    from functools import partial
    manager.apply_display = partial(apply_display, game_display, manager)
    # Redraw while a window edge is dragged (Windows, resizable window only).
    manager.live_resize = LiveResizeLink(game_display)
    manager.live_resize.sync()

    try:
        from vector_drift.account.integration import load_guest_profile_into_session
        load_guest_profile_into_session(manager.session)
    except Exception:
        pass

    if account_manager is not None and account_manager.is_configured():
        def _on_restored(_user):
            profile = account_manager.profile
            if profile is not None and account_manager.current_user is not None:
                from vector_drift.account.integration import (
                    apply_best_profile,
                    save_guest_profile,
                    save_progress,
                )
                # 先將目前未登入賺的進度寫入本地，避免登入後被雲端舊資料覆蓋。
                try:
                    save_guest_profile(manager.session)
                except Exception:
                    pass
                chosen = apply_best_profile(
                    manager.session, profile,
                    account_manager.current_user.id,
                    account_manager.current_user.email,
                )
                if chosen is profile:
                    # 雲端較新：把套用後的進度寫回本地，否則下次以訪客身分開啟時
                    # 會讀到舊的本地檔案，靜默回退到登入前的進度。
                    try:
                        save_guest_profile(manager.session)
                    except Exception:
                        pass
                # 本地較新且雲端已有資料時，把本地推回雲端，讓兩端收斂。
                if chosen is not None and chosen is not profile and profile is not None:
                    save_progress(account_manager, manager.session)

        account_manager.restore_session_async(on_success=_on_restored, on_error=lambda _e: None)

    manager.switch(MenuScene(manager))
    run_loop(manager, game_display, clock, config.FPS)
    manager.live_resize.close()
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
