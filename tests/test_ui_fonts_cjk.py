"""CJK font discovery: assets win, per-script probing, safe fallbacks.

The font layer must never depend on which fonts happen to be installed on the
machine running the tests: directories and coverage checks are monkeypatched,
except for one smoke test that uses the real discovery (which finds the
bundled pan-CJK face shipped in assets/fonts).
"""

from pathlib import Path

import pygame
import pytest

from vector_drift import i18n, ui_fonts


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


def _font_file(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"placeholder, coverage is monkeypatched")
    return path


def test_user_asset_font_wins_over_system_file(monkeypatch, tmp_path):
    assets = tmp_path / "assets"
    user_font = _font_file(assets / "fonts" / "custom.ttf")
    system_font = _font_file(tmp_path / "system.ttc")
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", assets)
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {"linux": (system_font,)})
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {})
    monkeypatch.setattr(ui_fonts, "_platform_key", lambda: "linux")
    probed = []
    monkeypatch.setattr(ui_fonts, "_font_covers",
                        lambda path, script=None: probed.append(path) or True)

    assert ui_fonts._discover_cjk_font("zh") == user_font
    assert probed == [user_font]


def test_cjk_named_asset_is_probed_before_other_assets(monkeypatch, tmp_path):
    fonts = tmp_path / "assets" / "fonts"
    plain = _font_file(fonts / "ui.ttf")
    named = _font_file(fonts / "NotoSansCJK-Regular.ttc")
    (fonts / "readme.txt").write_text("not a font")
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {})
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {})
    probed = []
    monkeypatch.setattr(ui_fonts, "_font_covers",
                        lambda path, script=None: probed.append(path) or path == named)

    assert ui_fonts._discover_cjk_font("ja") == named
    assert probed[0] == named          # CJK-looking name before the plain one
    assert plain not in probed        # stopped at the first verified face


def test_latin_only_asset_is_skipped(monkeypatch, tmp_path):
    assets = tmp_path / "assets"
    latin = _font_file(assets / "fonts" / "ui.ttf")
    system_font = _font_file(tmp_path / "NotoSansCJKtc-Regular.otf")
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", assets)
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {"linux": (system_font,)})
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {})
    monkeypatch.setattr(ui_fonts, "_platform_key", lambda: "linux")
    probed = []

    def covers(path, script=None):
        probed.append(path)
        return path == system_font

    monkeypatch.setattr(ui_fonts, "_font_covers", covers)

    assert ui_fonts._discover_cjk_font("zh") == system_font
    assert latin in probed            # the Latin-only asset was tried and rejected


@pytest.mark.parametrize("script, suffix", [("zh", "tc"), ("ja", "jp"), ("ko", "kr")])
def test_script_specific_font_is_resolved(monkeypatch, tmp_path, script, suffix):
    paths = [_font_file(tmp_path / f"NotoSansCJK{part}-Regular.otf")
             for part in ("tc", "jp", "kr")]
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "missing")
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {"linux": tuple(paths)})
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {})
    monkeypatch.setattr(ui_fonts, "_platform_key", lambda: "linux")
    probed = []

    def covers(path, script_arg=None):
        probed.append((path.name, script_arg))
        return path.name == f"NotoSansCJK{suffix}-Regular.otf"

    monkeypatch.setattr(ui_fonts, "_font_covers", covers)

    expected = tmp_path / f"NotoSansCJK{suffix}-Regular.otf"
    assert ui_fonts._discover_cjk_font(script) == expected
    assert probed[0] == (expected.name, script)
    assert {probed_script for _name, probed_script in probed} == {script}


def test_missing_everything_returns_none(monkeypatch, tmp_path):
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "missing")
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {})
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {})

    assert ui_fonts._discover_cjk_font("ja") is None


def test_discovery_is_cached_per_script(monkeypatch, tmp_path):
    font = _font_file(tmp_path / "face.ttf")
    monkeypatch.setattr(ui_fonts, "_candidate_files", lambda script=None: iter([font]))
    probes = []
    monkeypatch.setattr(ui_fonts, "_font_covers",
                        lambda path, script=None: probes.append(script) or True)

    assert ui_fonts._discover_cjk_font("zh") == font
    assert ui_fonts._discover_cjk_font("zh") == font
    assert probes == ["zh"]           # the second call is a cache hit


def test_probe_count_is_bounded(monkeypatch, tmp_path):
    files = [_font_file(tmp_path / f"face{index}.ttf")
             for index in range(ui_fonts._MAX_FONT_PROBES + 5)]
    monkeypatch.setattr(ui_fonts, "_candidate_files", lambda script=None: iter(files))
    probes = []
    monkeypatch.setattr(ui_fonts, "_font_covers",
                        lambda path, script=None: probes.append(path) or False)

    assert ui_fonts._discover_cjk_font("zh") is None
    assert len(probes) == ui_fonts._MAX_FONT_PROBES


def test_scan_is_deferred_when_an_asset_matches(monkeypatch, tmp_path):
    assets = tmp_path / "assets"
    user_font = _font_file(assets / "fonts" / "ui.ttf")
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", assets)
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_FILES", {})

    def fail():
        raise AssertionError("directory scan ran although an asset matched")

    monkeypatch.setattr(ui_fonts, "_scanned_font_files", fail)
    monkeypatch.setattr(ui_fonts, "_font_covers", lambda path, script=None: True)

    assert ui_fonts._discover_cjk_font("zh") == user_font


def test_directory_scan_finds_nested_font_files(monkeypatch, tmp_path):
    nested = tmp_path / "truetype" / "noto"
    nested.mkdir(parents=True)
    font = nested / "NotoSansCJK-Regular.ttc"
    font.write_bytes(b"placeholder")
    (nested / "OFL.txt").write_text("license")
    monkeypatch.setattr(ui_fonts, "_CJK_FONT_DIRS", {"linux": (tmp_path,)})
    monkeypatch.setattr(ui_fonts, "_platform_key", lambda: "linux")

    found = ui_fonts._scanned_font_files()

    assert font in found
    assert all(path.suffix.lower() in ui_fonts._FONT_SUFFIXES for path in found)


def test_get_font_uses_discovered_file(monkeypatch, pygame_display):
    real_font = pygame.font.Font(None, 12)
    calls = []
    monkeypatch.setattr(ui_fonts, "_discover_cjk_font", lambda script=None: Path("chosen.ttc"))
    monkeypatch.setattr(ui_fonts, "_bundled_font_file", lambda: None)   # exercise discovery
    monkeypatch.setattr(ui_fonts, "_font_from_file",
                        lambda path, size, bold=False: calls.append((path, size, bold)) or real_font)

    assert ui_fonts.get_font(16, "ui", cjk=True, script="ko") is real_font
    assert calls and calls[0][0] == Path("chosen.ttc")
    assert calls[0][2] is False        # only "bold" asks for synthetic bold


def test_get_font_falls_back_to_system_stack(monkeypatch, pygame_display):
    monkeypatch.setattr(ui_fonts, "_discover_cjk_font", lambda script=None: None)
    monkeypatch.setattr(ui_fonts, "_bundled_font_file", lambda: None)
    used = []
    real_system_font = ui_fonts._system_font
    monkeypatch.setattr(ui_fonts, "_system_font",
                        lambda names, size, bold: used.append((names, bold))
                        or real_system_font(names, size, bold))

    ui_fonts.get_font(18, "bold", cjk=True, script="ja")

    assert used and used[0][1] is True
    assert used[0][0].split(",")[0] == i18n.CJK_FONTS["ja"].split(",")[0]


def test_non_cjk_text_never_runs_discovery(monkeypatch, pygame_display):
    def fail(script=None):
        raise AssertionError("discovery must not run for non-CJK text")

    monkeypatch.setattr(ui_fonts, "_discover_cjk_font", fail)

    assert ui_fonts.get_font(14, "ui") is not None


def test_has_glyph_distinguishes_real_glyph_from_tofu(pygame_display):
    font = pygame.font.Font(pygame.font.get_default_font(), 16)

    assert ui_fonts._has_glyph(font, "A")
    assert not ui_fonts._has_glyph(font, "漢")


def test_font_covers_rejects_unreadable_file(pygame_display, tmp_path):
    broken = tmp_path / "broken.ttf"
    broken.write_bytes(b"this is not a font")

    assert ui_fonts._font_covers(broken, "zh") is False
    assert ui_fonts._font_covers(tmp_path / "missing.ttf", "zh") is False


def test_asset_font_files_missing_dir_is_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(ui_fonts.config, "ASSETS_DIR", tmp_path / "none")

    assert ui_fonts._asset_font_files("zh") == ()


def test_real_system_discovery_returns_a_loadable_font(pygame_display):
    path = ui_fonts._discover_cjk_font("zh")
    if path is None:
        pytest.skip("no CJK font installed on this machine")
    font = pygame.font.Font(str(path), 16)
    assert font.get_height() > 0
    assert ui_fonts._has_glyph(font, "漢")
