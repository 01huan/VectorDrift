import pygame
import pytest

from vector_drift import config, ui

pytestmark = pytest.mark.usefixtures("pygame_display")


def test_ui_basic_functions():
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    font = ui.get_font(16, "ui")
    assert font is not None
    ui.draw_text(surface, "hello", (10, 10), 16, config.TEXT)
    lines = ui.wrap_text("hello world " * 5, 16, 100)
    assert isinstance(lines, list)
    ui.draw_panel_box(surface, pygame.Rect(0, 0, 50, 50))
    ui.draw_squiggle(surface, 0, 50, 20)
    span = ui.error_span("abc def", 4)
    assert isinstance(span, tuple)
    # clipboard roundtrip (may be unavailable)
    try:
        ui.clipboard_put("x")
        assert ui.clipboard_get() in ("x", "")
    except Exception:
        pass
    # highlight
    assert ui.highlight("Fx = 2x + y") is not None
    # icon surfaces
    for name in ("play", "stop", "grid", "chev_left", "chev_right", "lock", "check"):
        img = ui.icon_surface(name, 16, config.TEXT)
        assert img is not None
    # button
    btn = ui.Button((0, 0, 60, 30), "Click", style="primary")
    assert btn.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(5, 5))) is None
    assert btn.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5))) == "click"
    btn.draw(surface)
    btn.enabled = False
    btn.draw(surface)
    # icon button
    ib = ui.IconButton((0, 0, 30, 30), "play", style="circle")
    ib.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(5, 5)))
    assert ib.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5))) == "click"
    ib.draw(surface)
    ib.enabled = False
    ib.draw(surface)
    # _dim
    assert ui._dim(config.TEXT) is not None


def test_repeated_text_is_rendered_once(monkeypatch):
    """draw_text caches rendered labels: the HUD redraws the same strings every frame."""
    from vector_drift import ui_fonts

    ui_fonts.clear_text_cache()
    fonts = []
    real = ui_fonts.get_font

    def counting_font(*args, **kwargs):
        fonts.append(real(*args, **kwargs))
        return fonts[-1]

    monkeypatch.setattr(ui_fonts, "get_font", counting_font)
    surface = pygame.Surface((200, 40))
    ui_fonts.draw_text(surface, "Cached label", (4, 4), 16, config.TEXT)
    drawn = len(fonts)
    ui_fonts.draw_text(surface, "Cached label", (4, 4), 16, config.TEXT)
    assert len(fonts) == drawn          # the second draw was a cache hit
    ui_fonts.clear_text_cache()


# --- clipboard fallbacks -----------------------------------------------------------

def test_clipboard_wrappers_survive_an_unavailable_clipboard(monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise pygame.error("clipboard unavailable")

    monkeypatch.setattr(pygame.scrap, "get_text", unavailable, raising=False)
    monkeypatch.setattr(pygame.scrap, "put_text", unavailable, raising=False)
    assert ui.clipboard_get() == ""
    ui.clipboard_put("ignored")          # must not raise


def test_clipboard_wrappers_forward_the_text(monkeypatch):
    stored = {}
    monkeypatch.setattr(pygame.scrap, "get_text", lambda: stored.get("text", ""), raising=False)
    monkeypatch.setattr(pygame.scrap, "put_text", lambda text: stored.update(text=text), raising=False)
    ui.clipboard_put("hello")
    assert stored["text"] == "hello"
    assert ui.clipboard_get() == "hello"


# --- the editor shows names the way the parser reads them -------------------------------
def _colors(text):
    return [(chunk, color) for chunk, color in ui.highlight(text) if not chunk.isspace()]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("ax", [("a", "ident"), ("x", "var")]),
        ("2xy", [("2", "num"), ("xy", "var")]),
        ("pix", [("pi", "ident"), ("x", "var")]),
        ("ysin(x)", [("y", "var"), ("sin", "ident"), ("(", "plain"), ("x", "var"), (")", "plain")]),
        ("x2", [("x", "var"), ("2", "num")]),
        ("log10(x)", [("log10", "ident"), ("(", "plain"), ("x", "var"), (")", "plain")]),
        ("x_y", [("x_y", "ident")]),
        ("AX", [("A", "ident"), ("X", "var")]),
    ],
)
def test_letters_are_colored_as_the_names_they_split_into(text, expected):
    kinds = {config.SYN_VARIABLE: "var", config.SYN_IDENT: "ident", config.SYN_NUMBER: "num",
             config.SYN_PLAIN: "plain"}
    assert [(chunk, kinds[color]) for chunk, color in _colors(text)] == expected


@pytest.mark.parametrize(
    "text, pos, underlined",
    [
        ("xyz", 2, "z"),                 # Unknown symbol 'z'
        ("ax + 1", 0, "a"),              # Unknown symbol 'a' (no parameters here)
        ("x2 + 1", 0, "x2"),             # Write 2x or x^2
        ("2e3", 1, "e3"),
        ("sinx", 0, "sin"),              # Use brackets: sin(x)
        ("ab(x + 1)", 0, "ab"),          # Unknown function 'ab'
        ("ab (x + 1)", 0, "ab"),
        ("log2(x)", 0, "log2"),
        ("x + )", 4, ")"),
    ],
)
def test_the_error_underline_covers_the_name_the_error_is_about(text, pos, underlined):
    start, end = ui.error_span(text, pos)
    assert text[start:end] == underlined


def test_underlines_match_the_parser_errors():
    from vector_drift.expr_parser import diagnose_expression

    for text, underlined in [("xyz", "z"), ("x2", "x2"), ("cotan(x)", "cotan"), ("2sinx", "sin")]:
        _expr, _error, pos = diagnose_expression(text)
        start, end = ui.error_span(text, pos)
        assert text[start:end] == underlined
