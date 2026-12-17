"""Game screen: set up the force field, launch, watch the flight."""

import logging

from ..daily_level import is_daily_level
from ..data import get_level, is_custom_map, section_count
from ..hints import get_hint
from ..level_presets import is_dynamic_level
from ..ui import draw_coins, draw_icon_row, draw_text
from ..solver import PSOConfig, run_solver_async
from .base import Scene
from .game_section_pan import SectionPan
log = logging.getLogger(__name__)

# Re-exported for callers/tests that historically imported these names from
# this module. The scene implementation imports them from game_layout.
from .game_layout import (
    ARRIVED, CHECKPOINT_LIFE_POP_S, FLIGHT, PANNING, SETUP, START_MARKER_RADIUS_M, UNBOUND_EDGE,
    ZOOM_LEVELS_KEPT, level_zoom, pan_offsets, zoom_level,
)
from .game_builder import GameBuilderMixin
from .game_core import GameCoreMixin
from .game_flight import GameFlightMixin
from .game_log import GamePlayLogMixin
from .game_pickups import GamePickupMixin
from .game_preview import GamePreviewMixin
from .game_update import GameUpdateMixin
from .game_ui import GameUIMixin
from .game_render import GameRenderMixin


class GameScene(GameCoreMixin, GameFlightMixin, GamePickupMixin, GamePreviewMixin,
               GameUpdateMixin, GameUIMixin, GameRenderMixin, GameBuilderMixin, GamePlayLogMixin, Scene):
    def __init__(self, manager, *args, **kwargs):
        super().__init__(manager, *args, **kwargs)
        self._start_play_log()          # level_enter, once the screen is built (game_log)

    @property
    def music(self):
        level_id = self.full_level.id
        if is_daily_level(level_id) or is_dynamic_level(level_id):
            return "challenge"
        if not is_custom_map(level_id, self.session) and section_count(self.full_level) > 1:
            return "level_advanced"
        return "level"


# The module's own names, then names other modules reach through it
# (re-exports and late-bound lookups that pyflakes cannot see).
__all__ = [
    "GameScene",
    "get_level",
    "get_hint",
    "draw_coins",
    "draw_icon_row",
    "draw_text",
    "PSOConfig",
    "run_solver_async",
    "SectionPan",
    "ARRIVED",
    "CHECKPOINT_LIFE_POP_S",
    "FLIGHT",
    "PANNING",
    "SETUP",
    "START_MARKER_RADIUS_M",
    "UNBOUND_EDGE",
    "ZOOM_LEVELS_KEPT",
    "level_zoom",
    "pan_offsets",
    "zoom_level",
]
