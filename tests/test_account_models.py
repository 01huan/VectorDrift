import json

from vector_drift.account.models import PlayerProfile, AccountUser


def test_account_user_defaults():
    u = AccountUser(id="u1")
    assert u.email is None
    assert u.email_confirmed is False
    assert u.access_token is None


def test_player_profile_to_row_and_from_row_roundtrip():
    p = PlayerProfile(
        user_id="u1",
        display_name="Alice",
        money=42,
        owned_ships={"ship01", "ship02"},
        purchased_items={"boost"},
        records={1: 12.5, 2: 3.0},
        collected_money_pickups={(1, (1.0, 2.0))},
        stats={"a": 1},
        updated_at="2026-01-01T00:00:00Z",
    )
    row = p.to_row()
    restored = PlayerProfile.from_row(row, "u1")
    assert restored.user_id == "u1"
    assert restored.display_name == "Alice"
    assert restored.money == 42
    assert restored.owned_ships == {"ship01", "ship02"}
    assert restored.purchased_items == {"boost"}
    assert restored.records == {1: 12.5, 2: 3.0}
    assert restored.collected_money_pickups == {(1, (1.0, 2.0))}
    assert restored.stats == {"a": 1}
    assert restored.updated_at == "2026-01-01T00:00:00Z"


def test_to_row_keeps_the_newest_replays_up_to_the_limit():
    from vector_drift.replay import MAX_REPLAYS

    replays = [{"created_at": float(i)} for i in range(MAX_REPLAYS + 3)]
    row = PlayerProfile(user_id="u1", replays=replays).to_row()
    assert len(row["replays"]) == MAX_REPLAYS
    assert row["replays"][0]["created_at"] == 3.0
    assert row["replays"][-1]["created_at"] == float(MAX_REPLAYS + 2)


def test_to_row_omits_a_missing_updated_at():
    # profiles.updated_at is not null default now(): an explicit null would
    # override the default and the insert/upsert would fail.
    row = PlayerProfile(user_id="u1").to_row()
    assert "updated_at" not in row
    assert PlayerProfile.from_row(row, "u1").updated_at is None


def test_from_row_survives_damaged_containers():
    row = {"money": "lots", "records": ["not", "a", "dict"],
           "collected_money_pickups": "junk", "owned_ships": "ship02",
           "purchased_items": 7, "stats": [], "replays": {"no": "list"}}
    p = PlayerProfile.from_row(row, "guest")
    assert p.money == 0
    assert p.records == {}
    assert p.collected_money_pickups == set()
    assert p.owned_ships == {"ship02"}      # a bare string is one id, not characters
    assert p.purchased_items == set()
    assert p.stats == {}
    assert p.replays == []


def test_from_row_accepts_no_row_at_all():
    p = PlayerProfile.from_row(None, "guest")
    assert p.user_id == "guest"
    assert p.owned_ships == {"ship01"}
    assert p.money == 0 and p.records == {} and p.stats == {}


def test_from_row_defaults_and_malformed():
    row = {
        "money": None,
        "records": {"bad": "x", "2": "3.5"},
        "collected_money_pickups": [[1, [1.0, 2.0]], "junk", [2]],
        "owned_ships": None,
        "purchased_items": None,
    }
    p = PlayerProfile.from_row(row, "guest")
    assert p.money == 0
    assert p.records == {2: 3.5}
    assert p.collected_money_pickups == {(1, (1.0, 2.0))}
    assert p.owned_ships == {"ship01"}
    assert p.purchased_items == set()


def test_from_row_drops_non_finite_records():
    row = {"records": {
        "1": "nan", "2": "inf", "3": "-inf",
        "4": float("nan"), "5": float("inf"), "6": float("-inf"),
        "7": "12.5", "8": 3, "bad": "4",
    }}
    p = PlayerProfile.from_row(row, "guest")
    assert p.records == {7: 12.5, 8: 3.0}


def test_from_row_drops_non_finite_pickups():
    row = {"collected_money_pickups": [
        [1, [float("nan"), 2.0]],
        [2, [1.0, float("inf")]],
        [3, ["nan", "2.0"]],
        [4, [1.0, float("-inf")]],
        [5, [1.0, 2.0]],
    ]}
    p = PlayerProfile.from_row(row, "guest")
    assert p.collected_money_pickups == {(5, (1.0, 2.0))}


def test_to_row_never_emits_non_finite_values():
    p = PlayerProfile(
        user_id="u1",
        records={1: float("nan"), 2: float("inf"), 3: float("-inf"), 4: 4.5},
        collected_money_pickups={
            (1, (float("nan"), 0.0)),
            (2, (0.0, float("inf"))),
            (3, (1.0, 2.0)),
        },
    )
    row = p.to_row()
    assert row["records"] == {"4": 4.5}
    assert row["collected_money_pickups"] == [[3, [1.0, 2.0]]]
    # A strict writer refuses NaN/Infinity, so this would raise on them.
    assert json.loads(json.dumps(row, allow_nan=False))["records"] == {"4": 4.5}


def test_profile_round_trip_is_strict_json_and_profiles_equal():
    from vector_drift.account.integration import profiles_equal

    p = PlayerProfile(
        user_id="u1",
        display_name="Alice",
        money=7,
        records={1: 12.5, 2: 3.0},
        collected_money_pickups={(1, (1.0, 2.0))},
    )
    text = json.dumps(p.to_row(), allow_nan=False)
    restored = PlayerProfile.from_row(json.loads(text), "u1")
    assert restored.records == {1: 12.5, 2: 3.0}
    assert restored.collected_money_pickups == {(1, (1.0, 2.0))}
    assert profiles_equal(p, restored)


def test_profiles_equal_is_stable_for_rows_with_non_finite_values():
    from vector_drift.account.integration import profiles_equal

    row = {"records": {"1": float("nan")},
           "collected_money_pickups": [[1, [float("inf"), 0.0]]]}
    # Two parses of the same row used to compare unequal because NaN != NaN,
    # which defeated the "already uploaded" dedupe.
    assert profiles_equal(PlayerProfile.from_row(row, "u1"),
                          PlayerProfile.from_row(row, "u1"))


def test_from_row_sanitizes_non_finite_stats_and_replays():
    row = {
        "stats": {"x": float("nan"), "nested": {"a": [1, float("inf")]}, "ok": 2},
        "replays": [{"time": float("inf")}, float("nan"), {"time": 3.5}],
    }
    p = PlayerProfile.from_row(row, "guest")
    assert p.stats == {"x": None, "nested": {"a": [1, None]}, "ok": 2}
    assert p.replays == [{"time": None}, None, {"time": 3.5}]


def test_from_row_drops_non_finite_ship_and_item_ids():
    row = {"owned_ships": ["ship01", float("inf")],
           "purchased_items": [float("nan"), "boost"]}
    p = PlayerProfile.from_row(row, "guest")
    assert p.owned_ships == {"ship01"}
    assert p.purchased_items == {"boost"}


def test_from_row_keeps_valid_ids_beside_unhashable_entries():
    row = {"owned_ships": ["ship01", "ship02", {"bad": 1}],
           "purchased_items": ["boost", ["x"]]}
    p = PlayerProfile.from_row(row, "guest")
    assert p.owned_ships == {"ship01", "ship02"}
    assert p.purchased_items == {"boost"}


def test_to_row_does_not_raise_on_direct_non_finite_values():
    p = PlayerProfile(
        user_id="u1",
        money=float("nan"),
        owned_ships={float("inf"), "ship01"},
        purchased_items={float("nan"), "ok", 5},
        records={1: float("nan"), 2: 4.0},
        collected_money_pickups={
            (float("inf"), (1.0, 2.0)),
            (3, (float("nan"), 0.0)),
            (4, (1.0, 2.0)),
        },
        stats={"x": float("nan"), "a": [1, float("inf")]},
        replays=[float("inf"), {"t": float("-inf")}],
    )
    row = p.to_row()
    assert row["money"] == 0
    assert row["owned_ships"] == ["ship01"]
    assert row["purchased_items"] == [5, "ok"]     # mixed types still sort
    assert row["records"] == {"2": 4.0}
    assert row["collected_money_pickups"] == [[4, [1.0, 2.0]]]
    assert row["stats"] == {"x": None, "a": [1, None]}
    assert row["replays"] == [None, {"t": None}]
    json.dumps(row, allow_nan=False)


def test_loaded_damaged_row_produces_strict_json():
    row = {
        "money": float("nan"),
        "records": {"1": float("nan"), "2": 3.0},
        "collected_money_pickups": [[1, [float("inf"), 0.0]], [2, [1.0, 2.0]]],
        "owned_ships": [float("inf"), "ship01"],
        "purchased_items": [float("nan")],
        "stats": {"x": float("nan"), "nested": {"a": [1, float("inf")]}},
        "replays": [{"t": float("-inf")}],
    }
    p = PlayerProfile.from_row(row, "u1")
    text = json.dumps(p.to_row(), allow_nan=False)
    assert "NaN" not in text and "Infinity" not in text
    json.loads(text)
