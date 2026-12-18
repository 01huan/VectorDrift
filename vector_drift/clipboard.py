"""The system clipboard as text, on pygame and on pygame-ce.

``pygame.scrap.get_text()`` and ``put_text()`` exist only in pygame-ce.
pygame 2.x (installed for Python < 3.14, see requirements.txt) has neither,
and its own ``scrap.get()`` reads Windows' ANSI text, which loses accents
and CJK characters.  Both libraries are built on SDL2, whose clipboard is
UTF-8 everywhere, so on pygame the SDL that pygame loaded is called
directly - the same calls pygame-ce makes.

Nothing here raises: a clipboard that cannot be read gives "", one that
cannot be written gives False, and either is logged.
"""

import ctypes
import importlib
import logging
import os
import sys

import pygame

log = logging.getLogger(__name__)

_UNSET = object()
_sdl_lib = _UNSET


def _load_sdl():
    """The SDL2 library pygame runs on, with its clipboard calls typed; None if not found."""
    candidates = []
    base_dir = os.path.dirname(pygame.__file__)
    if sys.platform == "win32":
        candidates.append(os.path.join(base_dir, "SDL2.dll"))
    else:
        # The extension module's handle also finds the SDL it links against.
        candidates.append(importlib.import_module("pygame.base").__file__)
    for path in candidates:
        try:
            lib = ctypes.CDLL(path)
            lib.SDL_GetClipboardText.restype = ctypes.c_void_p
            lib.SDL_GetClipboardText.argtypes = ()
            lib.SDL_SetClipboardText.restype = ctypes.c_int
            lib.SDL_SetClipboardText.argtypes = (ctypes.c_char_p,)
            lib.SDL_free.restype = None
            lib.SDL_free.argtypes = (ctypes.c_void_p,)
            lib.SDL_GetError.restype = ctypes.c_char_p
            lib.SDL_GetError.argtypes = ()
            return lib
        except (OSError, AttributeError):
            log.debug("no SDL clipboard in %s", path, exc_info=True)
    log.warning("clipboard unavailable: pygame's SDL2 library was not found")
    return None


def _sdl():
    global _sdl_lib
    if _sdl_lib is _UNSET:
        _sdl_lib = _load_sdl()
    return _sdl_lib


def _sdl_get_text():
    lib = _sdl()
    if lib is None:
        return ""
    pointer = lib.SDL_GetClipboardText()
    if not pointer:
        raise RuntimeError((lib.SDL_GetError() or b"").decode("utf-8", "replace"))
    try:
        return ctypes.string_at(pointer).decode("utf-8", "replace")
    finally:
        lib.SDL_free(pointer)


def _sdl_put_text(text):
    lib = _sdl()
    if lib is None:
        return False
    if lib.SDL_SetClipboardText(text.encode("utf-8")) != 0:
        raise RuntimeError((lib.SDL_GetError() or b"").decode("utf-8", "replace"))
    return True


def shortcut_held(mod):
    """Is the copy / paste shortcut key down in ``mod``: Ctrl, or Cmd on macOS?

    Only on macOS: elsewhere the Windows / Super key's shortcuts are the
    system's (Win+V is Windows' clipboard history).
    """
    if mod & pygame.KMOD_CTRL:
        return True
    return _on_mac() and bool(mod & pygame.KMOD_META)


def _on_mac():
    return sys.platform == "darwin"


def get_text():
    """The clipboard's text ("" when it holds none or cannot be read)."""
    try:
        if hasattr(pygame.scrap, "get_text"):
            return pygame.scrap.get_text() or ""
        return _sdl_get_text()
    except Exception:               # noqa: BLE001 - a paste must never end the game
        log.warning("could not read the clipboard", exc_info=True)
        return ""


def put_text(text):
    """Put ``text`` on the clipboard; True when it got there."""
    try:
        if hasattr(pygame.scrap, "put_text"):
            pygame.scrap.put_text(text)
            return True
        return _sdl_put_text(text)
    except Exception:               # noqa: BLE001 - a copy must never end the game
        log.warning("could not write the clipboard", exc_info=True)
        return False
