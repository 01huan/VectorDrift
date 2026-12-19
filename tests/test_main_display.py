"""The display helpers in main.py."""

import json
from pathlib import Path

import pygame
import pytest

import main
from vector_drift import config


@pytest.fixture(autouse=True)
def _display():
    """pygame with a display, so set_mode() really opens a surface."""
    pygame.display.init()
    yield


def test_open_display_uses_the_measured_screen(monkeypatch):
    # config.SCREEN_SIZE is the only source of truth: the window and the
    # canvas are built from the same numbers.
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1920)
    monkeypatch.setattr(config, "WINDOW_H", 1080)

    display, canvas, offset = main.open_display()

    assert display.get_size() == (1920, 1080)
    assert canvas.get_size() == (1920, 1080)
    assert offset == (0, 0)


def test_open_display_letterboxes_other_aspect_ratios(monkeypatch):
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (2560, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    display, canvas, offset = main.open_display()

    assert canvas.get_size() == (1280, 720)
    assert offset == (640, 180)
    assert main.margin_rects(display, canvas, offset)      # strips on both sides


def test_the_canvas_never_leaves_the_window(monkeypatch):
    # A canvas bigger than the window would cut the game off instead of
    # scaling it down - the screen size and the layout must agree.
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 2560)
    monkeypatch.setattr(config, "WINDOW_H", 1440)

    display, canvas, offset = main.open_display()

    assert canvas.get_size() == (1920, 1080)
    assert canvas.get_width() <= display.get_width()
    assert canvas.get_height() <= display.get_height()


def test_a_window_that_cannot_be_placed_does_not_stop_the_display(monkeypatch):
    # The dummy driver of the official pygame package refuses window moves
    # (pygame._sdl2.sdl2.error, a RuntimeError): opening the display must
    # still succeed, exactly as it did before the placement code existed.
    from pygame._sdl2 import sdl2

    class _StubbornWindow:
        def restore(self):
            raise sdl2.error("window operations are not supported")

        @property
        def position(self):
            return (0, 0)

        @position.setter
        def position(self, value):
            raise sdl2.error("window operations are not supported")

    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    monkeypatch.setattr(main, "display_window", lambda: _StubbornWindow())

    display, canvas, offset = main.open_display()

    assert display.get_size() == (1920, 1080)
    assert canvas.get_size() == (1280, 720)
    assert offset == (320, 180)


def test_display_window_is_none_when_the_backend_refuses(monkeypatch):
    # from_display_module() itself may raise on a driver without window
    # support; reading the window is optional, so that is None, not a crash.
    from pygame._sdl2 import sdl2

    class _Refusing:
        @classmethod
        def from_display_module(cls):
            raise sdl2.error("no window support")

    monkeypatch.setattr(pygame, "Window", _Refusing, raising=False)
    import pygame._sdl2.video as sdl2_video
    monkeypatch.setattr(sdl2_video, "Window", _Refusing, raising=False)

    assert main.display_window() is None


def test_open_display_falls_back_to_a_window_without_a_screen(monkeypatch):
    # No desktop size (no video driver): the game still opens a window
    # instead of crashing on the fullscreen path.
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (None, None))

    display, canvas, offset = main.open_display()

    assert offset == (0, 0)
    assert display.get_size() == (config.WINDOW_W, config.WINDOW_H)
    assert canvas.get_size() == (config.WINDOW_W, config.WINDOW_H)


def test_open_display_reports_a_window_that_cannot_be_opened(monkeypatch):
    def _no_display(size, flags=0):
        raise pygame.error("No available video device")

    monkeypatch.setattr(pygame.display, "set_mode", _no_display)

    with pytest.raises(RuntimeError, match="cannot open"):
        main.open_display()


def test_main_explains_a_window_that_cannot_be_opened(monkeypatch, capsys):
    # A window that cannot be opened is a setup problem: the player gets a
    # readable message instead of a traceback. GameDisplay is what main()
    # builds, so it is the one patched: patching open_display instead only
    # worked when the saved preferences happened to use the auto/100 path,
    # and otherwise the test fell into the real game loop.
    def _no_display(mode, size):
        raise RuntimeError("Vector Drift cannot open a 1920x1080 window: nope")

    monkeypatch.setattr(main, "GameDisplay", _no_display)

    assert main.main() == 1
    err = capsys.readouterr().err
    assert "cannot open" in err
    assert "VECTOR_DRIFT_WINDOWED" in err


def test_main_reads_its_settings_from_a_test_home(tmp_path, monkeypatch):
    # main.main() reads ~/.vector_drift/game_settings.json and writes the play
    # log next to it: under pytest that folder must never be the real one, or
    # a player's display setting starts the real game loop in a test.
    home = Path.home()
    assert home == tmp_path or tmp_path in home.parents     # checked before anything is written
    (home / ".vector_drift").mkdir(parents=True, exist_ok=True)
    (home / ".vector_drift" / "game_settings.json").write_text(
        json.dumps({"display_mode": "fullscreen", "display_size": 90}), encoding="utf-8")
    seen = []

    def _no_window(mode, size):
        seen.append((mode, size))
        raise RuntimeError("Vector Drift cannot open a window: nope")

    monkeypatch.setattr(main, "GameDisplay", _no_window)

    assert main.main() == 1
    assert seen == [("fullscreen", 90)]
    assert not (home / ".vector_drift" / "play_log.jsonl").exists()


def test_main_explains_a_layout_that_cannot_be_opened(monkeypatch, capsys):
    # The window opened but the layout did not fit: still a readable message,
    # not a crash (the error the real Windows run hit).
    def _no_layout(mode, size):
        raise ValueError("subsurface rectangle outside surface area")

    monkeypatch.setattr(main, "GameDisplay", _no_layout)

    assert main.main() == 1
    err = capsys.readouterr().err
    assert "outside surface area" in err
    assert "VECTOR_DRIFT_WINDOWED" in err


def test_margin_rects_are_the_empty_strips_around_the_canvas(monkeypatch):
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (2560, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    display, canvas, offset = main.open_display()
    rects = main.margin_rects(display, canvas, offset)

    assert rects == [(0, 0, 2560, 180), (0, 900, 2560, 180),
                     (0, 180, 640, 720), (1920, 180, 640, 720)]


def test_game_size_scales_the_frame_and_keeps_mouse_input_aligned(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 75)
    assert output.display.get_size() == (960, 540)
    assert output.canvas.get_size() == (1280, 720)
    output.canvas.fill((10, 20, 30))
    output.present()
    assert output.display.get_at((100, 100))[:3] == pytest.approx((10, 20, 30), abs=2)

    output.apply("fullscreen", 75)
    assert output.display.get_size() == (1920, 1080)
    assert output.target.get_size() == (960, 540)
    pos = output.offset[0] + 480, output.offset[1] + 270
    click = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    assert output.event(click).pos == (640, 360)
    assert output.point(pos) == (640, 360)


def test_windowed_display_is_resizable(monkeypatch):
    monkeypatch.setattr(config, "FULLSCREEN", False)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    calls = []
    real_set_mode = pygame.display.set_mode

    def capture(size, flags=0, *args, **kwargs):
        calls.append((size, flags))
        return real_set_mode(size, flags, *args, **kwargs)

    monkeypatch.setattr(pygame.display, "set_mode", capture)

    main.open_display()

    assert calls and calls[-1][1] & pygame.RESIZABLE


def test_resize_keeps_the_canvas_and_realigns_mouse_input(monkeypatch):
    # The window can be shrunk/maximized: the game keeps its fixed canvas,
    # and only the scaled target area and the mouse mapping change.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 100)
    assert output.canvas is output.target     # 1:1, draws straight into the window

    pygame.display.set_mode((800, 600), pygame.RESIZABLE)
    assert output.resize() is True                # canvas detached from the window
    assert output.canvas is not output.target
    assert output.canvas.get_parent() is None
    assert output.canvas.get_size() == (1280, 720)
    assert output.target.get_size() == (800, 450)
    assert output.offset == (0, 75)

    pos = 400, 75 + 225
    assert output.point(pos) == (640, 360)
    click = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
    assert output.event(click).pos == (640, 360)

    output.canvas.fill((10, 20, 30))
    output.present()
    assert output.display.get_at((400, 300))[:3] == pytest.approx((10, 20, 30), abs=2)
    assert output.display.get_at((0, 0))[:3] == config.BG      # letterbox strip cleared

    # A further resize reuses the detached canvas ...
    canvas = output.canvas
    pygame.display.set_mode((1000, 800), pygame.RESIZABLE)
    assert output.resize() is False
    assert output.canvas is canvas
    assert output.target.get_size() == (1000, 562)
    # ... but always rebuilds the target (the backing surface can be swapped
    # even when the size does not change).
    target = output.target
    output.resize()
    assert output.target is not target

    # The window is the source of truth, not a queued (stale) event size.
    pygame.display.set_mode((900, 700), pygame.RESIZABLE)
    output.resize()
    assert output.target.get_size() == (900, 506)

    # Back at 1:1 the frame is blitted, not scaled.
    pygame.display.set_mode((1280, 720), pygame.RESIZABLE)
    assert output.resize() is False
    assert output.target.get_size() == (1280, 720)
    output.canvas.fill((40, 50, 60))
    output.present()
    assert output.display.get_at((10, 10))[:3] == (40, 50, 60)

    # A minimized window (0x0) is ignored.
    class _ZeroSize:
        def get_size(self):
            return (0, 0)

    monkeypatch.setattr(pygame.display, "get_surface", lambda: _ZeroSize())
    assert output.resize() is False
    assert output.target.get_size() == (1280, 720)


def test_resize_detaches_the_window_canvas_in_auto_mode(monkeypatch):
    # In auto/windowed mode the canvas starts as the display itself.
    monkeypatch.setattr(config, "FULLSCREEN", False)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("auto", 100)
    assert output.canvas is output.display

    pygame.display.set_mode((1024, 768), pygame.RESIZABLE)
    assert output.resize() is True
    assert output.canvas is not output.display
    assert output.canvas.get_size() == (1280, 720)
    assert output.target.get_size() == (1024, 576)
    assert output.offset == (0, 96)


def test_sync_relays_a_display_change_that_came_without_an_event(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 100)
    assert output.sync() is False

    pygame.display.set_mode((700, 500), pygame.RESIZABLE)   # no event delivered
    assert output.sync() is True
    assert output.target.get_size() == (700, 394)
    assert output.offset == (0, 53)
    assert output.sync() is False


def test_apply_fits_the_target_when_the_os_clamps_the_window(monkeypatch):
    # A maximized window cannot grow to the full screen, so set_mode may
    # return a smaller surface than requested; the target must still fit.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    real_set_mode = main.set_mode

    def clamped(pygame_module, size, flags=0):
        return real_set_mode(pygame_module, (size[0], min(size[1], 600)), flags)

    monkeypatch.setattr(main, "set_mode", clamped)

    output = main.GameDisplay("fullscreen", 100)      # asks for 1920x1080

    assert output.display.get_size() == (1920, 600)
    assert output.target.get_height() <= 600
    assert output.target.get_width() <= 1920
    assert output.offset[1] == 0


def test_open_display_fits_a_screen_the_os_clamps(monkeypatch):
    # The taskbar keeps an ordinary borderless window from covering the whole
    # screen: the canvas is fitted into what was really opened.
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1920)
    monkeypatch.setattr(config, "WINDOW_H", 1080)
    real_set_mode = main.set_mode

    def clamped(pygame_module, size, flags=0):
        return real_set_mode(pygame_module, (size[0], min(size[1], 991)), flags)

    monkeypatch.setattr(main, "set_mode", clamped)

    display, canvas, offset = main.open_display()

    assert display.get_size() == (1920, 991)
    assert canvas.get_size() == (1920, 991)
    assert offset == (0, 0)


def test_a_frame_scaled_up_stays_inside_its_letterbox(monkeypatch, generic_smoothscale):
    # macOS arm64 with pygame scales with the GENERIC code path, which wrote
    # a frame scaled up in height between side margins with the wrong row
    # pitch, over the margins: a wide window (or an ultrawide full screen)
    # taller than 720 px on a Mac showed a broken picture.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    output = main.GameDisplay("windowed", 100)
    pygame.display.set_mode((2000, 900), pygame.RESIZABLE)
    output.resize()
    assert output.target.get_size() == (1600, 900)            # scaled up
    assert output.offset == (200, 0)
    output.canvas.fill((200, 10, 10))
    output.present()
    for x in (5, 100, 199, 1801, 1900, 1995):                 # the side margins
        for y in (5, 450, 895):
            assert output.display.get_at((x, y))[:3] == config.BG, (x, y)
    for x, y in ((210, 10), (1000, 450), (1790, 890)):         # the frame
        assert output.display.get_at((x, y))[:3] == pytest.approx((200, 10, 10), abs=3), (x, y)


def test_auto_mode_letterboxes_when_the_os_clamps_the_window(monkeypatch):
    # The fullscreen open is clamped (taskbar): the game falls back to a scaled
    # target instead of being clipped.
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1920)
    monkeypatch.setattr(config, "WINDOW_H", 1080)
    real_set_mode = main.set_mode

    def clamped(pygame_module, size, flags=0):
        return real_set_mode(pygame_module, (size[0], min(size[1], 991)), flags)

    monkeypatch.setattr(main, "set_mode", clamped)

    output = main.GameDisplay("auto", 100)

    assert output.display.get_size() == (1920, 991)
    assert output.canvas.get_size() == (1920, 1080)
    assert output.target.get_size() == (1762, 991)
    assert output.offset == (79, 0)


def test_a_failed_apply_rebuilds_a_drawable_layout(monkeypatch):
    # The display can change before the layout fails, leaving the old target
    # dangling.  A failed apply must still leave a drawable layout behind.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 100)

    def broken_open_display():
        pygame.display.set_mode((640, 480), pygame.RESIZABLE)
        raise ValueError("subsurface rectangle outside surface area")

    monkeypatch.setattr(main, "open_display", broken_open_display)

    with pytest.raises(ValueError):
        output.apply("auto", 100)

    assert output.canvas.get_parent() is None      # detached from the old window
    assert output.target.get_size() == (640, 360)
    assert output.offset == (0, 60)
    output.canvas.fill((1, 2, 3))                  # would crash on a dangling surface
    output.present()


def test_fullscreen_display_is_not_resizable(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 100)
    assert output.resizable
    output.apply("fullscreen", 100)
    assert not output.resizable
    output.apply("windowed", 100)
    assert output.resizable


class _FakeWindow:
    """Records what the display code asks the SDL window to do."""

    def __init__(self):
        self.calls = []
        self._position = None

    def restore(self):
        self.calls.append("restore")

    @property
    def position(self):
        return self._position

    @position.setter
    def position(self, value):
        self._position = value
        self.calls.append(("position", value))


def test_fullscreen_restores_and_pins_the_window(monkeypatch):
    # A maximized window is clamped to the work area and keeps its place;
    # entering fullscreen must first restore it, then pin it to (0, 0).
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    window = _FakeWindow()
    monkeypatch.setattr(main, "display_window", lambda: window)
    real_set_mode = main.set_mode

    def recording_set_mode(pygame_module, size, flags=0):
        window.calls.append("set_mode")
        return real_set_mode(pygame_module, size, flags)

    monkeypatch.setattr(main, "set_mode", recording_set_mode)

    output = main.GameDisplay("fullscreen", 100)

    # restore() must come before set_mode, and the pin after it.
    assert window.calls == ["restore", "set_mode", ("position", (0, 0))]
    assert output.fullscreen


def test_leaving_fullscreen_centers_the_window(monkeypatch):
    # Back in a window, the title bar must not stay above the screen where it
    # cannot be grabbed.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    window = _FakeWindow()
    monkeypatch.setattr(main, "display_window", lambda: window)

    output = main.GameDisplay("fullscreen", 100)
    window.calls.clear()
    output.apply("windowed", 100)

    assert window.calls == [("position", (320, 180))]
    assert not output.fullscreen


def test_a_normal_window_change_keeps_the_window_position(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    window = _FakeWindow()
    monkeypatch.setattr(main, "display_window", lambda: window)

    output = main.GameDisplay("windowed", 100)
    window.calls.clear()
    output.apply("windowed", 75)

    assert window.calls == []


def test_leaving_fullscreen_in_auto_mode_centers_the_window(monkeypatch):
    monkeypatch.setattr(config, "FULLSCREEN", False)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    window = _FakeWindow()
    monkeypatch.setattr(main, "display_window", lambda: window)

    output = main.GameDisplay("fullscreen", 100)
    window.calls.clear()
    output.apply("auto", 100)

    assert window.calls == [("position", (320, 180))]


def test_leaving_fullscreen_from_the_default_startup_mode(monkeypatch):
    # The default launch is auto + fullscreen; leaving it must center too.
    monkeypatch.setattr(config, "FULLSCREEN", True)
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    window = _FakeWindow()
    monkeypatch.setattr(main, "display_window", lambda: window)

    output = main.GameDisplay("auto", 100)      # startup: fullscreen
    assert output.fullscreen
    window.calls.clear()
    output.apply("windowed", 100)

    assert window.calls == [("position", (320, 180))]


def test_leaving_fullscreen_keeps_the_title_bar_on_screen(monkeypatch):
    # The window nearly fills the screen: Window.position is the client-area
    # origin, so the caption needs room above it.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1280, 720))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    monkeypatch.setattr(config, "UI_SCALE", 1.5)
    window = _FakeWindow()
    monkeypatch.setattr(main, "display_window", lambda: window)

    output = main.GameDisplay("fullscreen", 100)
    window.calls.clear()
    output.apply("windowed", 100)

    # A 1152x648 window centered on 1280x720 would put the caption at y=-24;
    # it is pushed down to the reserved caption strip instead.
    assert window.calls == [("position", (64, 60))]


def test_resize_keeps_the_fullscreen_flag(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("fullscreen", 100)
    assert not output.resizable
    pygame.display.set_mode((1600, 1000), pygame.RESIZABLE)
    output.resize()
    assert not output.resizable


def test_run_loop_syncs_a_display_change_without_an_event(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    class Manager:
        running = True
        screen = None

        def handle_event(self, event):
            pass

        def update(self, dt):
            pass

        def draw(self, surface):
            self.running = False        # one frame is enough

        def quit(self):
            self.running = False

    output = main.GameDisplay("windowed", 100)
    pygame.display.set_mode((700, 500), pygame.RESIZABLE)   # no event delivered
    pygame.event.clear()
    manager = Manager()

    main.run_loop(manager, output, pygame.time.Clock(), 60)

    assert output.target.get_size() == (700, 394)
    assert manager.screen is output.canvas


def test_run_loop_survives_a_failed_sync(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    class Manager:
        running = True
        screen = None

        def __init__(self):
            self.quit_called = False

        def handle_event(self, event):
            pass

        def update(self, dt):
            pass

        def draw(self, surface):
            self.running = False        # one frame is enough

        def quit(self):
            self.quit_called = True
            self.running = False

    output = main.GameDisplay("windowed", 100)
    pygame.display.set_mode((700, 500), pygame.RESIZABLE)   # no event delivered
    pygame.event.clear()

    def broken_resize():
        raise RuntimeError("cannot resize the window")

    monkeypatch.setattr(output, "resize", broken_resize)
    manager = Manager()

    main.run_loop(manager, output, pygame.time.Clock(), 60)

    assert not manager.quit_called


def test_apply_display_keeps_the_screen_reference_on_failure(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 100)
    manager = SimpleNamespace(screen=None)

    def broken_apply(mode, size):
        raise ValueError("subsurface rectangle outside surface area")

    monkeypatch.setattr(output, "apply", broken_apply)

    assert main.apply_display(output, manager, "windowed", 75) is False
    assert manager.screen is output.canvas


def test_apply_display_refreshes_the_screen(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    output = main.GameDisplay("windowed", 100)
    manager = SimpleNamespace(screen=None)

    assert main.apply_display(output, manager, "windowed", 90) is True
    assert output.display.get_size() == (1152, 648)
    assert manager.screen is output.canvas


@pytest.mark.parametrize("make_event", [
    # The payload is deliberately older than the real window: it must be
    # ignored (the display surface is the source of truth).
    lambda: pygame.event.Event(pygame.VIDEORESIZE, size=(1200, 800), w=1200, h=800),
    lambda: pygame.event.Event(pygame.WINDOWSIZECHANGED, x=1200, y=800),
], ids=["videoresize", "windowsizechanged"])
def test_run_loop_relays_resize_events_to_the_display(monkeypatch, make_event):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    class Manager:
        running = True
        screen = None

        def __init__(self):
            self.events = []

        def handle_event(self, event):
            self.events.append(event)

        def update(self, dt):
            pass

        def draw(self, surface):
            self.running = False        # one frame is enough

        def quit(self):
            self.running = False

    output = main.GameDisplay("windowed", 100)
    pygame.display.set_mode((1600, 1000), pygame.RESIZABLE)   # the real window size
    manager = Manager()
    pygame.event.post(make_event())

    main.run_loop(manager, output, pygame.time.Clock(), 60)

    assert output.display.get_size() == (1600, 1000)
    assert output.offset == (0, 50)
    assert manager.screen is output.canvas
    assert all(event.type not in (pygame.VIDEORESIZE, pygame.WINDOWSIZECHANGED)
               for event in manager.events)


def test_run_loop_survives_a_failed_resize(monkeypatch):
    # A window that cannot be resized is a display problem, not a game
    # over: keep the old layout and keep running.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)

    class Manager:
        running = True
        screen = None

        def __init__(self):
            self.events = []
            self.quit_called = False

        def handle_event(self, event):
            self.events.append(event)

        def update(self, dt):
            pass

        def draw(self, surface):
            self.running = False        # one frame is enough

        def quit(self):
            self.quit_called = True
            self.running = False

    output = main.GameDisplay("windowed", 100)

    def broken_resize():
        raise RuntimeError("cannot resize the window")

    monkeypatch.setattr(output, "resize", broken_resize)
    manager = Manager()
    pygame.event.post(pygame.event.Event(pygame.WINDOWSIZECHANGED, x=2000, y=1200))

    main.run_loop(manager, output, pygame.time.Clock(), 60)

    assert not manager.quit_called
    assert output.target.get_size() == (1280, 720)      # old layout kept
    assert all(event.type != pygame.WINDOWSIZECHANGED for event in manager.events)


_DROPPED_WINDOW_SCRIPT = r"""
import gc, os, sys
os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
sys.path.insert(0, sys.argv[1])
import pygame
import main
from vector_drift import config
config.SCREEN_SIZE = (1920, 1080)
config.WINDOW_W, config.WINDOW_H = 1280, 720
pygame.init()
pygame.display.set_mode((1, 1))
output = main.GameDisplay("windowed", 100)
window = main.display_window()
assert window is not None
del window                       # what fullscreen_set_mode / _place_window do
gc.collect()
output.apply("windowed", 90)     # the next display change reuses the freed memory
pygame.event.get()               # reads the real window events queued by it
print("alive")
"""


def test_window_events_after_a_dropped_window_handle_do_not_crash(tmp_path):
    # pygame 2.6's Window.from_display_module() stores a borrowed pointer to
    # itself in the SDL window; once the Window object is freed, the next real
    # window event read it back from freed memory (an access violation in
    # pygame.event.get, e.g. right after switching to fullscreen). Run in a
    # child process so a crash fails this test instead of killing the run.
    import subprocess
    import sys

    script = tmp_path / "dropped_window.py"
    script.write_text(_DROPPED_WINDOW_SCRIPT, encoding="utf-8")
    # stdin is not inherited: under pytest capture its handle is invalid on Windows.
    result = subprocess.run([sys.executable, str(script), str(Path(main.__file__).parent)],
                            capture_output=True, text=True, timeout=60,
                            stdin=subprocess.DEVNULL)
    assert result.returncode == 0, result.stderr[-2000:]
    assert "alive" in result.stdout


def test_live_resize_link_stays_off_without_a_real_window(monkeypatch):
    # The dummy driver has no window handle: no hook, no error.
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    output = main.GameDisplay("windowed", 100)
    link = main.LiveResizeLink(output)
    link.sync()
    assert link.hook is None
    link.close()


def test_live_resize_link_stays_off_for_fullscreen(monkeypatch):
    from vector_drift import live_resize

    monkeypatch.setattr(live_resize, "supported", lambda: True)
    monkeypatch.setattr(pygame.display, "get_wm_info", lambda: {"window": 1234})
    made = []
    monkeypatch.setattr(live_resize, "Win32SizeMoveHook",
                        lambda *a, **k: made.append(a) or SimpleHook())
    link = main.LiveResizeLink(type("Display", (), {"resizable": False})())
    link.sync()
    assert link.hook is None and made == []


class SimpleHook:
    hwnd = 1234
    installed = True

    def uninstall(self):
        self.installed = False
        return True


def test_live_resize_link_follows_the_window_mode(monkeypatch):
    from vector_drift import live_resize

    monkeypatch.setattr(live_resize, "supported", lambda: True)
    monkeypatch.setattr(pygame.display, "get_wm_info", lambda: {"window": 1234})
    monkeypatch.setattr(live_resize, "Win32SizeMoveHook", lambda *a, **k: SimpleHook())
    display = type("Display", (), {"resizable": True})()
    link = main.LiveResizeLink(display)
    link.sync()
    hook = link.hook
    assert hook is not None
    link.sync()
    assert link.hook is hook                  # same window: kept
    display.resizable = False                 # fullscreen
    link.sync()
    assert link.hook is None and not hook.installed


def test_live_resize_link_survives_a_failing_hook(monkeypatch):
    from vector_drift import live_resize

    def broken(*args, **kwargs):
        raise OSError(5, "SetWindowLongPtrW failed")

    monkeypatch.setattr(live_resize, "supported", lambda: True)
    monkeypatch.setattr(pygame.display, "get_wm_info", lambda: {"window": 1234})
    monkeypatch.setattr(live_resize, "Win32SizeMoveHook", broken)
    link = main.LiveResizeLink(type("Display", (), {"resizable": True})())
    link.sync()                               # no exception
    assert link.hook is None


def test_live_resize_redraw_waits_for_pygames_new_surface(monkeypatch):
    monkeypatch.setattr(config, "SCREEN_SIZE", (1920, 1080))
    monkeypatch.setattr(config, "WINDOW_W", 1280)
    monkeypatch.setattr(config, "WINDOW_H", 720)
    output = main.GameDisplay("windowed", 100)
    link = main.LiveResizeLink(output)
    frame = link._snapshot()
    size = pygame.display.get_surface().get_size()
    assert not link._redraw(frame, (size[0] + 50, size[1]))   # pygame not caught up yet
    assert link._redraw(frame, size)
