"""Code-drawn cartoon art: ship, target planet, launch pad, trail, vectors."""

from .common import (
    _cache, _paint_cached_prop, load_image, source_size, draw_smooth_arrow,
)
from .ship import (
    _render_ship, draw_ship, USED_LIFE_BRIGHTNESS, _used_life_image, draw_ship_icon,
    ship_icon_surface,
)
from .shield import draw_shield, draw_phase
from .target import draw_target
from .logo import (draw_logo,)
from .checkpoint import (
    CHECKPOINT_FILL, CHECKPOINT_RENDERERS, draw_checkpoint, draw_checkpoint_life,
)
from .obstacle import (
    _obstacle_look, _obstacle_picture, draw_obstacle, OBSTACLE_RENDERERS,
)
from .pickups import (
    PICKUP_RENDERERS, draw_pickup, draw_pickup_burst, draw_shockwave_blast,
)
from .pad import draw_start_marker
from .trail import TrailLayer, vector_length_px, draw_vector
from .hole import (HOLE_SPIN_PERIOD_S, _hole_spin_angle, draw_hole,
                   draw_black_hole, draw_white_hole)


# The module's own names, then names other modules reach through it
# (re-exports and late-bound lookups that pyflakes cannot see).
__all__ = [
    "_cache",
    "_paint_cached_prop",
    "load_image",
    "source_size",
    "draw_smooth_arrow",
    "_render_ship",
    "draw_ship",
    "USED_LIFE_BRIGHTNESS",
    "_used_life_image",
    "draw_ship_icon",
    "ship_icon_surface",
    "draw_shield",
    "draw_phase",
    "draw_target",
    "draw_logo",
    "CHECKPOINT_FILL",
    "CHECKPOINT_RENDERERS",
    "draw_checkpoint",
    "draw_checkpoint_life",
    "_obstacle_look",
    "_obstacle_picture",
    "draw_obstacle",
    "OBSTACLE_RENDERERS",
    "PICKUP_RENDERERS",
    "draw_pickup",
    "draw_pickup_burst",
    "draw_shockwave_blast",
    "draw_start_marker",
    "TrailLayer",
    "vector_length_px",
    "draw_vector",
    "HOLE_SPIN_PERIOD_S",
    "_hole_spin_angle",
    "draw_hole",
    "draw_black_hole",
    "draw_white_hole",
]
