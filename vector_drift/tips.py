"""One-time contextual tips: each shows once, when it first matters.

A tip is an id plus one English line (translated like every other UI text).
``show`` marks the id in Session.tips_seen - saved with the profile and merged,
so a tip seen on one device never shows on another - and queues a toast; after
the first time it does nothing. Toasts never take input, so a tip cannot block
the game.
"""

LIFE_LOST = "life_lost"
PREVIEW = "preview"
ABILITY_USE = "ability_use"
SHOP = "shop"
LAB = "lab"
EDITOR = "editor"
VERSUS = "versus"
REPLAYS = "replays"
DAILY = "daily"

TEXTS = {
    LIFE_LOST: "Each failed launch costs one life (top left). At zero the run ends.",
    PREVIEW: "The dots are the next 1.5 s of flight. Turn them off in Settings > Display.",
    ABILITY_USE: "Abilities are used in flight: press the key on the slot.",
    SHOP: "Coins buy ability charges here.",
    LAB: "Block Workshop: build Fx/Fy from blocks or text, preview and save - no level, no lives.",
    EDITOR: "Level Editor: build a map, save it, then play it.",
    VERSUS: "LAN Match: race another player on the same network.",
    REPLAYS: "Replays: your recent launches are kept here - pick one.",
    DAILY: "Daily Challenge: a new map every day, the same for everyone.",
}


def mark_seen(session, tip_id):
    """True the first time ``tip_id`` is marked; the session keeps it after."""
    seen = getattr(session, "tips_seen", None)
    seen = set(seen) if isinstance(seen, (list, tuple, set, frozenset)) else set()
    if tip_id in seen:
        return False
    seen.add(tip_id)
    session.tips_seen = seen
    return True


def show(manager, tip_id):
    """Show tip ``tip_id`` once as a toast; True when it was queued."""
    if not isinstance(tip_id, str):
        return False
    text = TEXTS.get(tip_id)
    toasts = getattr(manager, "toasts", None)
    session = getattr(manager, "session", None)
    push = getattr(toasts, "push_tip", None)
    # Nothing is marked unless it can actually be shown.
    if text is None or session is None or not callable(push):
        return False
    if not mark_seen(session, tip_id):
        return False
    push(text)
    return True


__all__ = ["ABILITY_USE", "DAILY", "EDITOR", "LAB", "LIFE_LOST", "PREVIEW", "REPLAYS",
           "SHOP", "TEXTS", "VERSUS", "mark_seen", "show"]
