"""First Pull (id 15, Level 2): the step from a constant push to a force that depends on position.

A rock sits right on the straight line from the ship to the planet, so no
constant force reaches the planet; the reference answer F = (3, 2 - y)
pulls the ship toward the line y = 2 and swings it over the rock.
"""

import pytest

from vector_drift import config, data
from vector_drift.data import SHIPS, LevelSpec, default_ship_id, get_level, level_number
from vector_drift.expr_parser import parse_expression
from vector_drift.hints import get_hint
from vector_drift.level_presets import is_dynamic_level
from vector_drift.physics import Flight, ForceField, Outcome

LEVEL = get_level(15)
FIRST = get_level(1)


def _fly(fx, fy):
    field = ForceField.from_exprs(parse_expression(str(fx)), parse_expression(str(fy)))
    flight = Flight(field, SHIPS[default_ship_id(15)], LEVEL)
    while flight.running:
        flight.step()
    return flight


# --- the level ------------------------------------------------------------------------
def test_first_pull_is_a_fixed_level_right_after_first_drift():
    assert isinstance(LEVEL, LevelSpec) and LEVEL.name == "First Pull"
    assert not is_dynamic_level(15)
    ids = [level.id for level in data.LEVELS]
    assert ids.index(15) == ids.index(1) + 1
    assert level_number(15) == 2


def test_the_campaign_order():
    # Ids are save identities; the order of LEVELS is the order of play. The
    # swirl level (id 2) comes after four levels that pull toward a line.
    assert [level.id for level in data.LEVELS] == [1, 15, 25, 3, 4, 2, 5, 26, 6, 7, 19, 16, 17, 8, 29, 9,
                                                   23, 10, 27, 18, 11, 22, 12, 13, 28, 24, 20, 14, 21, 30]
    assert level_number(2) == 6


@pytest.mark.parametrize("language, name", [
    ("zh-TW", "初次漩渦"), ("ja", "初めての渦"), ("ko", "첫 소용돌이"),
])
def test_the_swirl_level_is_first_swirl_after_the_pulls(language, name):
    from vector_drift import i18n
    assert get_level(2).name == "First Swirl"
    assert level_number(2) == 6 and data.LEVELS[5].id == 2
    catalog = i18n._CATALOGS[language]
    assert catalog["First Swirl"] == name
    assert "First Bounce" not in catalog


def test_start_planet_and_the_rock_on_the_line_between_them():
    assert LEVEL.start == (-7.0, -2.0)
    assert LEVEL.target_center == (7.0, 6.0) and LEVEL.target_radius == 1.0
    assert [(o.center, o.radius) for o in LEVEL.obstacles] == [((0.0, 2.0), 1.2)]
    # The rock's center is the midpoint of the straight line from start to planet.
    (sx, sy), (tx, ty) = LEVEL.start, LEVEL.target_center
    assert LEVEL.obstacles[0].center == ((sx + tx) / 2, (sy + ty) / 2)


def test_no_pickups_and_the_defaults_of_level_one():
    assert LEVEL.pickups == () and LEVEL.holes == () and LEVEL.sections == ()
    assert (LEVEL.time_limit, LEVEL.lives, LEVEL.ship_id) == (
        FIRST.time_limit, FIRST.lives, FIRST.ship_id)


# --- solutions --------------------------------------------------------------------------
def test_the_reference_answer_swings_over_the_rock_into_the_planet():
    flight = _fly("3", "2 - y")
    assert flight.outcome is Outcome.REACHED


def test_the_hint_answer_is_the_reference_answer():
    answers = get_hint(15).answers
    assert [(a.fx, a.fy) for a in answers] == [("3", "2 - y")]


def test_no_constant_force_reaches_the_planet():
    # Fx, Fy from -10 to 10 in steps of 1 (441 forces), bounces included. A
    # finer sweep (steps of 0.25) was run when the level was designed.
    reached = [(fx, fy) for fx in range(-10, 11) for fy in range(-10, 11)
               if _fly(fx, fy).outcome is Outcome.REACHED]
    assert reached == []


# --- rewards ----------------------------------------------------------------------------
def test_first_pull_gives_level_two_xp():
    from vector_drift.progression import fixed_level_base_xp
    assert fixed_level_base_xp(15) == config.XP_FIXED_LEVEL_FIRST + config.XP_FIXED_LEVEL_STEP == 120


@pytest.mark.parametrize("level_id", [15])
def test_first_pull_flies_the_level_two_ship(level_id):
    assert default_ship_id(level_id) == ("ship02" if "ship02" in SHIPS else "ship01")


@pytest.mark.usefixtures("pygame_display")
def test_the_first_pull_answer_is_free():
    from types import SimpleNamespace

    from vector_drift.scenes.base import SceneManager
    from vector_drift.scenes.game import GameScene

    assert 15 in config.FREE_ANSWER_LEVELS
    audio = SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                            stop_loop=lambda *a, **k: None)
    manager = SceneManager(audio)
    manager.session.level_id = 15
    scene = GameScene(manager)
    manager.switch(scene)
    assert int(manager.session.money) == 0
    assert scene._answer_price() == 0


# --- translations -----------------------------------------------------------------------
@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_first_pull_is_translated(language):
    from vector_drift import i18n
    catalog = i18n._CATALOGS[language]
    hint = get_hint(15)
    texts = ["First Pull", *hint.steps, hint.answer_note]
    assert [text for text in texts if text not in catalog] == []
