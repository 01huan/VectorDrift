"""Global constants: window layout, colors, physics parameters.

Importing this module measures the primary display, because the layout is
built around the real pixel size of the screen.  On Windows the size comes
from the Win32 API; everywhere else it comes from SDL, which means the SDL
video subsystem is started here (set SDL_VIDEODRIVER=dummy to skip that).
Worker processes started by multiprocessing never measure the screen: they
do not draw, and on macOS starting SDL in every solver worker would be wrong.
"""

import os
import sys
from pathlib import Path

# --- Paths ---------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT_DIR / "assets"

# --- Display scale ---------------------------------------------------------
# Layout is designed for 1280x720 "logical" pixels. We tell Windows we handle
# DPI ourselves and draw everything UI_SCALE times larger, so it stays sharp
# instead of being stretched (blurry/pixelated) by the OS.  On Linux and macOS
# the desktop size is read from SDL, which scales the same way.
#
# By default the game runs fullscreen: UI_SCALE is chosen so the 16:9 layout
# fills the screen, and any leftover strip (e.g. on a 16:10 screen) is drawn in
# the background color. Set VECTOR_DRIFT_WINDOWED=1 to run in a window instead.
BASE_W, BASE_H = 1280, 720
HEADLESS = os.environ.get("SDL_VIDEODRIVER") == "dummy"
FULLSCREEN = not HEADLESS and not os.environ.get("VECTOR_DRIFT_WINDOWED")


def _set_dpi_awareness():
    """Tell Windows that this process scales its own UI (Windows only).

    Best effort: it fails on old Windows versions and when a window already
    exists.  It has to run before SDL starts, otherwise SDL keeps the
    desktop size in unscaled (logical) pixels while the Win32 API reports
    real ones - the two would disagree and the canvas would be clipped.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
    except (ImportError, OSError):
        return
    try:
        # SetProcessDpiAwareness reports a failure in its return value
        # (an HRESULT), not as an exception, so the result has to be
        # checked - otherwise the fallback below would never run.
        if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0:  # per-monitor aware
            return
    except (AttributeError, OSError):
        pass                                            # Windows 8 and older
    try:
        ctypes.windll.user32.SetProcessDPIAware()        # system aware
    except (AttributeError, OSError):
        pass


def _win_screen_size():
    """(width, height) of the primary display in real pixels, (None, None) on failure."""
    try:
        import ctypes
        user32 = ctypes.windll.user32
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    except (AttributeError, OSError):
        return None, None


def _win_dpi_scale():
    """The Windows display scale (1.0 = 100%), or 1.0 when it is unknown."""
    try:
        import ctypes
        return ctypes.windll.user32.GetDpiForSystem() / 96
    except (AttributeError, OSError):
        return 1.0


def _sdl_screen_size():
    """(width, height) of the primary display in real pixels, (None, None) on failure.

    SDL is the only portable way to ask, so the video subsystem is started
    here (no window is opened yet).
    """
    try:
        import pygame
        if not pygame.display.get_init():
            pygame.display.init()
        sizes = pygame.display.get_desktop_sizes()
    except Exception:                        # no display / no video driver
        return None, None                    # the game runs at 1x
    if not sizes:
        return None, None
    width, height = sizes[0]
    if width <= 0 or height <= 0:
        return None, None
    return width, height


def _in_multiprocessing_child():
    """True inside a worker process created by multiprocessing.

    The AI solver runs its simulations in a process pool.  A worker never
    draws, and on macOS - where multiprocessing starts workers with spawn -
    measuring the display there would start the SDL video subsystem in every
    worker.  Both checks matter: ``parent_process`` is set once the worker
    runs, while during the spawn bootstrap (when the main module is imported)
    the process object is already renamed to the child's name but the parent
    is not recorded yet.
    """
    try:
        import multiprocessing
        process = multiprocessing.current_process()
    except (ImportError, AttributeError):
        return False
    if multiprocessing.parent_process() is not None:
        return True
    return getattr(process, "name", "MainProcess") != "MainProcess"


def detect_screen():
    """(width, height, dpi_scale) of the primary display in real pixels.

    (None, None, 1.0) when the size cannot be measured.  This is the only
    answer the game uses, so the window and the canvas can never disagree
    about how big the screen is.
    """
    if HEADLESS:
        return None, None, 1.0
    if _in_multiprocessing_child():
        return None, None, 1.0
    if sys.platform == "win32":
        _set_dpi_awareness()
        width, height = _win_screen_size()
        return width, height, _win_dpi_scale()
    width, height = _sdl_screen_size()
    return width, height, 1.0


SCREEN_W, SCREEN_H, DPI_SCALE = detect_screen()
SCREEN_SIZE = (SCREEN_W, SCREEN_H)


def _detect_ui_scale(dpi_scale, screen_w, screen_h):
    override = os.environ.get("VECTOR_DRIFT_SCALE")
    if override:
        try:
            return max(0.5, float(override))
        except ValueError:
            pass                    # a broken value: detect the scale instead
    if not screen_w:
        return 1.0
    if FULLSCREEN:
        return min(screen_w / BASE_W, screen_h / BASE_H)
    # Windowed: leave room for the title bar and taskbar.  Linux and macOS do
    # not report a display scale, so they stay at 1x unless VECTOR_DRIFT_SCALE
    # says otherwise.
    fit = min(screen_w * 0.95 / BASE_W, screen_h * 0.88 / BASE_H)
    return max(1.0, min(dpi_scale, fit))


UI_SCALE = _detect_ui_scale(DPI_SCALE, SCREEN_W, SCREEN_H)


def px(value):
    """Logical pixels -> real pixels."""
    return int(round(value * UI_SCALE))


# --- Window & layout -----------------------------------------------------
WINDOW_W, WINDOW_H = px(BASE_W), px(BASE_H)
FPS = 60
TITLE = "Vector Drift"

PANEL_W = px(320)                   # left control panel width
PLOT_RECT = (PANEL_W, 0, WINDOW_W - PANEL_W, WINDOW_H)   # x, y, w, h
PIXELS_PER_METER = 48 * UI_SCALE    # 960 logical px / 20 m

# Visible world range
WORLD_HALF_W = 10.0
WORLD_HALF_H = 7.5

# --- Physics -------------------------------------------------------------
DT = 1.0 / 120.0                    # fixed simulation step (s)
MAX_FRAME_DT = 0.25                 # clamp for long frames (s)
PREVIEW_SECONDS = 1.5               # trajectory preview: the first this many seconds of flight

# --- Safety limits (layered defense, see docs) --------------------------------
# Parser(1e12) -> Physics(1e6) -> Render(10000px / 4000px) -> Scene(swallow).
# UI caps typed input at MAX_EXPR_LEN, but pasted text / restored sessions /
# direct API calls can bypass it, so the parser enforces its own backstops.
MAX_EXPR_TEXT_LEN = 5000   # reject any expression text longer than this
MAX_NUMBER_DIGITS = 1000    # max significant digits per numeric literal
MAX_EXPR_RESULT = 1e12    # finite results larger than this are treated as diverged
MAX_FORCE = 1e6           # |F| above this is treated as diverged (physics)
MAX_STEP_M = 50.0         # single-step displacement above this is diverged
MAX_PX_CULL = 10000       # screen-space cull margin for huge-finite coords
MAX_ARROW_PX = 4000       # refuse to allocate arrow temp surfaces larger than this

# --- Costs ---------------------------------------------------------------
# An answer guarantees the clear, so it costs more than any one-use ability
# (the priciest is Blink at 180).
# Coin values are on one shared scale: every coin source and price is the
# same number ×10 as the original scale, so the economy keeps its balance.
AI_SOLVER_COST = 250
FREE_ANSWER_LEVELS = (1, 2, 8, 15)  # fixed level ids whose Hint answer page is free
HINT_ANSWER_COST = 250              # coins for the Hint answer page on other fixed levels
CLEAR_REWARD = 40                   # coins for reaching the target, once per fixed level / random map
MONEY_PICKUP_VALUE = 10             # coins one coin picked up on the map pays

# --- Experience and player levels ------------------------------------------
# Only clears and achievements give XP. The k-th clear of one source gives
# max(1, base // k) (see xp.xp_for_clear).
# A fixed level's first clear gives XP_FIXED_LEVEL_FIRST + XP_FIXED_LEVEL_STEP
# * (number - 1), by the number the player sees (progression.fixed_level_base_xp),
# so a level's XP follows its place in the campaign, not its id.
XP_FIXED_LEVEL_FIRST = 100          # XP for the first clear of Level 1
XP_FIXED_LEVEL_STEP = 20            # ... and this much more for each later level
XP_RANDOM_MAP = 150                 # XP for the first clear of each random map
XP_DAILY = 300                      # XP for a daily challenge clear (see xp.daily_clear_xp)
XP_DAILY_STREAK_STEP = 30           # the day's first clear: this much more per day of streak ...
XP_DAILY_STREAK_CAP = 5             # ... counting at most this many days
XP_ACHIEVEMENT_TIERS = (10, 20, 30, 40)  # XP for tiers I-IV of a tiered achievement
XP_ACHIEVEMENT_SINGLE = 40          # XP for a single achievement (hidden ones too)
XP_LEVEL_FIRST = 100                # XP from Lv 1 to Lv 2
XP_LEVEL_STEP = 50                  # each further level needs this much more
LEVEL_UP_COINS = 40                 # coins for every level reached
LEVEL_MILESTONE_EVERY = 5           # every multiple of this level ...
LEVEL_MILESTONE_COINS = 80          # ... pays these extra coins

# --- Gameplay ------------------------------------------------------------
MAX_EXPR_LEN = 1000
BANNER_DURATION = 1.8               # life-lost banner (s)
WIN_DELAY = 0.8                     # pause on target before Win screen (s)
CHECKPOINT_PAN_DURATION = 1.2       # camera pan to the next section (s, ease-in-out)
# The editor's Text / Blocks tabs (the block Builder) on every level with the
# editor. False hides them (the editor alone, as before the Builder).
BUILDER_TAB = True

# --- Level select ------------------------------------------------------------
# Level numbers shown even before they exist (as "Coming soon" cards).  The
# list always reaches the highest real level number, whichever is larger.
PLANNED_LEVELS = 24

# --- Daily challenge ---------------------------------------------------------
# One generated map per day, the same for every player (see daily_level.py).
DAILY_LEVEL_ID = 900                # not a fixed id (1..), a random level (998/999) or editor ids (1000+)
DAILY_V2_FROM = "2026-12-20"        # first day (ISO date) built by generator version 2
DAILY_UTC_OFFSET_HOURS = 8          # "today" is decided in Taiwan time (no DST)
DAILY_TIME_LIMIT = 10.0             # s of simulated flight per launch
DAILY_LIVES = 5
DAILY_MAX_ATTEMPTS = 200            # generation attempts before the fallback map is used
DAILY_ANSWER_COST = 250             # coins to see a day's reference answer, once per day

# --- Daily check-in and chests ------------------------------------------------
# Reward pools as (kind, amount, weight). kind is "coins", "shards" (chest
# shards), "abilities" (that many active abilities, each drawn on its own) or
# "xp". Weights are whole percent: each pool adds up to 100. The odds are only
# listed in the README, never shown in the game.
# Check-in and chests are a supplement to playing, not a second income: on
# average a day's check-in is worth less than one clear reward, and one chest
# takes a while to build. Keep their coin payouts small when retuning.
CHECKIN_REWARDS = (
    ("coins", 10, 18),
    ("coins", 20, 14),
    ("coins", 30, 11),
    ("coins", 40, 7),
    ("coins", 50, 5),
    ("shards", 3, 12),
    ("shards", 5, 7),
    ("shards", 8, 3),
    ("abilities", 1, 8),
    ("xp", 50, 10),
    ("xp", 100, 5),
)
CHEST_REWARDS = (
    ("coins", 100, 28),
    ("coins", 150, 20),
    ("coins", 250, 8),
    ("abilities", 1, 24),
    ("abilities", 3, 14),
    ("abilities", 5, 6),
)
SHARDS_PER_CHEST = 20               # chest shards that make one chest
SHARDS_DAILY_FIRST_CLEAR = 2        # shards for a challenge day's first daily clear
SHARDS_PER_LEVEL_UP = 2             # shards for every player level reached

# --- LAN Match (versus) ----------------------------------------------------
# Two to four players on the same map over the local network, one shared
# clock. The clock is the TOTAL match time, thinking included (not just the
# simulated flight time), so a match ends at most VERSUS_MATCH_SECONDS after
# it starts.
VERSUS_PORT = 47613                # TCP port the host listens on
VERSUS_MAX_PLAYERS = 4             # host + up to three guests
VERSUS_MATCH_SECONDS = 300.0        # 5 minutes per match, thinking time included
VERSUS_STATE_HZ = 20                # state snapshots per second while flying
VERSUS_IDLE_HZ = 6                 # snapshots per second while setting up
VERSUS_CONNECT_TIMEOUT = 5.0        # seconds a joining client waits for the host
VERSUS_MAX_MESSAGE = 65536          # bytes; a longer line closes the link

# --- Random levels -----------------------------------------------------------
# All tunables live in level_presets.py (optionally with multiple templates per level).
# Tweak difficulty or add a new random level by editing PRESETS only.

# Field arrows: linear length, the largest |F| on screen gets ARROW_MAX_M
ARROW_MAX_M = 0.90                  # longest arrow (m); arrows are 1 m apart

# --- Colors --------------------------------------------------------------
BG = (11, 16, 32)
PANEL_BG = (16, 22, 42)
PANEL_EDGE = (40, 52, 86)
STAR = (200, 210, 235)

GRID_MINOR = (20, 28, 50)
GRID_MAJOR = (32, 44, 74)
AXIS = (92, 112, 160)
TICK_TEXT = (150, 168, 210)

ARROW = (160, 184, 206)             # force-field arrows (single color)
OUTLINE = (14, 18, 38)              # cartoon outline color

TEXT = (225, 232, 248)
TEXT_DIM = (130, 142, 175)
TEXT_FAINT = (80, 92, 125)
ACCENT = (90, 220, 240)
DANGER = (240, 90, 100)
SUCCESS = (110, 230, 150)
WARNING = (255, 190, 90)

FORCE_VEC = (255, 160, 70)
TRAIL = (255, 214, 120)
VELOCITY_VEC = (120, 240, 140)

BUTTON_PRIMARY = (14, 99, 156)
BUTTON_PRIMARY_HOVER = (20, 120, 186)
BUTTON_DANGER = (150, 38, 50)
BUTTON_DANGER_HOVER = (176, 48, 62)
BUTTON_PLAIN = (34, 42, 68)
BUTTON_PLAIN_HOVER = (46, 56, 88)
BUTTON_DISABLED = (26, 32, 50)

# Code editor (VS Code Dark+ inspired)
EDITOR_BG = (13, 17, 31)
EDITOR_TABBAR = (19, 25, 45)
EDITOR_LINE_HL = (25, 32, 58)
EDITOR_BORDER = (44, 56, 92)
EDITOR_GUTTER = (88, 98, 130)
EDITOR_GUTTER_ACTIVE = (200, 210, 235)
EDITOR_CURSOR = (230, 236, 248)
EDITOR_SELECTION = (38, 79, 120)
SYN_KEYWORD = (197, 134, 192)       # Fx / Fy
SYN_NUMBER = (226, 156, 110)
SYN_VARIABLE = (156, 220, 254)
SYN_OPERATOR = (160, 170, 192)
SYN_IDENT = (220, 220, 170)         # unknown names (sin, z, ...)
SYN_PLAIN = (212, 212, 212)
SQUIGGLE = (244, 71, 71)
