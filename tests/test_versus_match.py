"""LAN Match rules: map choice, shared clock, referee, ranking and wire format."""

import json

import pytest

from vector_drift import config
from vector_drift import versus_match as vm


# --------------------------------------------------------------------- maps
def test_map_choice_round_trip_through_the_wire():
    choice = vm.MapChoice(999, seed=1234)
    assert vm.MapChoice.from_dict(choice.to_dict()) == choice
    hard = vm.MapChoice(998, seed=7, random_settings={"time_limit": 9.0, "templates": [0, 2]})
    assert vm.MapChoice.from_dict(hard.to_dict()) == hard
    daily = vm.MapChoice(900, daily_day="2026-01-02")
    assert vm.MapChoice.from_dict(daily.to_dict()) == daily


@pytest.mark.parametrize("bad", [
    None, "map", {},
    {"level_id": "1"},
    {"level_id": True},
    {"level_id": 1, "seed": "x"},
    {"level_id": 1, "daily_day": 5},
])
def test_map_choice_rejects_malformed_messages(bad):
    with pytest.raises(ValueError):
        vm.MapChoice.from_dict(bad)


def test_the_same_seed_builds_the_same_map_on_every_machine():
    a = vm.load_level(vm.MapChoice(999, seed=1234))
    b = vm.load_level(vm.MapChoice(999, seed=1234))
    assert a == b
    assert a.id == 999


def test_a_fixed_level_loads_by_id():
    level = vm.load_level(vm.MapChoice(1))
    assert level.id == 1


def test_daily_map_uses_the_shared_day():
    level = vm.load_level(vm.MapChoice(config.DAILY_LEVEL_ID, daily_day="2026-01-02"))
    assert level.id == config.DAILY_LEVEL_ID
    other = vm.load_level(vm.MapChoice(config.DAILY_LEVEL_ID, daily_day="2026-01-03"))
    assert level != other


def test_selectable_maps_offer_campaign_random_and_daily():
    ids = vm.selectable_maps()
    assert 1 in ids and 999 in ids and config.DAILY_LEVEL_ID in ids


def test_map_with_level_keeps_a_generated_seed_and_adds_the_daily_day():
    first = vm.map_with_level(999)
    assert first.seed is not None
    fixed = vm.map_with_level(1, previous=first)
    assert fixed.seed is None and fixed.daily_day is None
    back = vm.map_with_level(999, previous=first)
    assert back.seed == first.seed
    daily = vm.map_with_level(config.DAILY_LEVEL_ID, previous=first)
    assert daily.daily_day


def test_map_label_names_the_map_without_generating_it():
    assert vm.map_label(vm.MapChoice(1)) == "First Drift"
    assert vm.map_label(vm.MapChoice(999)) == "Random Drift: Easy"
    assert vm.map_label(vm.MapChoice(998)) == "Random Drift: Hard"
    assert vm.map_label(vm.MapChoice(900, daily_day="2026-01-02")) == "Daily 2026-01-02"


# --------------------------------------------------------------------- clock
def test_match_clock_counts_thinking_time_too():
    now = [100.0]
    clock = vm.MatchClock(300.0, now=lambda: now[0])
    assert not clock.started
    assert clock.remaining() == 300.0
    clock.start()
    now[0] += 1.0                     # one second of thinking...
    assert clock.remaining() == 299.0  # ...is one second off the match clock
    now[0] += 299.0
    assert clock.expired()
    assert clock.remaining() == 0.0


def test_match_clock_can_resume_from_a_remaining_time():
    now = [0.0]
    clock = vm.MatchClock(300.0, now=lambda: now[0])
    clock.start(remaining=42.0)
    assert clock.remaining() == 42.0
    clock.reset()
    assert not clock.started


@pytest.mark.parametrize("seconds, text", [
    (300, "5:00"), (299.4, "5:00"), (299.0, "4:59"), (61.0, "1:01"), (59.9, "1:00"),
    (0.2, "0:01"), (0, "0:00"),
])
def test_fmt_match_clock(seconds, text):
    assert vm.fmt_match_clock(seconds) == text


# --------------------------------------------------------------------- referee
def _clock(now):
    clock = vm.MatchClock(300.0, now=lambda: now[0])
    clock.start()
    return clock


def test_a_clear_records_when_it_happened():
    now = [0.0]
    state = vm.MatchState(_clock(now), (0, 1))
    assert state.claim_clear(0, remaining=250.0) is True
    assert state.cleared[0] == pytest.approx(50.0)
    assert state.claim_clear(0, remaining=200.0) is False   # already cleared
    assert state.claim_clear(2, remaining=200.0) is False   # not a seat here


def test_a_clear_after_the_clock_ran_out_does_not_count():
    now = [0.0]
    state = vm.MatchState(_clock(now), (0, 1))
    now[0] += 300.0
    assert state.claim_clear(0, remaining=0.0) is False
    assert state.cleared == {}


def test_a_clear_at_the_buzzer_still_counts():
    now = [0.0]
    state = vm.MatchState(_clock(now), (0,))
    now[0] = 300.2                     # the message arrived just after the end
    assert state.claim_clear(0, remaining=0.1) is True
    assert state.cleared[0] == pytest.approx(299.9)


def test_two_clears_are_ranked_by_time_not_arrival():
    now = [0.0]
    state = vm.MatchState(_clock(now), (0, 1))
    state.claim_clear(0, remaining=250.0)     # host cleared at 50 s
    state.claim_clear(1, remaining=255.0)     # guest reported it cleared at 45 s
    ranking = state.ranking({0: "Alice", 1: "Bob"})
    assert [entry.seat for entry in ranking] == [1, 0]


def test_both_sides_out_of_lives_resolves_the_match():
    now = [0.0]
    state = vm.MatchState(_clock(now), (0, 1))
    state.declare_eliminated(0)
    assert not state.resolved()
    state.declare_eliminated(1)
    assert state.resolved()
    assert state.active() == set()


def test_leaving_marks_a_seat_done_and_keeps_its_clear():
    now = [0.0]
    state = vm.MatchState(_clock(now), (0, 1))
    assert state.claim_clear(0, remaining=100.0)
    state.declare_left(0)
    assert state.active() == {1}          # the other player is still flying
    ranking = state.ranking({0: "Alice", 1: "Bob"})
    assert ranking[0].seat == 0 and ranking[0].status == vm.CLEARED
    state.declare_eliminated(1)
    assert state.resolved()


def test_the_ranking_puts_finishers_first_by_time_then_lives():
    ranking = vm.rank_entries(
        (0, 1, 2), {0: "Alice", 1: "Bob", 2: "Cara"},
        cleared={1: 20.0, 2: 10.0}, eliminated={0}, lives={0: 0, 1: 3, 2: 4})
    assert [entry.seat for entry in ranking] == [2, 1, 0]
    assert [entry.rank for entry in ranking] == [1, 2, 3]
    assert [entry.name for entry in ranking] == ["Cara", "Bob", "Alice"]


def test_the_ranking_orders_unfinished_players_by_lives_left():
    ranking = vm.rank_entries((0, 1, 2), {}, lives={0: 1, 1: 4, 2: 2})
    assert [entry.seat for entry in ranking] == [1, 2, 0]
    assert all(entry.status == vm.PLAYING for entry in ranking)


def test_rank_entry_round_trip_and_validation():
    entry = vm.RankEntry(rank=1, seat=2, name="Cara", status=vm.CLEARED,
                         clear_time=12.5, lives=3)
    assert vm.RankEntry.from_dict(entry.to_dict()) == entry
    with pytest.raises(ValueError):
        vm.RankEntry.from_dict({"rank": 1, "seat": 99})
    with pytest.raises(ValueError):
        vm.RankEntry.from_dict("entry")


# --------------------------------------------------------------------- snapshot
def test_snapshot_round_trip():
    snap = vm.Snapshot(seat=1, fx="2x", fy="-y", phase=vm.FLIGHT, x=1.5, y=-2.0,
                       heading=0.25, lives=4, section=1, time_left=7.5, attempts=3,
                       valid=True, match_left=120.0)
    back = vm.Snapshot.from_dict(snap.to_dict())
    assert back == snap


def test_snapshot_clamps_hostile_values():
    snap = vm.Snapshot.from_dict({
        "seat": 0, "phase": "bogus", "x": float("inf"), "y": "NaN",
        "heading": None, "lives": -4, "section": -1, "attempts": "many",
        "time_left": float("inf"), "fx": "a" * 99999, "match_left": float("inf"),
    })
    assert snap.phase == vm.SETUP
    assert (snap.x, snap.y, snap.heading, snap.time_left) == (0.0, 0.0, 0.0, 0.0)
    assert snap.match_left is None        # Infinity is not a remaining time
    assert snap.lives == 0 and snap.section == 0 and snap.attempts == 0
    assert len(snap.fx) == config.MAX_EXPR_TEXT_LEN


def test_snapshot_rejects_a_bad_seat():
    with pytest.raises(ValueError):
        vm.Snapshot.from_dict({"seat": 99})
    with pytest.raises(ValueError):
        vm.Snapshot.from_dict({"seat": "host"})
    with pytest.raises(ValueError):
        vm.Snapshot.from_dict("state")


def test_snapshot_carries_what_a_player_already_used():
    snap = vm.Snapshot(seat=0, taken=((1.0, 2.0),), destroyed=((3.0, 4.0),))
    back = vm.Snapshot.from_dict(snap.to_dict())
    assert back.taken == ((1.0, 2.0),)
    assert back.destroyed == ((3.0, 4.0),)
    # Malformed entries are dropped, not trusted.
    assert vm.Snapshot.from_dict({"seat": 0,
                                  "taken": [[1, 2], [3], "x"]}).taken == ((1.0, 2.0),)


# --------------------------------------------------------------------- wire
def test_messages_round_trip_as_lines():
    line = vm.encode_message({"type": "ping", "text": "飛船"})
    assert line.endswith(b"\n")
    assert vm.decode_message(line) == {"type": "ping", "text": "飛船"}


@pytest.mark.parametrize("line", [b"", b"not json", b"[1, 2]", b'"text"', b'{"no": "type"}',
                                  b'{"type": 5}', b"\xff\xfe"])
def test_bad_lines_are_dropped_not_raised(line):
    assert vm.decode_message(line) is None


def test_an_oversized_message_is_refused():
    with pytest.raises(ValueError):
        vm.encode_message({"type": "big", "data": "x" * vm.MAX_MESSAGE_BYTES})


@pytest.mark.parametrize("value,expected", [(True, True), (False, False), (None, False),
                                           (1, False), ("true", False), ({}, False)])
def test_the_preview_choice_from_the_wire_is_a_strict_yes_or_no(value, expected):
    assert vm.wire_preview(value) is expected


def test_protocol_constants_match_the_config():
    assert vm.MATCH_DURATION == config.VERSUS_MATCH_SECONDS == 300.0
    assert vm.MAX_PLAYERS == config.VERSUS_MAX_PLAYERS
    assert vm.PROTOCOL_VERSION == 5
    assert json.loads(vm.encode_message({"type": "x"}))["type"] == "x"


# ---------------------------------------------------- generated-map tuning
def test_random_settings_are_sanitized_from_the_wire():
    choice = vm.MapChoice.from_dict({
        "level_id": 999, "seed": 7,
        "random": {"templates": [-1, 0, 2, True, "3"],
                   "sections": 99, "time_limit": float("inf"),
                   "lives": float("nan"), "target_radius": -4},
    })
    assert choice.random_settings == {"templates": [0, 2], "sections": 3,
                                      "target_radius": 0.5}


def test_a_tuned_random_map_builds_the_same_level_on_both_ends():
    settings = {"templates": [0, 1], "sections": 1, "time_limit": 9.0,
                "lives": 4, "target_radius": 1.1}
    choice = vm.MapChoice(999, seed=5, random_settings=settings)
    back = vm.MapChoice.from_dict(choice.to_dict())
    assert back == choice
    level = vm.load_level(back)
    assert level.time_limit == 9.0
    assert level.lives == 4
    assert vm.load_level(choice) == level          # deterministic on every machine


def test_a_tuned_random_map_needs_a_seed():
    with pytest.raises(ValueError):
        vm.MapChoice.from_dict({"level_id": 999, "seed": None,
                                "random": {"sections": 1}})
    with pytest.raises(ValueError):
        vm.load_level(vm.MapChoice(999, seed=None, random_settings={"sections": 1}))


def test_a_generated_map_without_a_seed_is_refused():
    # Without a seed every machine draws a different layout.
    with pytest.raises(ValueError):
        vm.MapChoice.from_dict({"level_id": 999, "seed": None})
    with pytest.raises(ValueError):
        vm.load_level(vm.MapChoice(999, seed=None))


def test_the_map_label_summarizes_the_tuning():
    label = vm.map_label(vm.MapChoice(999, seed=1, random_settings={
        "sections": 2, "time_limit": 10.0, "lives": 4}))
    assert label.startswith("Random Drift") and "2×" in label and "10s" in label


# ---------------------------------------------------------------- infinity
def test_fmt_match_clock_survives_infinity():
    assert vm.fmt_match_clock(float("inf")) == "0:00"
    assert vm.fmt_match_clock(float("-inf")) == "0:00"
    assert vm.fmt_match_clock(float("nan")) == "0:00"
    assert vm.fmt_match_clock(10 ** 400) == "0:00"   # float() itself would overflow


def test_a_clock_never_takes_an_infinite_duration():
    clock = vm.MatchClock(float("inf"))
    assert clock.duration == config.VERSUS_MATCH_SECONDS
    clock.start(float("inf"))
    assert 0.0 <= clock.remaining() <= clock.duration


def test_the_ranking_survives_infinite_lives():
    ranking = vm.rank_entries((0, 1), {0: "Alice", 1: "Bob"},
                              lives={0: float("inf"), 1: 2})
    assert ranking[0].lives == 2 and ranking[1].lives == 0
    entry = vm.RankEntry.from_dict({"rank": 1, "seat": 0, "lives": float("inf")})
    assert entry.lives == 0
