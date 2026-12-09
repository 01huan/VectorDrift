"""Cloud Match lobby: nickname, seats, handshake, ready-up and errors."""

from types import SimpleNamespace

import pygame
import pytest

from vector_drift import config
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.versus_lobby import VersusLobbyScene, player_name
from vector_drift.versus_match import HOST_SEAT, MapChoice, PROTOCOL_VERSION

pytestmark = pytest.mark.usefixtures("pygame_display")


class FakeGuestLink:
    role = "guest"

    def __init__(self, connected=True, waiting=False):
        self.connected = connected
        self.waiting = waiting
        self.error = None
        self.sent = []
        self.inbox = []

    def send(self, message):
        self.sent.append(message)
        return True

    def poll(self):
        messages, self.inbox = self.inbox, []
        return messages

    def close(self):
        self.connected = False


class FakeServerLink:
    role = "host"

    def __init__(self, seats=(1,)):
        self.error = None
        self.sent = []              # ("all", msg) or (seat, msg)
        self.inbox = []             # (seat, msg)
        self._seats = {seat: True for seat in seats}
        self.joins = []

    def broadcast(self, message, exclude=None):
        self.sent.append(("all", message))
        return len(self._seats)

    def send(self, seat, message):
        self.sent.append((seat, message))
        return True

    def poll(self):
        messages, self.inbox = self.inbox, []
        return messages

    def seats(self):
        return tuple(sorted(self._seats))

    def connected(self, seat):
        return self._seats.get(seat, False)

    def drop(self, seat):
        self._seats.pop(seat, None)

    def take_joins(self):
        joins, self.joins = self.joins, []
        return joins

    def close(self):
        self._seats.clear()


def manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, set_music=lambda *a, **k: None)
    return SceneManager(audio)


def make_lobby(mode="choose", nickname="Alice"):
    mgr = manager()
    scene = VersusLobbyScene(mgr)
    mgr.switch(scene)
    scene.nick_input.set_text(nickname)
    if mode == "host":
        scene.seat = HOST_SEAT
        scene.mode = "host"
        scene.players = {HOST_SEAT: {"name": nickname, "ready": False}}
        scene.peer = FakeServerLink()
    elif mode == "join":
        scene.seat = None
        scene.mode = "join"
        scene.peer = FakeGuestLink()
    elif mode == "ready":
        scene.seat = 1
        scene.mode = "ready"
        scene.players = {0: {"name": "Alice", "ready": False},
                         1: {"name": nickname, "ready": False}}
        scene.peer = FakeGuestLink()
    return scene


def test_hosting_needs_a_nickname():
    scene = make_lobby(nickname="")
    scene._start_hosting()
    assert scene.mode == "choose"
    assert scene.peer is None


def test_the_host_welcomes_a_joining_player():
    scene = make_lobby("host")
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Bob"},
                      seat=1)
    welcomes = [message for target, message in scene.peer.sent
                if target == 1 and message.get("type") == "welcome"]
    assert welcomes
    assert welcomes[0]["seat"] == 1
    assert welcomes[0]["map"] == scene.map_choice.to_dict()
    assert scene.mode == "ready"
    assert scene.players[1]["name"] == "Bob"


def test_a_second_guest_joins_the_same_match():
    scene = make_lobby("host")
    scene.peer._seats[2] = True
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Bob"}, seat=1)
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION, "name": "Cara"}, seat=2)
    assert sorted(scene.players) == [0, 1, 2]
    assert scene.players[2]["name"] == "Cara"


def test_a_version_mismatch_is_refused():
    scene = make_lobby("host")
    scene._on_message({"type": "join", "protocol": 99, "name": "Bob"}, seat=1)
    assert scene.players.get(1) is None


def test_the_guest_introduces_itself_exactly_once():
    scene = make_lobby("join")
    scene.update(1 / 60)
    scene.update(1 / 60)
    joins = [m for m in scene.peer.sent if m.get("type") == "join"]
    assert len(joins) == 1
    assert joins[0]["name"] == "Alice"
    assert joins[0]["protocol"] == PROTOCOL_VERSION


def test_the_guest_follows_the_welcome():
    scene = make_lobby("join")
    scene._on_message({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": 2,
                       "name": "Alice", "map": {"level_id": 3, "seed": None,
                                                "daily_day": None},
                       "players": [{"seat": 0, "name": "Alice", "ready": False},
                                   {"seat": 2, "name": "Bob", "ready": False}]})
    assert scene.mode == "ready"
    assert scene.seat == 2
    assert scene.map_choice == MapChoice(3)
    assert scene.players[0]["name"] == "Alice"


def test_the_host_map_changes_and_is_announced():
    scene = make_lobby("host")
    scene.players = {}
    before = scene.map_choice.level_id
    scene._cycle_map(1)
    assert scene.map_choice.level_id != before
    assert scene.peer.sent[-1][1]["type"] == "map"


def test_everyone_ready_starts_the_match():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": False}}
    scene._on_message({"type": "ready", "ready": True}, seat=1)
    assert scene.peer is None
    assert scene.manager.scene.__class__.__name__ == "VersusScene"


def test_one_player_is_not_enough_to_start():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True}}
    scene._maybe_start()
    assert scene.peer is not None


def test_a_start_with_an_unknown_map_never_opens_a_match():
    scene = make_lobby("ready")
    link = scene.peer
    scene._on_message({"type": "start", "map": {"level_id": 987654}, "duration": 300})
    assert scene.manager.scene is scene     # still the lobby, on the same map
    assert scene.error
    assert not link.connected              # the mismatched link is closed


def test_a_start_before_the_welcome_is_ignored():
    scene = make_lobby("join")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300})
    assert scene.manager.scene is scene
    assert scene.seat is None


def test_a_guest_cannot_rewrite_the_hosts_lobby():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._on_message({"type": "players",
                       "players": [{"seat": 0, "name": "Hacked", "ready": True}]}, seat=1)
    assert scene.players[0]["name"] == "Alice"
    before = scene.map_choice
    scene._on_message({"type": "map", "map": {"level_id": 3}}, seat=1)
    assert scene.map_choice == before


def test_a_waiting_guest_link_is_not_torn_down():
    scene = make_lobby("join")
    scene.peer = FakeGuestLink(connected=False, waiting=True)
    scene.update(1 / 60)
    assert scene.peer is not None
    scene.peer.waiting = False
    scene.update(1 / 60)
    assert scene.peer is None


def test_the_host_can_change_the_match_time():
    scene = make_lobby("host")
    scene.players = {}
    before = scene.duration
    scene._cycle_duration(1)
    assert scene.duration == before + 30
    assert scene.peer.sent[-1][1]["type"] == "duration"
    scene._cycle_duration(-1)
    assert scene.duration == before


def test_the_guest_follows_the_match_time():
    scene = make_lobby("join")
    scene._on_message({"type": "duration", "duration": 120.0}, seat=0)
    assert scene.duration == 120.0


def test_leaving_the_room_keeps_the_join_screen():
    scene = make_lobby("ready")
    scene._leave_room()
    assert scene.mode == "join"
    assert scene.peer is None
    assert scene.seat is None


def test_a_player_level_travels_as_a_snapshot():
    import json
    from dataclasses import replace

    from vector_drift.data import get_level
    from vector_drift.versus_match import MAX_MESSAGE_BYTES, load_level, selectable_map_choices

    level = replace(get_level(1), id=1000, name="My Level")
    choices = selectable_map_choices(SimpleNamespace(custom_levels=[level]))
    custom = next(c for c in choices if c.level_id == 1000 and c.snapshot is not None)
    assert custom.label == "My Level"
    assert len(json.dumps(custom.to_dict())) < MAX_MESSAGE_BYTES
    built = load_level(custom)
    assert built.id == -1                    # a neutral id, never a local level
    assert built.name == "My Level"


def test_a_leaving_guest_is_removed_and_the_others_are_told():
    scene = make_lobby("host")
    scene.mode = "ready"
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene.peer._seats[1] = False
    before = len(scene.peer.sent)
    scene.update(1 / 60)
    assert 1 not in scene.players
    assert any(m.get("type") == "players" for _t, m in scene.peer.sent[before:])


def test_player_name_starts_from_the_profile():
    assert player_name(SimpleNamespace(display_name=None)) == ""
    assert player_name(SimpleNamespace(display_name="Ada")) == "Ada"
    assert player_name(SimpleNamespace(display_name="Ada",
                                       versus_nickname="The Architect")) == "The Architect"


def test_the_lobby_draws_every_mode():
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    for mode in ("choose", "join", "host", "ready"):
        scene = make_lobby(mode)
        scene.draw(surface)
        scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(10, 10)))
        scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))


# ---------------------------------------------------------------- identities
def test_a_new_connection_never_overwrites_a_migrated_player():
    scene = make_lobby("host")
    scene.seat_map = {2: 1}                 # transport 2 is Bob (identity 1)
    scene._identity_map = {1: 2}
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene.peer._seats.update({1: True, 2: True})
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION,
                       "name": "Cara"}, seat=1)       # a new TCP connection
    assert scene.players[1]["name"] == "Bob"          # Bob keeps his seat
    assert scene.players[2]["name"] == "Cara"         # Cara gets a free one
    welcomes = [m for target, m in scene.peer.sent
                if target == 1 and m.get("type") == "welcome"]
    assert welcomes and welcomes[0]["seat"] == 2
    # Now Bob's connection drops: only Bob is removed (Cara and Alice stay).
    scene.peer._seats[2] = False
    scene.update(1 / 60)
    assert 1 not in scene.players
    assert 0 in scene.players and 2 in scene.players


def test_an_unclaimed_connection_leaving_does_not_remove_a_player():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene._pending[2] = 0.0               # connected, never introduced itself
    scene.peer._seats[2] = False
    scene.update(1 / 60)
    assert 1 in scene.players


# ---------------------------------------------------------------- start
class FlakyServerLink(FakeServerLink):
    def __init__(self, seats=(1,), failing=()):
        super().__init__(seats)
        self.failing = set(failing)

    def send(self, seat, message):
        if seat in self.failing:
            return False
        return super().send(seat, message)


def test_a_partial_start_is_rolled_back():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True},
                     2: {"name": "Cara", "ready": True}}
    scene.peer = FlakyServerLink(seats=(1, 2), failing={2})
    scene._host_start()
    assert scene.manager.scene is scene          # no half-started match
    assert scene.error
    assert not scene._started
    to_bob = [m for target, m in scene.peer.sent if target == 1]
    assert to_bob[0]["type"] == "start"
    assert to_bob[-1]["type"] == "lobby"          # told to come back


def test_a_start_refuses_connections_that_never_joined():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True}}
    peer = scene.peer
    peer._seats[2] = True                  # connected, but it never introduced itself
    scene._pending[2] = 0.0
    scene._host_start()
    assert 2 not in peer.seats()           # refused before the match opened
    assert scene.manager.scene.__class__.__name__ == "VersusScene"


def test_a_guest_waits_one_poll_batch_before_opening_the_match():
    scene = make_lobby("ready")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "players": [{"seat": 0, "name": "Alice", "ready": True},
                                   {"seat": 1, "name": "Alice", "ready": True}]})
    assert scene._start_pending
    scene.update(1 / 60)
    assert scene.manager.scene.__class__.__name__ == "VersusScene"


def test_a_refused_start_cancels_the_pending_one():
    scene = make_lobby("ready")
    players = [{"seat": 0, "name": "Alice", "ready": True},
               {"seat": 1, "name": "Alice", "ready": True}]
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "players": players})
    assert scene._start_pending
    scene._on_message({"type": "start", "map": {"level_id": 987654}, "duration": 300})
    assert not scene._start_pending
    scene.update(1 / 60)
    assert scene.manager.scene is scene
    assert scene.error


def test_a_rolled_back_start_keeps_the_guest_in_the_lobby():
    scene = make_lobby("ready")
    scene._on_message({"type": "start", "map": {"level_id": 1}, "duration": 300,
                       "players": [{"seat": 0, "name": "Alice", "ready": True},
                                   {"seat": 1, "name": "Alice", "ready": True}]})
    scene._on_message({"type": "lobby",
                       "players": [{"seat": 0, "name": "Alice", "ready": False},
                                   {"seat": 1, "name": "Alice", "ready": False}]})
    scene.update(1 / 60)
    assert scene.manager.scene is scene
    assert scene.mode == "ready"
    assert not scene._start_pending


def test_a_start_waits_for_a_reconnecting_player():
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True}}
    scene.peer = FakeServerLink(seats=())         # Bob has no connection
    scene._host_start()
    assert scene.manager.scene is scene
    assert scene.error
    assert not scene._started


def test_a_silent_connection_never_removes_a_migrated_player():
    scene = make_lobby("host")
    scene.seat_map = {2: 1}                 # transport 2 is Bob (identity 1)
    scene._identity_map = {1: 2}
    scene.players = {0: {"name": "Alice", "ready": False},
                     1: {"name": "Bob", "ready": False}}
    scene.peer._seats.update({1: True, 2: True})
    scene._pending[1] = 0.0                 # an old silent connection
    scene.update(1 / 60)                   # its join timeout fires
    assert 1 in scene.players              # Bob is not renamed into it
    assert scene.seat_map == {2: 1}
    assert scene._identity_map == {1: 2}


def test_an_unclaimed_connection_cannot_ready_a_player():
    scene = VersusLobbyScene(manager(), peer=FakeServerLink(seats=(1, 2, 3)),
                             seat=0, names={0: "Alice", 1: "Bob", 2: "Cara"},
                             seat_map={1: 2, 3: 1})
    scene._on_message({"type": "ready", "ready": True}, seat=2)   # transport 2 owns nobody
    assert scene.players[2]["ready"] is False
    scene._on_message({"type": "ready", "ready": True}, seat=3)   # transport 3 is Bob
    assert scene.players[1]["ready"] is True


def test_a_failed_match_open_sends_the_guests_back(monkeypatch):
    from vector_drift.scenes import versus as versus_module

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(versus_module, "VersusScene", boom)
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": True},
                     1: {"name": "Bob", "ready": True}}
    scene._host_start()
    assert scene.manager.scene is scene
    assert scene.peer is not None
    assert not scene._started
    to_bob = [m for target, m in scene.peer.sent if target == 1]
    assert to_bob[0]["type"] == "start"
    assert to_bob[-1]["type"] == "lobby"      # told to come back


def test_a_lobby_message_before_the_welcome_is_ignored():
    scene = make_lobby("join")             # seat is None
    scene._on_message({"type": "lobby", "players": [{"seat": 0, "name": "Alice"}]})
    assert scene.seat is None
    assert None not in scene.players
    assert scene.mode == "join"
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))


def test_an_oversized_map_is_not_sent():
    scene = make_lobby("host")
    before = scene.map_choice
    big = MapChoice(1000, snapshot={"name": "x" * 70000})
    assert scene._select_map_choice(big) is False
    assert scene.map_choice == before
    assert scene.error == "This map is too big to send"


def test_the_ready_screen_leaves_room_for_the_error_and_the_button():
    from vector_drift.config import px

    scene = make_lobby("ready")
    scene.draw(pygame.Surface((config.WINDOW_W, config.WINDOW_H)))
    assert scene.time_prev_button.rect.bottom <= scene.card.y + px(250)
    # A 15 px line is about 21 px tall: the whole line stays above the button.
    assert scene.card.y + px(374) + px(21) < scene.ready_button.rect.top


# ---------------------------------------------------------------- match time
def test_the_welcome_carries_the_match_time():
    scene = make_lobby("host")
    scene.duration = 123.0
    scene._on_message({"type": "join", "protocol": PROTOCOL_VERSION,
                       "name": "Bob"}, seat=1)
    welcome = next(m for target, m in scene.peer.sent
                   if target == 1 and m.get("type") == "welcome")
    assert welcome["duration"] == 123.0


@pytest.mark.parametrize("value", [float("inf"), float("nan"), "soon", None])
def test_a_bad_match_time_from_the_wire_is_ignored(value):
    scene = make_lobby("join")
    scene._join_sent = True
    before = scene.duration
    scene._on_message({"type": "welcome", "protocol": PROTOCOL_VERSION, "seat": 2,
                       "map": {"level_id": 1}, "duration": value,
                       "players": [{"seat": 0, "name": "Alice", "ready": False}]})
    assert scene.duration == before


def test_the_host_can_switch_to_random_and_tune_it():
    from vector_drift.level_presets import RANDOM_LEVEL_ID

    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._select_category("random")
    assert scene.map_choice.level_id == RANDOM_LEVEL_ID
    assert scene.map_choice.random_settings
    before = scene.map_choice.random_settings["time_limit"]
    scene._step_random_param("time_limit", 1)
    assert scene.map_choice.random_settings["time_limit"] == before + 1
    for index in range(1, 5):
        scene._toggle_template(index)
    assert scene.map_choice.random_settings["templates"] == [0]
    scene._toggle_template(0)             # the last template cannot be removed
    assert scene.map_choice.random_settings["templates"] == [0]
    # The tuning is on the wire with the map, so every machine builds it.
    last_map = [m for target, m in scene.peer.sent if m.get("type") == "map"][-1]
    assert last_map["map"]["random"] == scene.map_choice.random_settings
    assert MapChoice.from_dict(last_map["map"]) == scene.map_choice


def test_the_map_categories_group_every_source(monkeypatch):
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level

    scene = make_lobby("host")
    mine = replace(get_level(1), id=1000, name="Mine")
    scene.session.custom_levels = [mine]
    community = replace(get_level(1), id=-77, name="Theirs")
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: community})
    scene._rebuild_maps()
    assert set(scene.map_categories) == {"fixed", "random", "custom", "community"}
    assert any(choice.level_id == 1000 for choice in scene.map_categories["custom"])
    assert any(choice.level_id == -77 for choice in scene.map_categories["community"])
    assert any(choice.level_id == 999 for choice in scene.map_categories["random"])


def test_a_community_level_can_be_selected_as_the_map(monkeypatch):
    """The Community category is a real map source, not just a label."""
    from dataclasses import replace

    from vector_drift import data
    from vector_drift.data import get_level
    from vector_drift.versus_match import load_level

    scene = make_lobby("host")
    scene.players = {}
    community = replace(get_level(1), id=-77, name="Theirs")
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: community})
    scene._rebuild_maps()
    scene._select_category("community")
    assert scene.map_choice.level_id == -77
    assert scene.map_choice.snapshot is not None
    # Everyone rebuilds the map from the snapshot that travels with it.
    assert load_level(scene.map_choice).name == "Theirs"


def test_the_map_picker_draws_and_lists_clicks(monkeypatch):
    from vector_drift.account import community as community_module

    # The picker refreshes the community category from the cloud; keep the
    # test offline with an empty answer.
    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_success([]))
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    assert scene.picker_open
    scene._select_category("random")
    scene.draw(surface)
    actions = {action[0] for action, _rect in scene._picker_hits}
    assert "template" in actions and "param" in actions
    for category in ("fixed", "custom", "community"):
        scene._select_category(category)
        scene.draw(surface)


def test_opening_the_picker_refreshes_community_levels_from_the_cloud(monkeypatch):
    """Cloud Match refreshes the community maps instead of trusting the cache."""
    from vector_drift import data
    from vector_drift.account import community as community_module

    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {})
    row = {"id": "remote-fresh-1", "user_id": "u2", "uploader_name": "Bob",
           "level_name": "Fresh", "created_at": "2026-01-01T00:00:00Z",
           "level_data": {"name": "Fresh", "start": [-7.0, 0.0],
                          "target_center": [7.0, 0.0], "target_radius": 1.0,
                          "time_limit": 10.0}}
    calls = []

    def fetch(on_success=None, on_error=None):
        calls.append(True)
        if on_success:
            on_success([row])

    monkeypatch.setattr(community_module, "fetch_community_levels", fetch)
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    assert calls                        # the cloud was asked, cache or not
    level_id = data.community_level_id("remote-fresh-1")
    # The callback only stashes the rows; the main thread applies them.
    assert level_id not in data.COMMUNITY_LEVELS
    scene.update(1 / 60)
    assert any(choice.level_id == level_id
               for choice in scene.map_categories["community"])
    # A later open refreshes again instead of reusing the first answer.
    scene._open_picker()
    assert len(calls) == 2


def test_the_picker_shows_while_community_levels_load(monkeypatch):
    from vector_drift.account import community as community_module

    calls = []
    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: calls.append(True))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene.map_category = "community"
    assert scene._community_status_text() == "Refreshing community levels…"
    scene._open_picker()                # still in flight: no second request
    assert calls == [True]


def test_a_failed_cloud_refresh_keeps_the_downloaded_community_levels(monkeypatch):
    from vector_drift import data
    from vector_drift.account import community as community_module
    from vector_drift.data import get_level

    cached = get_level(1)
    monkeypatch.setattr(data, "COMMUNITY_LEVELS", {-77: cached})
    monkeypatch.setattr(community_module, "fetch_community_levels",
                        lambda on_success=None, on_error=None: on_error(RuntimeError("offline")))
    scene = make_lobby("host")
    scene.players = {0: {"name": "Alice", "ready": False}}
    scene._open_picker()
    scene.map_category = "community"
    assert any(choice.level_id == -77 for choice in scene.map_categories["community"])
    assert scene._community_status_text() == "Could not refresh community levels"
