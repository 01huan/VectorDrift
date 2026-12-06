import pygame

from vector_drift.scenes.replay import ReplayScene
from vector_drift.scenes.base import SceneManager
from vector_drift import audio


def _scene():
    pygame.display.set_mode((1280, 720))
    pygame.font.init()
    pygame.mixer.init()
    mgr = SceneManager(audio)
    mgr.session.replays = [
        {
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
    ]
    return ReplayScene(mgr)


def test_replay_draw_with_records():
    scene = _scene()
    surf = pygame.Surface((1280, 720))
    scene.draw(surf)
    assert True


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
