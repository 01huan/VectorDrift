"""The bundled pan-CJK face: shipped, licensed, covering every language.

These tests use the real font file in assets/fonts (it is part of the
delivery), never a system font: where the code would normally search the OS,
the search is either satisfied by the bundled file first or monkeypatched.
"""

from pathlib import Path
from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config, i18n, ui_fonts

BUNDLED = Path(config.ASSETS_DIR) / "fonts" / ui_fonts.BUNDLED_FONT_FILE
LICENSE = Path(config.ASSETS_DIR) / "fonts" / ui_fonts.BUNDLED_FONT_LICENSE


@pytest.fixture(autouse=True)
def fresh_font_state(monkeypatch):
    """Each test starts with empty discovery and font caches."""
    scanner = ui_fonts._scanned_font_files
    bundled = ui_fonts._bundled_font_file
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_PATHS", {})
    monkeypatch.setattr(ui_fonts, "_font_cache", {})
    scanner.cache_clear()
    bundled.cache_clear()
    yield
    scanner.cache_clear()
    bundled.cache_clear()


@pytest.fixture
def bundled_font(pygame_display):
    """The shipped face opened for glyph checks."""
    assert BUNDLED.is_file(), f"bundled font missing: {BUNDLED}"
    return pygame.font.Font(str(BUNDLED), 16)


# --- what is shipped --------------------------------------------------------

def test_the_bundled_font_and_its_license_are_shipped():
    assert BUNDLED.is_file()
    assert BUNDLED.stat().st_size > 1_000_000        # a real CJK face, not a stub
    assert LICENSE.is_file()
    text = LICENSE.read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in text
    assert "Version 1.1" in text


def test_the_bundled_font_is_a_single_loadable_face(bundled_font):
    assert bundled_font.get_height() > 0
    # One face, opened by pygame directly: it draws real CJK glyphs instead of
    # .notdef.  (pygame-ce also exposes Font.name; classic pygame does not.)
    assert ui_fonts._has_glyph(bundled_font, "漢")


# --- glyph coverage ---------------------------------------------------------

def test_bundled_font_covers_every_discovery_sample(bundled_font):
    # If the face lacked one sample, _discover_cjk_font would never accept it.
    for script, sample in ui_fonts._SCRIPT_SAMPLES.items():
        if script is None:
            continue
        assert all(ui_fonts._has_glyph(bundled_font, char) for char in sample), script


def test_bundled_font_covers_latin_and_every_language_name(bundled_font):
    for char in "AaZz09.,:+-=()[]{}<>%…·×：（）！？":
        assert ui_fonts._has_glyph(bundled_font, char), repr(char)
    for name in i18n.LANGUAGES.values():
        assert all(ui_fonts._has_glyph(bundled_font, char) for char in name if not char.isspace()), name


# --- resolution -------------------------------------------------------------

@pytest.mark.parametrize("language, sample", [
    ("en", "A"), ("zh-TW", "漢"), ("ja", "あ"), ("ko", "한"),
])
def test_bundled_font_resolves_for_every_language(monkeypatch, pygame_display, language, sample):
    monkeypatch.setattr(i18n, "_preferences", SimpleNamespace(language=language))
    monkeypatch.setattr(ui_fonts, "_drop_in_font", lambda kind: None)
    chosen = []
    real_from_file = ui_fonts._font_from_file

    def record(path, size, bold=False):
        chosen.append(Path(path))
        return real_from_file(path, size, bold)

    monkeypatch.setattr(ui_fonts, "_font_from_file", record)

    font = ui_fonts.get_font(16, "ui")

    assert chosen == [BUNDLED]
    assert ui_fonts._has_glyph(font, sample)


def test_bundled_face_wins_over_system_fonts(monkeypatch, tmp_path, pygame_display):
    # pygame_display: the probe opens the face with pygame.font, which must be
    # initialised; without it the result depended on which test ran first.
    system_font = tmp_path / "system.ttc"
    system_font.write_bytes(b"placeholder, never opened")
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {"linux": (system_font,)})
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {})
    monkeypatch.setattr(ui_fonts, "_platform_key", lambda: "linux")

    assert ui_fonts._discover_cjk_font("zh") == BUNDLED


def test_user_drop_in_wins_over_the_bundled_face(monkeypatch, tmp_path, pygame_display):
    # The face pygame ships with itself: a valid font that is not the bundled one.
    default_font = Path(pygame.__file__).parent / pygame.font.get_default_font()
    drop_in = tmp_path / "assets" / "fonts" / "ui.ttf"
    drop_in.parent.mkdir(parents=True)
    drop_in.write_bytes(default_font.read_bytes())
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "assets")
    # Pretend the bundled face is present, so the precedence is actually tested.
    monkeypatch.setattr(ui_fonts, "_bundled_font_file", lambda: BUNDLED)

    font = ui_fonts.get_font(16, "ui")

    assert ui_fonts._has_glyph(font, "A")
    assert not ui_fonts._has_glyph(font, "漢")     # the drop-in, not the pan-CJK face


def test_bundled_face_is_the_last_asset_candidate(monkeypatch, tmp_path):
    fonts = tmp_path / "assets" / "fonts"
    fonts.mkdir(parents=True)
    (fonts / ui_fonts.BUNDLED_FONT_FILE).write_bytes(b"bundled")
    user_font = fonts / "custom.ttf"
    user_font.write_bytes(b"user")
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "assets")

    candidates = ui_fonts._asset_font_files("zh")

    assert candidates == (user_font, fonts / ui_fonts.BUNDLED_FONT_FILE)


def test_missing_bundled_font_falls_back_without_crashing(monkeypatch, tmp_path, pygame_display):
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "empty")
    ui_fonts._bundled_font_file.cache_clear()

    # Latin text: the system stack (pygame's built-in face always exists).
    latin = ui_fonts.get_font(14, "ui")
    assert latin.render("A", True, (255, 255, 255)).get_width() > 0

    # CJK text: discovery finds nothing here either, so the SysFont stack runs.
    monkeypatch.setattr(ui_fonts, "_discover_cjk_font", lambda script=None: None)
    cjk = ui_fonts.get_font(14, "ui", cjk=True, script="ja")
    assert cjk.render("あ", True, (255, 255, 255)).get_height() > 0


def test_mono_keeps_monospace_but_cjk_mono_uses_the_pan_cjk_face(monkeypatch, pygame_display):
    used = []
    real_system_font = ui_fonts._system_font
    monkeypatch.setattr(ui_fonts, "_mono_system_path", lambda names: "installed-mono.ttf")
    monkeypatch.setattr(ui_fonts, "_system_font",
                        lambda names, size, bold: used.append(names)
                        or real_system_font(names, size, bold))

    assert ui_fonts.get_font(15, "mono") is not None
    assert used == [ui_fonts._FONT_CHOICES["mono"][1]]

    # CJK mono text is routed to a CJK-capable face before mono is considered.
    ui_fonts._font_cache.clear()
    chosen = []
    real_from_file = ui_fonts._font_from_file
    monkeypatch.setattr(ui_fonts, "_font_from_file",
                        lambda path, size, bold=False: chosen.append(Path(path))
                        or real_from_file(path, size, bold))
    font = ui_fonts.get_font(15, "mono", cjk=True, script="ja")
    assert chosen == [BUNDLED]
    assert ui_fonts._has_glyph(font, "あ")
