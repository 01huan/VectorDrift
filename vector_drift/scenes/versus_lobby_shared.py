"""Constants and wire helpers shared by the Cloud Match lobby modules.

``versus_lobby`` builds VersusLobbyScene from the mixins in
``versus_lobby_net`` and ``versus_lobby_picker``; they all read these names.
"""

import math

from ..versus_match import MAX_PLAYERS


CARD_W, CARD_H = 760, 520
LIST_ROW_H = 30
JOIN_TIMEOUT_S = 20.0        # a connection that never introduces itself is dropped
DURATION_MIN, DURATION_MAX, DURATION_STEP = 60, 900, 30   # match clock, seconds
WIRE_DURATION_MIN, WIRE_DURATION_MAX = 1.0, 3600.0        # what a peer may send

PICKER_W, PICKER_H = 1120, 620      # the map picker panel (bigger than the lobby card)
PICKER_COLS, PICKER_ROWS = 4, 2     # level cards per page in the picker
PICKER_CARD_W, PICKER_CARD_H = 240, 184   # same card as the Community page
PICKER_GAP_X, PICKER_GAP_Y = 32, 14
CATEGORY_TITLES = {
    "fixed": "Fixed levels",
    "random": "Random levels",
    "custom": "Custom levels",
    "community": "Community levels",
}
# (settings key, label, low, high, step) of the tunable generated-map values.
RANDOM_PARAMS = (
    ("sections", "Screens", 1, 3, 1),
    ("time_limit", "Time limit", 5, 30, 1),
    ("lives", "Lives", 1, 9, 1),
    ("target_radius", "Target size", 0.5, 2.0, 0.1),
)


def player_name(session):
    """A starting nickname: the last one used, the profile's, or empty."""
    name = (getattr(session, "versus_nickname", None)
            or getattr(session, "display_name", None) or "")
    return str(name).strip()[:24]


def players_from_message(data):
    """Validate a players list from the wire: {seat: {"name", "ready"}}."""
    players = {}
    if not isinstance(data, (list, tuple)):
        return players
    for item in data[:MAX_PLAYERS]:
        if not isinstance(item, dict):
            continue
        seat = item.get("seat")
        if isinstance(seat, bool) or not isinstance(seat, int) or not 0 <= seat < MAX_PLAYERS:
            continue
        if seat in players:
            continue                # the first entry for a seat wins
        players[seat] = {"name": str(item.get("name") or "Player")[:24],
                         "ready": bool(item.get("ready"))}
    return players


def players_to_message(players):
    return [{"seat": seat, "name": info["name"], "ready": bool(info.get("ready"))}
            for seat, info in sorted(players.items())]


def wire_duration(value):
    """A finite match duration from the wire, or None (Infinity is not one)."""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    return max(WIRE_DURATION_MIN, min(WIRE_DURATION_MAX, value))
