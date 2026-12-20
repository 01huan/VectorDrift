"""Text that came from outside the game, made safe to draw and keep.

A lone surrogate (an unpaired UTF-16 half) is not a character: a JSON file
can carry one ("\\ud800" parses even with ensure_ascii servers) and so can a
LAN message.  SDL_ttf cannot render it - font.size() and font.render() raise
UnicodeEncodeError - and a UTF-8 file cannot store it, so every boundary
that takes outside text passes it through :func:`safe_text` first.
"""


def safe_text(value) -> str:
    """``value`` as a string with every surrogate code point replaced by U+FFFD.

    Non-strings are converted like ``str`` would (None becomes ""), and text
    that is already valid UTF-8 is returned unchanged - surrogates are only
    ever present in text that no UTF-8 file could hold.
    """
    if not isinstance(value, str):
        value = "" if value is None else str(value)
    if value.isascii():
        return value
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        value = "".join("\ufffd" if 0xD800 <= ord(ch) <= 0xDFFF else ch
                        for ch in value)
    return value


__all__ = ["safe_text"]
