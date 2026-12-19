"""Version 2 of the daily generator: the template is drawn first, then its answer."""

import random

from vector_drift import daily_level
from vector_drift.daily_level import TEMPLATES_V2, pick_route

ORDER = ("swing", "side_swing", "two_axis")


def test_the_template_order_is_fixed():
    """rng.choice reads the order: only add at the end, never reorder."""
    assert tuple(TEMPLATES_V2) == ORDER


def test_every_template_draws_an_answer_of_its_own_name():
    for name, draw in TEMPLATES_V2.items():
        for seed in range(50):
            field = draw(random.Random(seed))
            assert field.template == name
            assert field == draw(random.Random(seed))


# --- The route ------------------------------------------------------------------------

def test_a_version_2_route_redraws_inside_the_template_drawn_first(monkeypatch):
    drawn = []

    def refuse(rng, field):
        drawn.append(field.template)

    monkeypatch.setattr(daily_level, "_draw_route_with", refuse)
    seen = set()
    for seed in range(30):
        drawn.clear()
        assert pick_route(random.Random(seed), redraws=7, version=2) is None
        assert len(drawn) == 7 and len(set(drawn)) == 1, seed
        assert drawn[0] == random.Random(seed).choice(ORDER), seed
        seen.add(drawn[0])
    assert seen == set(ORDER)


def test_a_version_2_route_is_the_first_one_the_rules_accept():
    for seed in range(10):
        route = pick_route(random.Random(seed), version=2)
        rng = random.Random(seed)
        draw = TEMPLATES_V2[rng.choice(tuple(TEMPLATES_V2))]
        expected = None
        while expected is None:
            expected = daily_level._draw_route_with(rng, draw(rng))
        assert route == expected, seed


def test_version_1_stays_the_default_route():
    for seed in range(10):
        assert pick_route(random.Random(seed)) == pick_route(random.Random(seed), version=1)
