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
            display = set_mode(pygame, (config.WINDOW_W, config.WINDOW_H))
            return display, display, (0, 0)
        display = set_mode(pygame, (dw, dh), pygame.NOFRAME)
        w, h = min(config.WINDOW_W, dw), min(config.WINDOW_H, dh)
        offset = ((dw - w) // 2, (dh - h) // 2)
        display.fill(config.BG)
        return display, display.subsurface((*offset, w, h)), offset
    display = set_mode(pygame, (config.WINDOW_W, config.WINDOW_H))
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
        from vector_drift import config

        canvas_size = config.WINDOW_W, config.WINDOW_H
        if mode == "auto" and size == 100:
            display, canvas, offset = open_display()
            if canvas.get_size() == canvas_size:
                self._attach(display, canvas, canvas, offset)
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
        display = set_mode(pygame, bounds if fullscreen else target_size, pygame.NOFRAME if fullscreen else 0)
        rect = pygame.Rect((0, 0), target_size)
        rect.center = display.get_rect().center
        target = display.subsurface(rect)
        canvas = target if target_size == canvas_size else pygame.Surface(canvas_size).convert(display)
        self._attach(display, canvas, target, rect.topleft)

    def _attach(self, display, canvas, target, offset):
        self.display, self.canvas, self.target, self.offset = display, canvas, target, offset
        self.margins = margin_rects(display, target, offset)
        self.input_scale = canvas.get_width() / target.get_width(), canvas.get_height() / target.get_height()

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

        for rect in self.margins:
            self.display.fill(config.BG, rect)
        if self.canvas is not self.target:
            pygame.transform.smoothscale(self.canvas, self.target.get_size(), self.target)
        pygame.display.flip()


def run_loop(manager, game_display, clock, fps):
    """Run frames until the game quits.

    A QUIT event already quit the scene (SceneManager.quit runs save_progress
    and the scene's on_exit), so the rest of that frame must not touch the
    scene again: an error there would run the whole quit path a second time.
    """
    import pygame
    from vector_drift.desktop import disable_ime

    while manager.running:
        try:
            dt = clock.tick(fps) / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.WINDOWFOCUSGAINED:
                    disable_ime()          # keep the IME detached after alt-tab
                manager.handle_event(game_display.event(event))
                if not manager.running:
                    break
            if not manager.running:
                break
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
    except RuntimeError as exc:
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

    def apply_display(mode, size):
        try:
            game_display.apply(mode, size)
        except RuntimeError:
            log.warning("could not change the display mode", exc_info=True)
            return False
        manager.screen = game_display.canvas
        disable_ime()
        return True

    manager.apply_display = apply_display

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
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
