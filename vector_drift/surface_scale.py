"""Scale a surface into another one, on every pygame build.

``pygame.transform.smoothscale(source, size, dest)`` writes straight into
``dest``.  pygame's GENERIC code path - the only one on macOS arm64 with
pygame 2.x, which has no NEON backend - gets that wrong when ``dest`` is a
subsurface narrower than its parent and the scale grows the height: the rows
are written with the subsurface's width as the pitch, over the parent's
margins.  There the frame is scaled into a new surface and blitted instead;
everywhere else (SSE, MMX, or a destination that is not a subsurface) it is
written in place, which is the faster path.
"""

import pygame


def generic_backend():
    """True when smoothscale runs pygame's GENERIC code path (or cannot say)."""
    try:
        return pygame.transform.get_smoothscale_backend() == "GENERIC"
    except (AttributeError, pygame.error):
        return True                 # unknown: take the path that is always right


def smoothscale_into(source, dest):
    """Scale ``source`` smoothly to fill ``dest``."""
    size = dest.get_size()
    if dest.get_parent() is not None and generic_backend():
        dest.blit(pygame.transform.smoothscale(source, size), (0, 0))
    else:
        pygame.transform.smoothscale(source, size, dest)
