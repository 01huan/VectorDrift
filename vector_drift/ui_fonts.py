"""Fonts, text drawing helpers and the Button widget."""

import os
import re
import sys
import warnings
from functools import lru_cache
from pathlib import Path

import pygame

from . import config
from .config import px
from .text_safety import safe_text

_font_cache = {}

_FONT_CHOICES = {
    # kind: (asset file, system font fallbacks)
    # The fallbacks are tried in order, so Windows keeps its own fonts first;
    # macOS and Linux add theirs (Helvetica/Menlo, DejaVu/Liberation/Noto).
    # They only run when the bundled pan-CJK face (below) is missing.
    "ui": ("ui.ttf", "segoeui,arial,helvetica,helveticaneue,liberationsans,"
                    "notosans,ubuntu,dejavusans"),
    "bold": ("ui_bold.ttf", "segoeuisemibold,segoeuibold,segoeui,arial,helvetica,"
                            "helveticaneue,liberationsans,notosans,ubuntu,dejavusans"),
    "mono": ("mono.ttf", "consolas,couriernew,dejavusansmono,liberationmono,"
                         "notosansmono,menlo,monaco,courier"),
}

# --- Bundled default face ----------------------------------------------------
# One single-face pan-CJK OFL font ships in assets/fonts and is the default
# face for every kind of text.  Latin, kana, Hangul and Han glyphs then always
# come from the same design instead of switching faces mid-sentence (which
# looked inconsistent) and no text depends on a system CJK font being
# installed.  The full licence text sits next to the font (assets/fonts/OFL.txt).
BUNDLED_FONT_FILE = "NotoSansCJKtc-Regular.otf"
BUNDLED_FONT_LICENSE = "OFL.txt"
_BUNDLED_FONT_NAMES = frozenset({BUNDLED_FONT_FILE.lower()})

# --- CJK font discovery -----------------------------------------------------
# SysFont name matching is unreliable for CJK: a Noto/Hiragino/PingFang file
# is often installed under a name pygame does not know, and SDL_ttf then
# silently draws tofu boxes.  Instead of trusting names, look for actual font
# files, verify that they draw the script's glyphs, and cache the winner.

_FONT_SUFFIXES = (".ttf", ".otf", ".ttc")
_PROBE_SIZE = 16              # fixed size used only to test glyph coverage
_MAX_FONT_PROBES = 40         # font files opened per script at most
_MAX_FONT_DIR_DEPTH = 5       # directory levels walked below a font root
_MAX_FONT_FILES_SEEN = 6000   # entries visited by one directory scan

# Characters that must be drawable for each script.  "漢" alone is not enough
# for Japanese (kana) or Korean (Hangul), which some Chinese faces lack.
_SCRIPT_SAMPLES = {"zh": "漢", "ja": "漢あ", "ko": "한", None: "漢"}
# Private-use code point: no real font maps it, so SDL_ttf draws its .notdef
# box there - the same box it draws for a missing character.
_MISSING_GLYPH = "\ue000"

_WINDOWS_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
_HOME = Path.home()

# Exact font files per platform, tried before any directory scan.  Paths that
# do not exist are skipped cheaply; the list is only a head start, coverage is
# still verified.
_CJK_FONT_FILES = {
    "win32": (
        _WINDOWS_FONTS / "msjh.ttc",       # Microsoft JhengHei (Traditional Chinese)
        _WINDOWS_FONTS / "msyh.ttc",       # Microsoft YaHei (Simplified Chinese)
        _WINDOWS_FONTS / "msgothic.ttc",   # MS Gothic (Japanese)
        _WINDOWS_FONTS / "YuGothM.ttc",    # Yu Gothic (Japanese)
        _WINDOWS_FONTS / "meiryo.ttc",     # Meiryo (Japanese)
        _WINDOWS_FONTS / "malgun.ttf",     # Malgun Gothic (Korean)
        _WINDOWS_FONTS / "gulim.ttc",      # Gulim (Korean)
        _WINDOWS_FONTS / "simsun.ttc",     # SimSun
        _WINDOWS_FONTS / "simhei.ttf",     # SimHei
        _WINDOWS_FONTS / "NotoSansCJK-Regular.ttc",
    ),
    "darwin": (
        Path("/System/Library/Fonts/PingFang.ttc"),
        Path("/System/Library/Fonts/Hiragino Sans GB.ttc"),
        Path("/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc"),
        Path("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc"),
        Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
        Path("/System/Library/Fonts/STHeiti Light.ttc"),
        Path("/System/Library/Fonts/STHeiti Medium.ttc"),
        Path("/System/Library/Fonts/Supplemental/Heiti TC.ttc"),
        Path("/System/Library/Fonts/Supplemental/Songti.ttc"),
        Path("/Library/Fonts/Arial Unicode.ttf"),
        _HOME / "Library/Fonts/NotoSansCJK-Regular.ttc",
    ),
    "linux": (
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
        Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKtc-Regular.otf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKjp-Regular.otf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKkr-Regular.otf"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf"),
        Path("/usr/share/fonts/opentype/source-han-sans/SourceHanSansTC-Regular.otf"),
        Path("/usr/share/fonts/opentype/source-han-sans/SourceHanSansJP-Regular.otf"),
        Path("/usr/share/fonts/opentype/source-han-sans/SourceHanSansKR-Regular.otf"),
        Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"),
        Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"),
        Path("/usr/share/fonts/wenquanyi/wqy-zenhei/wqy-zenhei.ttc"),
        Path("/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"),
        Path("/usr/share/fonts/truetype/droid/DroidSansFallback.ttf"),
        Path("/usr/share/fonts/truetype/arphic/uming.ttc"),
        Path("/usr/share/fonts/truetype/arphic/ukai.ttc"),
        Path("/run/host/fonts/NotoSansCJK-Regular.ttc"),
    ),
}

# Directories scanned when no exact path matched.  Covers distro packages,
# user-installed fonts, and the host font roots exposed inside Flatpak.
_CJK_FONT_DIRS = {
    "win32": (_WINDOWS_FONTS,),
    "darwin": (
        Path("/System/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
        Path("/Library/Fonts"),
        _HOME / "Library/Fonts",
    ),
    "linux": (
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        _HOME / ".fonts",
        _HOME / ".local/share/fonts",
        Path("/run/host/fonts"),
        Path("/run/host/user-fonts"),
        Path("/var/lib/flatpak/exports/share/fonts"),
        _HOME / ".local/share/flatpak/exports/share/fonts",
    ),
}

# Filename fragments that suggest a CJK-capable face, most specific first.
# They only order candidates; coverage is always verified by rendering.
_CJK_NAME_HINTS = (
    "notosanscjk", "sourcehansans", "sourcehan", "notosanstc", "notosanssc",
    "notosansjp", "notosanskr", "notosans", "wenquanyi", "wqy", "droid",
    "uming", "ukai", "pingfang", "hiragino", "stheiti", "heiti", "songti",
    "jhenghei", "yahei", "malgun", "meiryo", "yugoth", "msgothic", "simhei",
    "simsun", "nanum", "gulim", "batang", "cjk", "hans", "hant", "han",
    "hei", "ming", "kai", "gothic", "mincho",
)
# Per-script hints, checked before the generic ones, so zh-TW gets a TC face,
# Japanese a JP face and Korean a KR face when several are installed.
_SCRIPT_HINTS = {
    "zh": ("tc", "tw", "hant", "pingfang", "jhenghei", "yahei", "simsun",
           "uming", "ukai", "hei", "ming", "kai", "song"),
    "ja": ("jp", "japan", "hiragino", "meiryo", "yugoth", "msgothic",
           "gothic", "mincho"),
    "ko": ("kr", "korea", "malgun", "gothicneo", "nanum", "gulim", "batang"),
}

# script -> verified font path (or None); filled once per script per process.
_CJK_FONT_PATHS = {}


def _platform_key():
    """Which candidate table applies: "win32", "darwin" or "linux" (all Unix)."""
    if sys.platform == "win32":
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    return "linux"


def _name_rank(name, script=None):
    """Sort key for a font file name: script-specific matches first.

    A TC face is preferred for Chinese, a JP face for Japanese and a KR face
    for Korean; unmarked CJK names (NotoSansCJK-Regular.ttc) come next.  The
    rank is only a hint - every candidate still has its coverage verified.
    """
    lowered = name.lower()
    for rank, hint in enumerate(_SCRIPT_HINTS.get(script or "", ())):
        if hint in lowered:
            return (0, rank)
    for rank, hint in enumerate(_CJK_NAME_HINTS):
        if hint in lowered:
            return (1, rank)
    return (1, len(_CJK_NAME_HINTS))


@lru_cache(maxsize=1)
def _bundled_font_file():
    """The bundled pan-CJK face, or None when assets/fonts does not ship it.

    Cached: this is a filesystem lookup consulted for every uncached font
    configuration, never per frame.  Tests that move ``config.ASSETS_DIR``
    clear the cache.
    """
    path = Path(config.ASSETS_DIR) / "fonts" / BUNDLED_FONT_FILE
    try:
        return path if path.is_file() else None
    except OSError:
        return None


def _asset_rank(name, script=None):
    """Sort key for a drop-in font file: the bundled default goes last.

    assets/fonts holds both the shipped face and anything the user drops in.
    Ranking the bundled file last means a user-supplied font always wins the
    CJK probe, whatever its name.
    """
    if name.lower() in _BUNDLED_FONT_NAMES:
        return (2, 0)
    return _name_rank(name, script)


def _asset_font_files(script=None):
    """User-supplied font files in assets/fonts, best CJK candidate first.

    Any *.ttf/*.otf/*.ttc is eligible, so a user can drop in Noto Sans CJK
    under any name; CJK-looking names are merely probed first.  The bundled
    default face is ranked last so it never shadows a user's own font.
    """
    folder = Path(config.ASSETS_DIR) / "fonts"
    try:
        entries = [entry for entry in folder.iterdir()
                   if entry.is_file() and entry.suffix.lower() in _FONT_SUFFIXES]
    except OSError:
        return ()
    entries.sort(key=lambda path: (_asset_rank(path.name, script), path.name.lower()))
    return tuple(entries)


def _known_font_files(script=None):
    """Exact font paths for this platform, best script match first."""
    paths = _CJK_FONT_FILES.get(_platform_key(), ())
    return tuple(sorted(paths, key=lambda path: _name_rank(path.name, script)))


def _font_dirs():
    """Font roots scanned on this platform, including bundle locations."""
    dirs = list(_CJK_FONT_DIRS.get(_platform_key(), ()))
    if _platform_key() == "linux":
        # Snap and Flatpak apps keep fonts outside the host's /usr/share.
        for pattern in ("*/current/usr/share/fonts", "*/*/usr/share/fonts"):
            dirs.extend(Path("/snap").glob(pattern))
    return tuple(dirs)


@lru_cache(maxsize=1)
def _scanned_font_files():
    """Font files found under the standard font directories (cached).

    Bounded by depth and entry count so a huge or looping font tree cannot
    stall startup, and cached so the walk runs at most once per process.
    """
    found = []
    seen = 0
    for root in _font_dirs():
        root = Path(root)
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for folder, dirs, names in os.walk(root):
            if len(Path(folder).parts) - base_depth >= _MAX_FONT_DIR_DEPTH:
                dirs[:] = []       # stop descending, still collect this folder
            for name in names:
                seen += 1
                if seen > _MAX_FONT_FILES_SEEN:
                    return tuple(found)
                if Path(name).suffix.lower() in _FONT_SUFFIXES:
                    found.append(Path(folder) / name)
    return tuple(found)


def _candidate_files(script=None):
    """Every font file worth probing for ``script``, best candidate first."""
    seen = set()

    def fresh(paths):
        for path in paths:
            key = str(path).lower()
            if key not in seen:
                seen.add(key)
                yield path

    # Assets and exact paths are cheap; the directory walk is deferred until
    # the caller actually asks for more candidates (i.e. those all failed).
    yield from fresh(_asset_font_files(script))
    yield from fresh(_known_font_files(script))
    scanned = sorted(_scanned_font_files(),
                     key=lambda path: (_name_rank(path.name, script), str(path).lower()))
    yield from fresh(scanned)


def _surface_bytes(surface):
    """Raw RGBA pixels of ``surface`` (tobytes replaced the old tostring)."""
    to_bytes = getattr(pygame.image, "tobytes", None)
    return to_bytes(surface, "RGBA") if to_bytes else pygame.image.tostring(surface, "RGBA")


def _glyph_signature(font, char):
    """Size and pixels of one rendered glyph, or None if it cannot render."""
    try:
        surface = font.render(char, True, (255, 255, 255))
    except (pygame.error, ValueError):
        return None
    return surface.get_size(), _surface_bytes(surface)


def _has_glyph(font, char):
    """Whether ``font`` draws ``char`` instead of SDL_ttf's .notdef tofu box.

    SDL_ttf reports metrics even for missing characters and silently draws the
    box, so metrics() cannot be trusted; compare the rendered pixels with a
    private-use code point no real font maps.
    """
    missing = _glyph_signature(font, _MISSING_GLYPH)
    if missing is None:
        return False
    return _glyph_signature(font, char) != missing


def _font_covers(path, script=None):
    """Whether the font file at ``path`` loads and draws the script's glyphs.

    Every failure mode means "not usable": a missing or truncated file, an
    unsupported format, a collection SDL_ttf cannot open, or a face without
    the script's characters.  Callers then try the next candidate.
    """
    try:
        font = pygame.font.Font(str(path), _PROBE_SIZE)
    except (OSError, pygame.error, ValueError):
        return False
    sample = _SCRIPT_SAMPLES.get(script, _SCRIPT_SAMPLES[None])
    return all(_has_glyph(font, char) for char in sample)


def _discover_cjk_font(script=None):
    """A verified CJK-capable font file for ``script``, or None.

    The answer is cached for the process: each probe opens and renders a font
    file, so this must never repeat per frame or per draw call.  ``None`` is a
    valid cached answer (no font installed) and leads to the SysFont stack.
    """
    if script in _CJK_FONT_PATHS:
        return _CJK_FONT_PATHS[script]
    found = None
    probes = 0
    for path in _candidate_files(script):
        if not path.is_file():
            continue
        if probes >= _MAX_FONT_PROBES:
            break
        probes += 1
        if _font_covers(path, script):
            found = path
            break
    _CJK_FONT_PATHS[script] = found
    return found


def _font_from_file(path, size, bold=False):
    """Load one font file; synthetic bold keeps ``kind="bold"`` looking right."""
    font = pygame.font.Font(str(path), size)
    if bold:
        font.set_bold(True)
    return font


def _system_font(names, size, bold):
    """The first available system font from a comma separated list of names.

    pygame warns when none of the names exists; the built-in font is a fine
    fallback and the warning would repeat for every new font size.
    """
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return pygame.font.SysFont(names, size, bold=bold)


@lru_cache(maxsize=1024)
def _cjk_script_cached(text):
    if any("\u3040" <= c <= "\u30ff" for c in text):          # kana
        return "ja"
    if any("\uac00" <= c <= "\ud7af" or "\u1100" <= c <= "\u11ff" for c in text):  # Hangul
        return "ko"
    if any("\u3400" <= c <= "\u9fff" for c in text):          # CJK ideographs
        return "zh"
    return None


def _cjk_script(text):
    """The script actually present in ``text``: "ja", "ko", "zh" or None.

    Used to pick a font by glyph rather than by the active language, so native
    language names stay readable even while the interface is in English.
    Strings are immutable, so the per-character scan is memoized: the HUD asks
    the same labels every frame.
    """
    if not isinstance(text, str):
        return None
    return _cjk_script_cached(text)


def _needs_cjk_font(text):
    """Whether ``text`` contains CJK glyphs and needs pan-CJK face routing."""
    return _cjk_script(text) is not None


def _drop_in_font(kind):
    """The user-supplied face for ``kind`` in assets/fonts, or None."""
    path = Path(config.ASSETS_DIR) / "fonts" / _FONT_CHOICES[kind][0]
    try:
        return path if path.is_file() else None
    except OSError:
        return None


def _mono_system_path(names):
    """The first installed monospace family in ``names``, or None."""
    for name in names.split(","):
        try:
            path = pygame.font.match_font(name.strip())
        except pygame.error:
            return None
        if path:
            return path
    return None


def _load_font(kind, size, use_cjk, script, language):
    """Open the best face for one cache entry (never called per frame).

    Precedence: user drop-in -> glyph-verified CJK file (which includes the
    bundled face and any other file in assets/fonts) -> bundled default face
    -> system stack.  The system stack is therefore only reached when the
    bundled face is missing or cannot be opened.
    """
    from .i18n import CJK_FALLBACK_FONTS, CJK_FONTS

    pixel_size = px(size)          # pygame font sizes are pixels: scale once
    bold = kind == "bold"
    drop_in = _drop_in_font(kind)
    if drop_in is not None and not use_cjk:
        # A user face for this kind wins for ordinary text.  CJK text still
        # goes through glyph-verified discovery first: a Latin-only drop-in
        # must never reintroduce tofu.
        try:
            return pygame.font.Font(str(drop_in), pixel_size)
        except (OSError, pygame.error, ValueError):
            pass                   # a broken drop-in must not hide the default
    if use_cjk:
        # A verified font file draws CJK reliably; SysFont's name matching
        # misses many Linux/macOS installs and leaves tofu boxes.
        cjk_path = _discover_cjk_font(script)
        if cjk_path is not None:
            try:
                return _font_from_file(cjk_path, pixel_size, bold=bold)
            except (OSError, pygame.error, ValueError):
                # Verified at probe size, but an extreme size or a racing
                # file change must never crash the game: use the stack.
                pass
    _, sys_names = _FONT_CHOICES[kind]
    if kind == "mono" and not use_cjk and _mono_system_path(sys_names) is not None:
        # Formulas and the code editor align by column, so Latin mono text
        # keeps a real monospace face.  CJK mono text was already routed to
        # the pan-CJK face above, so no string is left glyphless.
        return _system_font(sys_names, pixel_size, bold=bold)
    bundled = _bundled_font_file()
    if bundled is not None:
        try:
            return _font_from_file(bundled, pixel_size, bold=bold)
        except (OSError, pygame.error, ValueError):
            pass
    if use_cjk:
        # Script-specific face first, then the active language's face,
        # then a pan-CJK stack and the Latin fallbacks for formulas.
        # _cjk_script reports "zh" for ideographs while the font table
        # is keyed by locale ("zh-TW"); map it before the lookup.
        font_key = {"zh": "zh-TW"}.get(script or "", script or "")
        names = [CJK_FONTS.get(font_key, ""), CJK_FONTS.get(language, ""),
                 CJK_FALLBACK_FONTS]
        sys_names = ",".join(name for name in names if name) + "," + sys_names
    return _system_font(sys_names, pixel_size, bold=bold)


def get_font(size, kind="ui", *, cjk=False, script=None):
    """Font at a logical size (scaled to real pixels).

    ``script`` ("ja"/"ko"/"zh") is the glyph script, which may differ from the
    active language: the Settings screen shows all native language names while
    running in English.
    """
    from .i18n import CJK_LANGUAGES, preferences
    language = preferences().language
    use_cjk = cjk or (language in CJK_LANGUAGES and kind in ("ui", "bold"))
    key = (kind, size, language, use_cjk, script)
    font = _font_cache.get(key)
    if font is None:
        font = _load_font(kind, size, use_cjk, script, language)
        _font_cache[key] = font
    return font


_TEXT_CACHE_MAX = 512


def _render_text(raw_text, size, kind, color, translate):
    """Translate, sanitize, pick the font and render one text surface."""
    from .i18n import translate as _translate
    text = _translate(raw_text) if translate else raw_text
    text = safe_text(text)
    script = _cjk_script(text)
    return get_font(size, kind, cjk=script is not None, script=script).render(text, True, color)


@lru_cache(maxsize=_TEXT_CACHE_MAX)
def _text_surface(raw_text, size, kind, color, language, translate, scale):
    """One rendered text surface; UI labels repeat unchanged every frame.

    ``language`` and ``scale`` are part of the key (they choose the font)
    though the body only needs ``raw_text``, ``size``, ``kind``, ``color`` and
    ``translate``: a language switch or resize invalidates the entry.  A
    bounded LRU keeps memory flat while dynamic strings churn through it.
    """
    return _render_text(raw_text, size, kind, color, translate)


def clear_text_cache():
    """Forget cached rendered text (tests that swap fonts or the UI scale)."""
    _text_surface.cache_clear()


def draw_text(surface, text, pos, size=16, color=config.TEXT, kind="ui", anchor="topleft",
              translate=True):
    """Draw ``text``; UI strings are translated, verbatim text is not.

    ``translate=False`` is for player-authored text (input fields, custom
    names): such a string may happen to equal a catalog key, and must be shown
    exactly as the player typed it.  Fixed UI labels keep the default.
    """
    from .i18n import preferences
    # Plain strings keep their raw form as the cache key, so a repeated label
    # skips translation, font lookup and rendering in one dict hit.  Verbatim
    # text (a str subclass with different font meaning) and non-string values
    # take the direct path, as does an unhashable color.
    if type(text) is str and isinstance(color, tuple):
        img = _text_surface(text, size, kind, color, preferences().language,
                            translate, config.UI_SCALE)
    else:
        img = _render_text(text, size, kind, color, translate)
    rect = img.get_rect(**{anchor: pos})
    surface.blit(img, rect)
    return rect


def fit_text(text, max_width, size=16, kind="ui", translate=True):
    """`text` shortened with an ellipsis so it fits into `max_width` pixels.

    Used for labels that come from the outside (level names, uploader names)
    and must not spill out of their panel.  The cut is estimated first, so a
    long name does not need one font measurement per character.

    Pass ``translate=False`` for player-authored names so they are fitted, but
    never looked up in the translation catalog.  A value wrapped in
    :class:`~vector_drift.i18n.Verbatim` is also fitted verbatim, and the mark
    survives the ellipsis so an outer ``draw_text`` cannot translate it.
    """
    from .i18n import Verbatim, translate as _translate, verbatim

    is_raw = isinstance(text, Verbatim) or not translate
    text = safe_text(text)
    if translate and not is_raw:
        text = _translate(text)
    if max_width <= 0:
        return verbatim("") if is_raw else ""
    script = _cjk_script(text)
    font = get_font(size, kind, cjk=script is not None, script=script)
    width = font.size(text)[0]
    if width <= max_width:
        return verbatim(text) if is_raw else text
    ellipsis = "…"
    ellipsis_width = font.size(ellipsis)[0]
    if ellipsis_width > max_width:
        return verbatim("") if is_raw else ""
    keep = max(1, int(len(text) * max_width / width))
    trimmed = text[:keep]
    while trimmed and font.size(trimmed)[0] + ellipsis_width > max_width:
        trimmed = trimmed[:-1]
    while len(trimmed) < len(text) and font.size(text[:len(trimmed) + 1])[0] + ellipsis_width <= max_width:
        trimmed = text[:len(trimmed) + 1]
    result = trimmed + ellipsis
    return verbatim(result) if is_raw else result


def wrap_text(text, size, max_width, kind="ui", translate=True):
    """Split `text` into lines no wider than `max_width` real pixels (word wrap).

    A single word wider than `max_width` keeps a line of its own.  Pass
    ``translate=False`` when wrapping player-authored text verbatim.  A value
    wrapped in :class:`~vector_drift.i18n.Verbatim` is wrapped verbatim and its
    mark survives to each returned line, so drawing those lines stays verbatim.
    """
    from .i18n import Verbatim, translate as _translate, verbatim

    is_raw = isinstance(text, Verbatim) or not translate
    text = safe_text(text)
    if translate and not is_raw:
        text = _translate(text)
    script = _cjk_script(text)
    cjk = script is not None
    font = get_font(size, kind, cjk=cjk, script=script)
    lines, line = [], ""
    # CJK languages do not use spaces between words, so split them at
    # characters rather than returning one over-wide unbreakable line.
    words = list(text) if cjk else text.split()
    for word in words:
        trial = f"{line}{word}" if cjk or not line else f"{line} {word}"
        if line and font.size(trial)[0] > max_width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return [verbatim(line) for line in lines] if is_raw else lines


COIN_GOLD = (240, 190, 60)         # stand-in disc when a coin picture is missing


def _icon(key, side):
    """The picture for ``key`` at ``side`` x ``side`` real px.

    Without it: the drawn icon of a check-in / chest slot, else a plain gold disc.
    """
    from .image_assets import load_image
    img = load_image(key, size_px=(side, side))
    if img is None:
        from .reward_icons import fallback_icon
        img = fallback_icon(key, side)
    if img is None:
        img = pygame.Surface((side, side), pygame.SRCALPHA)
        pygame.draw.circle(img, COIN_GOLD, (side / 2, side / 2), side / 2)
    return img


_ROW_TEXT_MAX = 192
_row_text_cache: dict = {}


def _text_piece(font, text, color):
    """One rendered text piece of an icon row, cached: rows repeat every frame.

    Keyed by the font's identity with the font kept in the entry (a stub font
    may be unhashable, and keeping it alive keeps its id unique).
    """
    key = (id(font), text, color)
    hit = _row_text_cache.get(key)
    if hit is not None and hit[0] is font:
        return hit[1]
    img = font.render(text, True, color)
    if len(_row_text_cache) >= _ROW_TEXT_MAX:
        _row_text_cache.clear()
    _row_text_cache[key] = (font, img)
    return img


def draw_icon_row(surface, parts, pos, size=16, kind="bold", anchor="topleft", gap=5,
                  translate=True):
    """Draw text pieces and icons side by side, placed together by ``anchor``.

    ``parts`` holds ``(text, color)`` pairs and image keys (str) for icons,
    which are drawn at the font's height.  Returns the rect of the whole row.
    ``translate=False`` renders every text piece verbatim; use it when the row
    contains player-authored text instead of fixed UI labels.
    """
    if translate:
        from .i18n import translate as _translate
    else:
        _translate = lambda value: value
    script = None
    for part in parts:
        if not isinstance(part, str):
            script = _cjk_script(_translate(part[0]))
            if script:
                break
    font = get_font(size, kind, cjk=script is not None, script=script)
    side = font.get_height()
    pieces = [_icon(p, side) if isinstance(p, str)
              else _text_piece(font, str(_translate(p[0])), p[1]) for p in parts]
    space = px(gap)
    rect = pygame.Rect(0, 0, sum(s.get_width() for s in pieces) + space * (len(pieces) - 1),
                       max((s.get_height() for s in pieces), default=0))
    setattr(rect, anchor, pos)
    x = rect.x
    for s in pieces:
        surface.blit(s, s.get_rect(midleft=(x, rect.centery)))
        x += s.get_width() + space
    return rect


def draw_coins(surface, amount, pos, size=16, color=config.TEXT, icon=None, kind="bold",
               anchor="topleft"):
    """A coin picture followed by ``amount``; coin_2 (prices, rewards) unless ``icon``."""
    from .image_assets import COIN_TRADE
    from . import ui as _ui
    return _ui.draw_icon_row(surface, [icon or COIN_TRADE, (amount, color)], pos, size, kind, anchor)


def coin_price_parts(price, available, lead="Price", color=config.TEXT):
    """Icon row parts: ``lead`` and the price (coin_2), then what the player has (coin_1).

    The price turns red when the player can't afford it.
    """
    from .image_assets import COIN_BALANCE, COIN_TRADE
    return [(lead, color), COIN_TRADE, (price, config.DANGER if price > available else color),
            ("· You have", color), COIN_BALANCE, (available, color)]


def draw_panel_box(surface, rect, fill=config.PANEL_BG, edge=config.PANEL_EDGE, radius=4):
    pygame.draw.rect(surface, fill, rect, border_radius=px(radius))
    pygame.draw.rect(surface, edge, rect, width=max(1, px(1)), border_radius=px(radius))


class Button:
    """Flat button (VS Code style)."""
    STYLES = {
        "primary": (config.BUTTON_PRIMARY, config.BUTTON_PRIMARY_HOVER),
        "danger": (config.BUTTON_DANGER, config.BUTTON_DANGER_HOVER),
        "plain": (config.BUTTON_PLAIN, config.BUTTON_PLAIN_HOVER),
    }

    def __init__(self, rect, label, style="primary", font_size=18):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.style = style
        self.font_size = font_size
        self.enabled = True
        self.hover = False
        self.price = None           # coins it costs, shown after the label with coin_2
        self.price_short = False    # the player can't afford it: the price turns red

    def handle_event(self, event):
        """Return 'click', 'disabled' (clicked while disabled) or None."""
        if event.type == pygame.MOUSEMOTION:
            self.hover = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                return "click" if self.enabled else "disabled"
        return None

    def draw(self, surface):
        bg, hover_bg = self.STYLES[self.style]
        text_color = (255, 255, 255)
        if not self.enabled:
            bg, text_color = config.BUTTON_DISABLED, config.TEXT_FAINT
        elif self.hover:
            bg = hover_bg
        pygame.draw.rect(surface, bg, self.rect, border_radius=px(3))
        if not self.enabled:
            pygame.draw.rect(surface, config.PANEL_EDGE, self.rect, width=max(1, px(1)), border_radius=px(3))
        if self.price is None:
            from . import ui as _ui
            _ui.draw_text(surface, self.label, self.rect.center, self.font_size, text_color,
                      kind="bold", anchor="center")
            return
        from .image_assets import COIN_TRADE
        price_color = config.DANGER if self.price_short else text_color
        from . import ui as _ui
        _ui.draw_icon_row(surface, [(self.label, text_color), COIN_TRADE, (self.price, price_color)],
                      self.rect.center, self.font_size, anchor="center")








__all__ = ['BUNDLED_FONT_FILE', 'BUNDLED_FONT_LICENSE', 'Button', 'COIN_GOLD', '_FONT_CHOICES', '_font_cache', '_icon', 'coin_price_parts', 'config', 'draw_coins', 'draw_icon_row', 'draw_panel_box', 'draw_text', 'fit_text', 'get_font', 'px', 'pygame', 're', 'warnings', 'wrap_text']
