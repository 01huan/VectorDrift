"""Two distinct actions must keep two distinct labels.

"Play again" (the Win screen button) restarts the level. "Replays" (the main
menu button) and the "REPLAYS"/"REPLAY" headings open the saved-launch
recording viewer. The code and every translation must keep them apart.
"""

from types import SimpleNamespace

import pytest

from vector_drift import i18n
from vector_drift.scenes.base import SceneManager
from vector_drift.scenes.menu import MenuScene
from vector_drift.scenes.win import WinScene

pytestmark = pytest.mark.usefixtures("pygame_display")


def _manager():
    audio = SimpleNamespace(play=lambda *a, **k: None, toggle_mute=lambda: None,
                            start_loop=lambda *a, **k: None, stop_loop=lambda *a, **k: None)
    return SceneManager(audio)


def test_the_win_button_is_play_again_not_replay():
    scene = WinScene(_manager())

    assert scene.play_again_button.label == "Play again"
    assert not hasattr(scene, "replay_button")


def test_the_menu_button_is_the_recording_viewer():
    assert MenuScene(_manager()).replay_button.label == "Replays"


@pytest.mark.parametrize(("code", "again", "recording"), [
    ("zh-TW", "再玩一次", "重播"),
    ("ja", "もう一度遊ぶ", "リプレイ"),
    ("ko", "다시 플레이", "다시 보기"),
])
def test_translations_keep_the_two_meanings_apart(monkeypatch, tmp_path, code, again, recording):
    prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: code)
    monkeypatch.setattr(i18n, "_preferences", prefs)

    assert i18n.translate("Play again") == again
    viewer = tuple(i18n.translate(key) for key in ("Replays", "REPLAYS", "REPLAY"))
    assert recording in viewer
    assert again not in viewer
