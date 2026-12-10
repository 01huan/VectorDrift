"""Constants and wire helpers shared by the Cloud Match scene modules.

``versus`` builds VersusScene from the mixins in ``versus_sync``,
``versus_migration`` and ``versus_draw``; they all read these names here.
"""

import math

from .. import config
from ..versus_match import CLEARED, ELIMINATED, FLIGHT, SETUP, WAITING

LOCAL_BORDER = config.ACCENT
OPPONENT_BORDER = (96, 84, 150)
PHASE_COLORS = {
    SETUP: config.ACCENT,
    FLIGHT: config.WARNING,
    CLEARED: config.SUCCESS,
    ELIMINATED: config.DANGER,
    WAITING: config.TEXT_FAINT,
}
DRAG_REBUILD_S = 0.08        # rebuild the panes at most this often while dragging
WATCHDOG_S = 12.0           # link silence longer than this means it is dead
RESUME_TIMEOUT_S = 10.0     # after a migration a player must claim its seat by then
UNCLAIMED_TIMEOUT_S = 8.0   # a TCP connection that never introduces itself


def _is_server(link):
    """The hosting side: the real VersusServer, or a test double with its role."""
    return getattr(link, "role", "") == "host"


def _number(value):
    """A finite float from the wire, or None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) else None
