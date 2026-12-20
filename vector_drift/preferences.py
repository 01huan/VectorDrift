"""Local audio, display and gameplay control preferences."""

import json
from pathlib import Path

import pygame

from .abilities import all_abilities

DISPLAY_MODES = ("auto", "windowed", "fullscreen")
DISPLAY_SIZES = (75, 90, 100)
LAUNCH, PAUSE = "launch", "pause"
EDITOR_MODES = ("text", "blocks")      # the game editor's tabs: typed formulas or the block Builder
FUNCTION_KEYS = frozenset(getattr(pygame, f"K_F{i}") for i in range(1, 13))
ABILITY_KEYS = FUNCTION_KEYS | set(range(pygame.K_a, pygame.K_z + 1)) | set(range(pygame.K_0, pygame.K_9 + 1))
SHORTCUT_MODIFIERS = pygame.KMOD_CTRL | pygame.KMOD_ALT | pygame.KMOD_GUI | pygame.KMOD_SHIFT


def default_bindings():
    return {LAUNCH: pygame.K_RETURN, PAUSE: pygame.K_ESCAPE,
            **{ability.id: ability.key_code for ability in all_abilities()}}


def key_label(key):
    if key == pygame.K_RETURN:
        return "Enter"
    if key == pygame.K_ESCAPE:
        return "Esc"
    name = pygame.key.name(key)
    return name.upper() if len(name) <= 3 else name.title()


def _allowed_key(action, key, defaults):
    if type(key) is not int:
        return False
    if action in (LAUNCH, PAUSE):
        return key == defaults[action] or key in FUNCTION_KEYS
    return key == defaults[action] or key in ABILITY_KEYS


class GamePreferences:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None
        data = {}
        if self.path is not None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError, RecursionError):
                pass
        if not isinstance(data, dict):
            data = {}
        self.music_volume = self._volume(data.get("music_volume"))
        self.sfx_volume = self._volume(data.get("sfx_volume"))
        self.music_on = data.get("music_on") is not False
        self.sfx_on = data.get("sfx_on") is not False
        mode, size = data.get("display_mode"), data.get("display_size")
        self.display_mode = mode if mode in DISPLAY_MODES else "auto"
        self.display_size = size if type(size) is int and size in DISPLAY_SIZES else 100
        # The setup screen's trajectory preview: on unless saved as False
        # (an older file without the key keeps it on).
        self.trajectory_preview = data.get("trajectory_preview") is not False
        # The local play log (play_log.py): on unless saved as False.
        self.play_log = data.get("play_log") is not False
        # The editor tab the player used last (Text unless saved as Blocks).
        mode = data.get("editor_mode")
        self.editor_mode = mode if mode in EDITOR_MODES else "text"
        # LAN Match layout habit: where the floating opponent window sat,
        # how wide it was and whether it was shown. The match scene validates
        # and clamps it against the real screen.
        window = data.get("versus_window")
        self.versus_window = dict(window) if isinstance(window, dict) else {}
        defaults = default_bindings()
        bindings = data.get("bindings")
        # Collect the valid custom keys first, then resolve collisions in the
        # fixed order of defaults (not the saved dict's order).  A custom key
        # wins over a default, including a default another action has moved
        # away from; only a genuine collision falls back to the default.
        # A fixed set of defaults would reject a legitimately reused key, and
        # clearing every binding on one bad entry would undo good ones.
        self.bindings = {}
        if isinstance(bindings, dict):
            candidates = {action: key for action, key in bindings.items()
                          if action in defaults and _allowed_key(action, key, defaults)
                          and key != defaults[action]}
            # Every action starts on its custom key or its default; a key
            # wanted twice then goes to its default's owner, and the other
            # custom gives way to its own default, round by round, until no
            # two actions share a key.
            resolved = {action: candidates.get(action, default)
                        for action, default in defaults.items()}
            while True:
                holders = {}
                for action, key in resolved.items():
                    holders.setdefault(key, []).append(action)
                clash = next((key for key in holders if len(holders[key]) > 1), None)
                if clash is None:
                    break
                group = holders[clash]
                keeper = next((action for action in group
                               if resolved[action] == defaults[action]), group[0])
                changed = False
                for action in group:
                    if action != keeper and action in candidates and resolved[action] != defaults[action]:
                        resolved[action] = defaults[action]
                        changed = True
                if not changed:
                    # Two defaults already share a key: nothing left gives way.
                    break
            self.bindings = {action: key for action, key in resolved.items()
                             if key != defaults[action]}

    @staticmethod
    def _volume(value):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return 100
        try:
            value = float(value)
        except OverflowError:       # an integer no float can hold: keep its sign
            return 100 if value > 0 else 0
        if value != value:              # NaN
            return 100
        # Clamp before rounding: an infinity is a loudest (or silent) volume,
        # not an overflow.
        return int(round(max(0.0, min(100.0, value))))

    def binding(self, action, default):
        return self.bindings.get(action, default)

    def bind(self, action, key):
        """Assign a free shortcut and return a UI message if it is unavailable."""
        defaults = default_bindings()
        if not _allowed_key(action, key, defaults):
            return "Choose F1–F12." if action in (LAUNCH, PAUSE) else "Choose a letter, number, or F1–F12."
        if any(other != action and self.binding(other, default) == key for other, default in defaults.items()):
            return "That key is already in use."
        if key == defaults[action]:
            self.bindings.pop(action, None)
        else:
            self.bindings[action] = key
        return None

    def save(self):
        if self.path is None:
            return True
        from .account.persistence import atomic_write_text

        data = {key: value for key, value in vars(self).items() if key != "path"}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, json.dumps(data, indent=2))
        except OSError:
            return False
        return True


def game_binding(manager, action, default):
    preferences = getattr(manager, "preferences", None)
    return preferences.binding(action, default) if preferences is not None else default
