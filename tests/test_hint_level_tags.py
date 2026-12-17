"""{level:ID} tags in hint text: shown as the level's current number.

A hint that refers to another level names it by id ({level:2}); the player
sees "Level N" with that level's number today, in their language. The text
is translated first (catalog keys keep the tags), then the tags are filled.
"""

import pygame
import pytest

from vector_drift import config, data, i18n
from vector_drift.hints import HintAnswer, LevelHint
from vector_drift.scenes import hint_popup as hint_popup_module
from vector_drift.scenes.hint_popup import HintPopup


@pytest.fixture
def set_language(monkeypatch, tmp_path):
    def choose(language):
        prefs = i18n.LanguagePreferences(tmp_path / "settings.json", system_locale=lambda: "en_US")
        prefs.set_language(language)
        monkeypatch.setattr(i18n, "_preferences", prefs)
        i18n._translate.cache_clear()
    yield choose
    i18n._translate.cache_clear()


def _reorder(monkeypatch, order):
    by_id = {level.id: level for level in data.LEVELS}
    monkeypatch.setattr(data, "LEVELS", [by_id[level_id] for level_id in order])


def test_a_tag_shows_the_levels_number_in_english(set_language):
    set_language("en")
    assert i18n.render_level_tags("Like in {level:1}, push right.") == "Like in Level 1, push right."
    assert i18n.render_level_tags("{level:2}'s swirl and {level:7}") == (
        f"Level {data.level_number(2)}'s swirl and Level {data.level_number(7)}")
    assert i18n.render_level_tags("No tag here.") == "No tag here."


def test_a_tag_follows_the_level_when_it_moves(set_language, monkeypatch):
    set_language("en")
    _reorder(monkeypatch, (1, 5, 2))
    assert i18n.render_level_tags("the swirl from {level:2}") == "the swirl from Level 3"
    assert i18n.render_level_tags("{level:5}") == "Level 2"


@pytest.mark.parametrize("language, expected", [
    ("zh-TW", "第 3 關"),
    ("ja", "第 3 ステージ"),
    ("ko", "3단계"),
])
def test_a_tag_uses_each_languages_wording(set_language, monkeypatch, language, expected):
    set_language(language)
    _reorder(monkeypatch, (1, 5, 2))
    assert i18n.render_level_tags("{level:2}") == expected


def test_hint_text_is_translated_before_the_tags_are_filled(set_language, monkeypatch):
    key = "Reuse the swirl from {level:2}, turned around."
    monkeypatch.setitem(i18n._CATALOGS["zh-TW"], key, "把{level:2}的漩渦反過來用。")
    set_language("zh-TW")
    _reorder(monkeypatch, (1, 5, 2))
    assert i18n.hint_text(key) == "把第 3 關的漩渦反過來用。"
    set_language("en")
    assert i18n.hint_text(key) == "Reuse the swirl from Level 3, turned around."


def test_tagged_catalog_keys_are_not_reverse_templates(monkeypatch):
    # A tag is not a value to capture: a tagged key must never turn rendered
    # English ("... Level 3 ...") into a half-translated sentence.
    key = "Reuse the swirl from {level:2}, turned around."
    monkeypatch.setitem(i18n._CATALOGS["zh-TW"], key, "把{level:2}的漩渦反過來用。")
    monkeypatch.setattr(i18n, "_TEMPLATE_PATTERNS", {})
    i18n._build_template_patterns()
    patterns = [pattern.pattern for index in i18n._TEMPLATE_PATTERNS.values()
                for entries in index.values() for pattern, _pieces in entries]
    assert not any("swirl" in pattern for pattern in patterns)


@pytest.mark.usefixtures("pygame_display")
def test_the_hint_popup_shows_numbers_not_tags(set_language, monkeypatch):
    set_language("en")
    _reorder(monkeypatch, (1, 5, 2))
    hint = LevelHint(level_id=1, steps=("Use the swirl from {level:2}.",),
                     answer_note="{level:2}'s swirl:",
                     answers=(HintAnswer(fx="-y", fy="x", label="Like {level:5}"),))
    popup = HintPopup(hint)
    drawn = []
    real = hint_popup_module.draw_text

    def spy(surface, text, *args, **kwargs):
        drawn.append(str(text))
        return real(surface, text, *args, **kwargs)

    monkeypatch.setattr(hint_popup_module, "draw_text", spy)
    surface = pygame.Surface((config.WINDOW_W, config.WINDOW_H))
    popup.draw(surface)
    popup.page = popup.answer_page
    popup.draw(surface)
    text = " ".join(drawn)
    assert "{level" not in text
    assert "Use the swirl from Level 3." in text
    assert "Level 3's swirl:" in text
    assert "Like Level 2" in text


# --- the shipped hints use tags, never hard-coded numbers -----------------------------
def _hint_texts():
    """Every step, answer note and answer label in hints.toml."""
    from vector_drift.hints import hint_sections, load_hints

    texts = []
    for hint in load_hints().values():
        for section in hint_sections(hint):
            texts.extend(section.steps)
            texts.append(section.answer_note)
            texts.extend(answer.label for answer in section.answers if answer.label)
    return texts


def test_hints_toml_has_no_hard_coded_level_numbers():
    import re
    from vector_drift.hints import HINTS_PATH

    raw = HINTS_PATH.read_text(encoding="utf-8")
    assert re.findall(r".{0,30}\b[Ll]evel \d+.{0,10}", raw) == []


def test_every_tag_names_a_fixed_level():
    fixed = {level.id for level in data.LEVELS}
    tagged = [(text, int(level_id)) for text in _hint_texts()
              for level_id in i18n.LEVEL_TAG_RE.findall(text)]
    assert tagged, "no hint refers to another level"
    assert [(text, level_id) for text, level_id in tagged if level_id not in fixed] == []


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_every_tagged_hint_is_translated_with_the_same_tags(language):
    catalog = i18n._CATALOGS[language]
    problems = []
    for text in _hint_texts():
        tags = sorted(i18n.LEVEL_TAG_RE.findall(text))
        if not tags:
            continue
        if text not in catalog:
            problems.append(f"missing: {text!r}")
        elif sorted(i18n.LEVEL_TAG_RE.findall(catalog[text])) != tags:
            problems.append(f"tags differ: {text!r} -> {catalog[text]!r}")
    assert problems == []


# --- hints fit the campaign order --------------------------------------------------------
def _hint_texts_by_level():
    """(level id, text) for every step, answer note and answer label in hints.toml."""
    from vector_drift.hints import hint_sections, load_hints

    for level_id, hint in load_hints().items():
        for section in hint_sections(hint):
            for text in (*section.steps, section.answer_note,
                         *(answer.label for answer in section.answers if answer.label)):
                yield level_id, text


def test_a_hint_only_refers_to_levels_played_before_it():
    later = [(level_id, int(ref), text[:60]) for level_id, text in _hint_texts_by_level()
             for ref in i18n.LEVEL_TAG_RE.findall(text)
             if data.level_number(int(ref)) >= data.level_number(level_id)]
    assert later == []


def test_the_swirl_hint_introduces_the_swirl():
    from vector_drift.hints import get_hint

    steps = get_hint(2).steps
    assert steps[0] == ("A rock blocks the middle again. This level introduces a new kind of force: "
                        "one that turns the ship around a point instead of pulling it toward a line.")
    assert steps[1].startswith("Try a swirl")
    assert "{level:15}" not in " ".join(steps)       # it does not say the pull cannot work


def test_the_first_blast_hint_names_the_pull_from_first_pull():
    from vector_drift.hints import get_hint

    last = get_hint(3).steps[-1]
    assert last.startswith("Together, Fy = -x - 2y works like a spring")
    assert last.endswith("It is the pull from {level:15}, with the line tilted.")


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko"])
def test_the_new_swirl_and_first_blast_steps_are_translated(language):
    from vector_drift.hints import get_hint

    catalog = i18n._CATALOGS[language]
    for text in (get_hint(2).steps[0], get_hint(3).steps[-1]):
        assert text in catalog
    assert not [key for key in catalog if key.startswith("A rock blocks the middle. Pushing")]
