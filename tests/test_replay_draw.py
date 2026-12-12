from types import SimpleNamespace

import pygame

from vector_drift.scenes import replay as replay_module
from vector_drift.scenes.replay import ReplayScene
from vector_drift.scenes.base import SceneManager


def _audio():
    return SimpleNamespace(play=lambda *a, **k: None, start_loop=lambda *a, **k: None,
                           stop_loop=lambda *a, **k: None, toggle_mute=lambda: None)

RECORD = {
    "level_id": 1,
    "ship_id": "ship01",
    "fx_text": "0",
    "fy_text": "0",
    "outcome": "timeout",
    "seed": 123,
    "frames": [
        {"t": 0, "x": -7, "y": 0, "vx": 0, "vy": 0, "fx": 0, "fy": 0},
        {"t": 1, "x": -6, "y": 0, "vx": 1, "vy": 0, "fx": 0, "fy": 0},
    ],
}


def _scene(replays=None):
    pygame.display.set_mode((1280, 720))
    pygame.font.init()
    mgr = SceneManager(_audio())
    mgr.session.replays = [dict(RECORD)] if replays is None else replays
    return ReplayScene(mgr)


def _texts(monkeypatch):
    """Every string the scene asks draw_text to show."""
    texts = []
    real = replay_module.draw_text
    monkeypatch.setattr(replay_module, "draw_text",
                        lambda surface, text, *a, **k:
                        (texts.append(str(text)), real(surface, text, *a, **k))[1])
    return texts


def test_replay_draw_with_records(monkeypatch):
    texts = _texts(monkeypatch)
    scene = _scene()
    scene.draw(pygame.Surface((1280, 720)))
    assert "REPLAY" in texts and "TELEMETRY" in texts


def test_the_map_shows_the_coordinate_under_the_mouse(monkeypatch):
    from vector_drift.scenes import replay_render

    scene = _scene()
    scene.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=(500, 300), rel=(0, 0),
                                         buttons=(0, 0, 0)))
    assert scene._mouse_pos == (500, 300)
    seen = []
    monkeypatch.setattr(replay_render, "draw_coordinate_readout",
                        lambda surface, pos, viewport: seen.append((pos, viewport)))
    scene.draw(pygame.Surface((1280, 720)))
    assert seen == [((500, 300), scene._viewport)]


def test_the_panel_shows_the_record_readout(monkeypatch):
    texts = _texts(monkeypatch)
    _scene().draw(pygame.Surface((1280, 720)))
    for label in ("REPLAY", "TELEMETRY", "Force formula", "Playback speed",
                  "Level", "Ship", "Outcome", "Time", "Position", "Velocity", "Force"):
        assert label in texts, label


def test_the_empty_state_says_there_are_no_records(monkeypatch):
    texts = _texts(monkeypatch)
    _scene(replays=[]).draw(pygame.Surface((1280, 720)))
    assert "REPLAYS" in texts
    assert "No launch records saved yet." in texts


def test_without_records_the_transport_is_disabled():
    scene = _scene(replays=[])
    for button in (scene.prev_button, scene.next_button, scene.play_button,
                   scene.pause_button, scene.speed_btn_decrease,
                   scene.speed_btn_increase):
        assert not button.enabled
    assert scene.back_button.enabled


def test_the_record_paging_stops_at_the_ends():
    scene = _scene(replays=[dict(RECORD) for _ in range(3)])
    assert not scene.prev_button.enabled and scene.next_button.enabled
    scene._load(1)
    assert scene.prev_button.enabled and scene.next_button.enabled
    scene._load(2)
    assert scene.prev_button.enabled and not scene.next_button.enabled


def test_the_highlighted_transport_button_follows_the_state():
    scene = _scene()
    surface = pygame.Surface((1280, 720))
    scene.paused = True
    scene.draw(surface)
    assert scene.play_button.style == "primary"
    assert scene.pause_button.style == "plain"
    scene.paused = False
    scene.draw(surface)
    assert scene.play_button.style == "plain"
    assert scene.pause_button.style == "primary"


def test_the_panel_shows_translated_values(monkeypatch, tmp_path):
    from vector_drift import i18n

    prefs = i18n.LanguagePreferences(tmp_path / "settings.json",
                                    system_locale=lambda: "zh-TW")
    prefs.set_language("zh-TW")
    monkeypatch.setattr(i18n, "_preferences", prefs)
    texts = _texts(monkeypatch)
    _scene(replays=[dict(RECORD, ship_id="daybreak")]).draw(pygame.Surface((1280, 720)))
    assert i18n.translate("Daybreak") in texts        # the ship's name, translated



def test_a_record_without_frames_cannot_play():
    scene = _scene(replays=[dict(RECORD, frames=[])])
    assert not scene.play_button.enabled
    assert not scene.pause_button.enabled
    assert not scene.speed_btn_decrease.enabled
    scene.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    assert scene.paused is True


def test_the_record_labels_fall_back_to_dashes():
    from vector_drift.scenes.replay_render import _outcome_label, _ship_label

    assert _ship_label(None) == "--"
    assert _ship_label("ship02") == "ship02"
    assert _outcome_label("") == "--"
    assert _outcome_label("Outcome.REACHED")


def test_unreadable_numbers_show_a_dash():
    from vector_drift.scenes.replay_render import ReplayRenderMixin

    assert ReplayRenderMixin._fmt_num(float("nan")) == "--"
    assert ReplayRenderMixin._fmt_num("x") == "--"
    assert ReplayRenderMixin._fmt_num(1.234) == "1.23"

