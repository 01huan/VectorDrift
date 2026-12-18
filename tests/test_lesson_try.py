"""Page 3 of the lesson: the player's own formulas on an empty map."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.physics import Outcome
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.game_layout import FLIGHT, SETUP
from vector_drift.scenes.lesson import LessonScene

pytestmark = pytest.mark.usefixtures("pygame_display")

DT = 1 / 30
START = (-7.0, 0.0)


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.screen = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    return manager


def _open(manager=None):
    manager = manager or _manager()
    scene = LessonScene(manager, 2)
    manager.switch(scene)
    return scene


def _click(scene, pos):
    for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        scene.handle_event(pygame.event.Event(kind, button=1, pos=pos))


def _key(scene, key, unicode=""):
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode=unicode, scancode=0))


def _play(scene):
    """Click Play (or, in flight, Stop: it is the same button)."""
    _click(scene, scene.page.game.run_button.rect.center)


def _set(scene, fx, fy):
    game = scene.page.game
    game.editor.set_lines([fx, fy])
    game._on_text_change(game.editor)


def _until_stopped(scene, limit=40.0):
    game, t = scene.page.game, 0.0
    assert game.state == FLIGHT
    while game.state == FLIGHT and t < limit:
        scene.update(DT)
        t += DT
    assert game.state == SETUP
    return game.flight


def _draw(scene):
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene.draw(surface)
    return surface


# --- the editor -------------------------------------------------------------------------------
def test_the_editor_starts_with_the_page_s_formulas():
    game = _open().page.game
    assert game.editor.lines == ["-x", "-y"] and game.editor.enabled and game.run_button.enabled
    assert game.field.at(3.0, 2.0) == pytest.approx((-3.0, -2.0))


def test_typing_changes_the_field_and_redraws_the_arrows_at_once():
    scene = _open()
    game = scene.page.game
    layer, version = game.field_layer, game._field_version
    _click(scene, game.editor.text_area(0).midright)
    scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text="+1"))
    assert game.editor.lines[0] == "-x+1"
    assert game.field.at(3.0, 2.0) == pytest.approx((-2.0, -2.0))
    assert game.field_layer is not layer and game._field_version == version + 1


def test_the_map_shows_the_new_arrows():
    scene = _open()
    before = pygame.image.tobytes(_draw(scene).subsurface(scene.map_rect), "RGB")
    _set(scene, "y", "5")
    assert pygame.image.tobytes(_draw(scene).subsurface(scene.map_rect), "RGB") != before


def test_the_page_always_opens_with_its_own_formulas():
    scene = _open()
    _set(scene, "1", "2")
    _click(scene, scene.prev_button.rect.center)
    _click(scene, scene.next_button.rect.center)
    assert scene.page.game.editor.lines == ["-x", "-y"]


@pytest.mark.parametrize("fx, fy", [("2+", "0"), ("foo", "0"), ("0", "sin(x"), ("log(x)", "0"),
                                    ("0", "1/(x+7)")])
def test_an_invalid_formula_cannot_be_launched(fx, fy):
    """A formula with an error, or one that has no value at the start."""
    scene = _open()
    game = scene.page.game
    _set(scene, fx, fy)
    assert any(game.editor.errors) and not game.run_button.enabled
    _play(scene)
    _key(scene, pygame.K_RETURN, "\r")
    assert game.state == SETUP and game.flight is None
    _draw(scene)
    _set(scene, "-x", "-y")
    assert not any(game.editor.errors) and game.run_button.enabled


# --- flying -----------------------------------------------------------------------------------
def test_play_starts_from_rest_at_the_start():
    scene = _open()
    game = scene.page.game
    _play(scene)
    assert game.state == FLIGHT and game.flight.trail[0] == START
    assert (game.flight.vx, game.flight.vy) == (0.0, 0.0)
    assert not game.editor.enabled
    _draw(scene)


def test_the_flight_stops_after_20_seconds_and_the_ship_stays_there():
    scene = _open()
    game = scene.page.game
    _play(scene)
    flight = _until_stopped(scene)
    assert flight.outcome is Outcome.TIMEOUT and flight.time == pytest.approx(20.0)
    stopped = (flight.x, flight.y)
    for _ in range(60):
        scene.update(DT)
    assert game.flight is flight and (flight.x, flight.y) == stopped
    _draw(scene)


def test_the_next_play_starts_from_the_start_even_after_20_seconds():
    scene = _open()
    game = scene.page.game
    _set(scene, "0.01", "0")
    _play(scene)
    first = _until_stopped(scene)
    assert first.outcome is Outcome.TIMEOUT and first.x > START[0] + 1.0
    assert game.launch_pos == START
    _play(scene)
    assert game.flight is not first and game.flight.trail[0] == START and game.flight.time == 0.0
    assert game.flight.max_steps * game.flight.dt == pytest.approx(20.0)


@pytest.mark.parametrize("fx, fy, outcome", [("5", "0", Outcome.OUT_OF_BOUNDS),
                                             ("1", "0*sqrt(-1-x)", Outcome.DIVERGED)])
def test_leaving_the_map_or_diverging_ends_the_flight(fx, fy, outcome):
    scene = _open()
    game = scene.page.game
    _set(scene, fx, fy)
    _play(scene)
    assert _until_stopped(scene).outcome is outcome
    assert game.run_button.enabled and game.editor.enabled
    _play(scene)
    assert game.state == FLIGHT and game.flight.trail[0] == START


def test_stop_ends_the_flight_where_the_ship_is():
    scene = _open()
    game = scene.page.game
    _play(scene)
    for _ in range(15):
        scene.update(DT)
    _play(scene)                                    # the same button, now Stop
    assert game.state == SETUP and game.flight.outcome is Outcome.ABORTED
    where = (game.flight.x, game.flight.y)
    assert where != START
    scene.update(DT)
    assert (game.flight.x, game.flight.y) == where
    _play(scene)
    assert game.state == FLIGHT and game.flight.trail[0] == START


def test_formulas_can_be_edited_after_a_flight_and_are_checked_at_the_start():
    scene = _open()
    game = scene.page.game
    _play(scene)
    for _ in range(15):
        scene.update(DT)
    _play(scene)
    _set(scene, "1/(x+7)", "0")                     # infinite at the start, not where the ship stopped
    assert any(game.editor.errors) and not game.run_button.enabled
    _set(scene, "y", "1")
    assert game.run_button.enabled and game.field.at(0.0, 2.0) == pytest.approx((2.0, 1.0))


# --- no planet, no lives, no result ---------------------------------------------------------------
def test_there_is_no_planet(monkeypatch):
    from vector_drift import sprites
    monkeypatch.setattr(sprites, "draw_target", lambda *a, **k: pytest.fail("a planet was drawn"))
    scene = _open()
    _draw(scene)
    _play(scene)
    scene.update(DT)
    _draw(scene)


@pytest.mark.parametrize("fx, fy", [("5", "0"), ("0.01", "0"), ("1", "0*sqrt(-1-x)")])
def test_an_ended_flight_shows_no_result_and_costs_nothing(fx, fy):
    manager = _manager()
    scene = _open(manager)
    game, session = scene.page.game, manager.session
    before = (dict(session.achievements), dict(session.achievement_progress), list(session.replays or []),
              dict(session.records), session.xp_total, int(session.money))
    lives = game.lives
    _set(scene, fx, fy)
    for _ in range(game.level.lives + 1):
        _play(scene)
        _until_stopped(scene)
        assert manager.scene is scene
        assert game.lives == lives and game.banner is None
    assert (dict(session.achievements), dict(session.achievement_progress), list(session.replays or []),
            dict(session.records), session.xp_total, int(session.money)) == before


def test_ability_keys_do_nothing():
    manager = _manager()
    manager.session.ability_charges = {"boost": 3}
    scene = _open(manager)
    _play(scene)
    scene.update(DT)
    speed = scene.page.game.flight.vx
    _key(scene, pygame.K_b, "b")
    assert scene.page.game.flight.vx == speed and manager.session.ability_charges == {"boost": 3}


# --- the screen -----------------------------------------------------------------------------------
def test_the_editor_is_in_the_left_column_clear_of_everything():
    scene = _open()
    game = scene.page.game
    rects = [game.editor.rect, scene.map_rect] + [b.rect for b in scene.buttons()]
    assert not any(a.colliderect(b) for i, a in enumerate(rects) for b in rects[i + 1:])
    assert scene.text_bottom <= game.editor.rect.top
    assert game.editor.header_rect.contains(game.run_button.rect)


def test_the_editor_and_play_are_drawn():
    scene = _open()
    game, drawn = scene.page.game, []
    for widget in (game.editor, game.run_button):
        real = widget.draw
        widget.draw = lambda surface, w=widget, real=real: drawn.append(w) or real(surface)
    _draw(scene)
    assert drawn == [game.editor, game.run_button]


def test_leaving_in_flight_goes_where_it_should():
    from vector_drift.scenes.tutorial_menu import TutorialMenuScene
    manager = _manager()
    scene = _open(manager)
    _play(scene)
    scene.update(DT)
    _key(scene, pygame.K_ESCAPE)
    assert isinstance(manager.scene, TutorialMenuScene)


def test_clicks_in_the_left_column_never_open_the_game_s_hidden_panel_buttons():
    """The game's own Hint and level buttons are not drawn here: their places are dead."""
    manager = _manager()
    scene = _open(manager)
    game = scene.page.game
    for button in (game.level_button, game.ai_button):
        _click(scene, button.rect.center)
        assert manager.scene is scene
        assert game.hint_popup is None and not game.ai_popup


def test_escape_closes_the_autocomplete_before_leaving_the_lesson():
    # As on a level: with the editor's popup open, Esc closes the popup
    # first; only the next Esc leaves the lesson.
    scene = _open()
    manager = scene.manager
    editor = scene.page.game.editor
    _click(scene, editor.text_area(0).midright)
    for ch in "+si":
        scene.handle_event(pygame.event.Event(pygame.TEXTINPUT, text=ch))
    assert editor.completion_open()
    escape = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0)
    scene.handle_event(escape)
    assert manager.scene is scene
    assert not editor.completion_open()
    scene.handle_event(escape)
    assert manager.scene is not scene
