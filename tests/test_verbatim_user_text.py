"""Player-authored text must be displayed verbatim, never through the catalog.

A word such as "obstacle" is both a level-editor palette label and a perfectly
valid thing for a player to type into a name field or a search box.  The draw
helpers translate fixed UI strings, but they must not translate text that came
from the player.
"""

import pygame
import pytest

from vector_drift import config, i18n
from vector_drift.ui_fonts import draw_icon_row, draw_text, fit_text, wrap_text
from vector_drift.ui_input import TextInput


@pytest.fixture(autouse=True)
def fonts_ready():
    if not pygame.font.get_init():
        pygame.font.init()


@pytest.fixture
def chinese(monkeypatch, tmp_path):
    prefs = i18n.LanguagePreferences(
        tmp_path / "settings.json", system_locale=lambda: "zh_TW")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    assert i18n.translate("obstacle") == "障礙物"   # the collision is real
    return prefs


def _raw_render(text, size=15, kind="ui", color=config.TEXT):
    from vector_drift.ui_fonts import _cjk_script, get_font
    script = _cjk_script(text)
    return get_font(size, kind, cjk=script is not None, script=script).render(text, True, color)


def test_draw_text_renders_player_text_verbatim(chinese):
    surface = pygame.Surface((320, 40), pygame.SRCALPHA)
    surface.fill(config.BG)
    draw_text(surface, "obstacle", (10, 20), 15, config.TEXT,
              anchor="midleft", translate=False)

    expected = pygame.Surface((320, 40), pygame.SRCALPHA)
    expected.fill(config.BG)
    img = _raw_render("obstacle")
    expected.blit(img, img.get_rect(midleft=(10, 20)))
    assert pygame.image.tobytes(surface, "RGBA") == pygame.image.tobytes(expected, "RGBA")


def test_draw_text_still_translates_ui_labels(chinese):
    surface = pygame.Surface((320, 40), pygame.SRCALPHA)
    surface.fill(config.BG)
    draw_text(surface, "obstacle", (10, 20), 15, config.TEXT, anchor="midleft")

    expected = pygame.Surface((320, 40), pygame.SRCALPHA)
    expected.fill(config.BG)
    img = _raw_render("障礙物")
    expected.blit(img, img.get_rect(midleft=(10, 20)))
    assert pygame.image.tobytes(surface, "RGBA") == pygame.image.tobytes(expected, "RGBA")


def test_other_helpers_can_skip_translation(chinese, monkeypatch):
    calls = []
    real = i18n.translate

    def spy(text):
        calls.append(text)
        return real(text)

    monkeypatch.setattr(i18n, "translate", spy)
    surface = pygame.Surface((320, 40), pygame.SRCALPHA)

    fit_text("obstacle", 200, translate=False)
    wrap_text("obstacle", 15, 200, translate=False)
    draw_icon_row(surface, [("obstacle", config.TEXT)], (0, 0), translate=False)

    assert "obstacle" not in calls


def test_verbatim_marker_survives_fit_and_wrap(chinese):
    from vector_drift.i18n import Verbatim, verbatim

    value = verbatim("obstacle")
    assert i18n.translate(value) == "obstacle"
    assert isinstance(i18n.translate(value), Verbatim)

    fitted = fit_text(value, 200)
    assert fitted == "obstacle"
    assert isinstance(fitted, Verbatim)

    trimmed = fit_text(value, 20)
    assert isinstance(trimmed, Verbatim)
    assert i18n.translate(trimmed) == trimmed

    lines = wrap_text(value, 15, 200)
    assert lines == ["obstacle"]
    assert all(isinstance(line, Verbatim) for line in lines)


def test_nested_fit_and_wrap_stay_verbatim(chinese, monkeypatch):
    from vector_drift.i18n import Verbatim

    seen = []
    real = i18n.translate

    def spy(text):
        result = real(text)
        seen.append((text, result))
        return result

    monkeypatch.setattr(i18n, "translate", spy)
    surface = pygame.Surface((320, 40), pygame.SRCALPHA)

    def assert_only_noops():
        assert seen
        for source, result in seen:
            assert isinstance(source, Verbatim)
            assert result == source

    # The common draw_text(fit_text(...)) pattern: neither layer may translate.
    draw_text(surface, fit_text("obstacle", 200, translate=False), (0, 0))
    assert_only_noops()

    # wrap_text(..., translate=False) must also survive an outer draw_text.
    seen.clear()
    draw_text(surface, wrap_text("obstacle", 15, 200, translate=False)[0], (0, 0))
    assert_only_noops()


def test_verbatim_or_keeps_player_value_but_translates_fallback(chinese):
    from vector_drift.i18n import Verbatim, verbatim_or

    assert verbatim_or("obstacle", "Community") == "obstacle"
    assert isinstance(verbatim_or("obstacle", "Community"), Verbatim)
    fallback = verbatim_or("", "Community")
    assert fallback == "社群"        # catalog fallback, not a player name
    assert not isinstance(fallback, Verbatim)


def test_overlay_card_translates_fixed_values_but_not_player_text(chinese, monkeypatch):
    from vector_drift.i18n import verbatim
    from vector_drift.scenes import base

    seen = []
    real = i18n.translate

    def spy(text):
        result = real(text)
        seen.append((text, result))
        return result

    monkeypatch.setattr(i18n, "translate", spy)
    base.draw_overlay_card(
        pygame.Surface((config.WINDOW_W, config.WINDOW_H)), None,
        "TITLE", config.TEXT,
        [("Last result", "TIME UP"), ("Fx", verbatim("obstacle"))],
    )
    assert any(src == "TIME UP" and out == "時間到" for src, out in seen)
    assert not any(src == "obstacle" and out == "障礙物" for src, out in seen)


def test_text_input_draws_typed_text_verbatim(chinese, monkeypatch):
    import vector_drift.ui_input as ui_input

    seen = []

    def fake_draw_text(surface, text, pos, size, color, **kwargs):
        seen.append((text, kwargs.get("translate", True)))

    monkeypatch.setattr(ui_input, "draw_text", fake_draw_text)
    field = TextInput((0, 0, 200, 30), placeholder="new name")
    field.set_text("obstacle")
    field.draw(pygame.Surface((200, 30), pygame.SRCALPHA))
    assert seen == [("obstacle", False)]

    # The placeholder is a fixed UI hint, so it keeps being translated.
    seen.clear()
    field.set_text("")
    field.draw(pygame.Surface((200, 30), pygame.SRCALPHA))
    assert seen == [("new name", True)]


def test_auth_text_input_draws_typed_text_verbatim(chinese, monkeypatch):
    import vector_drift.scenes.auth as auth_module

    seen = []

    def fake_draw_text(surface, text, pos, size, color, **kwargs):
        seen.append((text, kwargs.get("translate", True)))

    monkeypatch.setattr(auth_module, "draw_text", fake_draw_text)
    field = auth_module._TextInput((0, 0, 200, 30), "Email")
    field.text = "obstacle"
    field.draw(pygame.Surface((200, 30), pygame.SRCALPHA))
    assert seen == [("obstacle", False)]

    # Password masking never translates either; the empty placeholder does.
    seen.clear()
    field.text = ""
    field.active = True
    field.draw(pygame.Surface((200, 30), pygame.SRCALPHA))
    assert seen == [("Email", True)]


@pytest.mark.usefixtures("pygame_display")
def test_level_editor_name_field_keeps_typed_name_verbatim(chinese, monkeypatch):
    from vector_drift.i18n import Verbatim
    import vector_drift.scenes.level_editor as level_editor_module
    from vector_drift.scenes.level_editor import LevelEditorScene
    from tests.test_level_editor import _Manager

    drawn = []
    real_draw = level_editor_module.draw_text

    def spy(surface, text, pos, *args, **kwargs):
        drawn.append(text)
        return real_draw(surface, text, pos, *args, **kwargs)

    monkeypatch.setattr(level_editor_module, "draw_text", spy)

    editor = LevelEditorScene(_Manager())
    editor.naming = True
    editor.name_buffer = "obstacle"
    editor.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))

    # The naming box label carries the typed name, so it must be marked
    # verbatim and still show the player's spelling, not a catalog hit.
    labels = [text for text in drawn if "obstacle_" in str(text)]
    assert labels
    assert all(isinstance(text, Verbatim) for text in labels)
    assert any(str(text).startswith("名稱") and "obstacle_" in str(text)
               for text in labels)


def test_ai_answer_width_uses_verbatim_formulas(chinese):
    from vector_drift.i18n import verbatim
    from vector_drift.scenes.game_ui import GameUIMixin
    from vector_drift.ui_fonts import _cjk_script, get_font

    measure = GameUIMixin._ai_text_width   # the method does not use self

    def width(value, size=15, kind="mono"):
        script = _cjk_script(value)
        return get_font(size, kind, cjk=script is not None, script=script).size(value)[0]

    # A player formula that collides with a catalog key keeps its own width.
    assert measure(None, verbatim("obstacle"), 15, "mono") == width("obstacle")
    # Fixed UI values keep being measured after translation.
    assert measure(None, "obstacle", 15, "mono") == width("障礙物")


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_player_text_survives_language_switch(chinese, language):
    from vector_drift.i18n import Verbatim, verbatim

    typed = verbatim("obstacle")
    assert isinstance(i18n.set_language(language), bool)
    assert i18n.current_language() == language

    # The player's spelling is identical in every language ...
    assert i18n.translate(typed) == "obstacle"
    assert isinstance(i18n.translate(typed), Verbatim)
    surface = pygame.Surface((320, 40), pygame.SRCALPHA)
    fitted = fit_text(typed, 200)
    assert isinstance(fitted, Verbatim)
    draw_text(surface, fitted, (0, 0))
    draw_text(surface, typed, (0, 0))

    # ... while the fixed UI label follows the selected catalog.
    expected = i18n._CATALOGS[language]["obstacle"]
    assert expected != "obstacle"
    assert i18n.translate("obstacle") == expected


@pytest.mark.parametrize("message", [
    'Imported “obstacle” into your Block Workshop.',
    'Imported “obstacle” into your custom levels.',
    'Saved “obstacle”.',
    'Deleted “obstacle”.',
    'A function called “obstacle” already exists in your library.',
    'A level named "obstacle" already exists in your library.',
    'Editing “obstacle” — a local copy. Save re-publishes your upload.',
    'uploaded by obstacle',
    'Name: obstacle_',
    'Name updated to "obstacle".',
    "Unknown symbol 'obstacle'",
    "Unexpected token 'obstacle'",
    "Function 'obstacle' requires at least one argument",
    "Invalid number of arguments for 'obstacle'",
    'Cannot import: obstacle',
    'Formula error: obstacle',
])
def test_status_templates_translate_fixed_text_but_not_player_name(chinese, message):
    """The catalog templates translate the wrapper, not the captured name.

    Status/message strings are composed with f-strings throughout the app.
    Their fixed wording must follow the selected language, while any player
    name or formula token embedded in them stays exactly as typed.
    """
    result = i18n.translate(message)
    assert "obstacle" in result
    assert "障礙物" not in result
    assert result != message            # fixed UI around the name was translated
