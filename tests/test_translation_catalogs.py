"""Structural regression tests for the shipped translation catalogs.

Python keeps the last value when a dict literal repeats a key, so a duplicated
entry is silently ignored and can hide a stale or conflicting translation.
These tests make the catalogs accountable:

* every translation module is AST-scanned for repeated dict keys;
* the shipped catalogs (zh-TW, ja, ko) cover exactly the same keys;
* English is the identity catalog (there is no dict: unknown text is returned
  unchanged), which is what every lookup falls back to;
* each translation keeps its English key's ``{placeholder}`` set and both
  sides format cleanly;
* no template contains a stray (unmatched) brace;
* ``i18n.t()`` never raises for any catalog key, and a missing entry falls
  back to the English text.
"""

import ast
from pathlib import Path
from string import Formatter

import pytest

from vector_drift import i18n
from vector_drift.data_models import SHIPS

CATALOG_LANGUAGES = ("zh-TW", "ja", "ko")
ALL_LANGUAGES = ("en",) + CATALOG_LANGUAGES
_PACKAGE = Path(i18n.__file__).resolve().parent
TRANSLATION_MODULES = sorted(_PACKAGE.glob("translations*.py")) + [_PACKAGE / "i18n.py"]


class _AnyValue:
    """A value that accepts any format spec, conversion, index or attribute.

    Catalog templates are formatted with arbitrary placeholders
    (``{count}``, ``{x:.2f}``, ``{saved.name}``); the point here is only that
    the template itself is well formed, not what the values are.
    """

    def __format__(self, spec):
        return "X"

    def __getitem__(self, key):
        return self

    def __getattr__(self, name):
        return self


def _fields(template: str) -> list[str]:
    """Placeholder names in ``template``; raises ValueError on a stray brace."""
    return [name for _literal, name, _spec, _conversion in Formatter().parse(template)
            if name is not None]


def _root(name: str) -> str:
    """The base value of a field such as ``saved.name`` or ``items[0]``."""
    return name.split(".")[0].split("[")[0]


def _values(template: str, sample: object) -> dict[str, object]:
    """Format arguments for ``template``: ``sample`` for plain fields.

    Attribute/index fields (``{saved.name}``) get a permissive value instead.
    """
    return {_root(name): _AnyValue() if name != _root(name) else sample
            for name in _fields(template)}


def _duplicate_dict_keys(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    duplicates: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        seen: dict[str, int] = {}
        for key in node.keys:
            if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
                continue
            if key.value in seen:
                duplicates.append(f"{key.value!r} (lines {seen[key.value]} and {key.lineno})")
            seen[key.value] = key.lineno
    return duplicates


@pytest.fixture
def language(monkeypatch, tmp_path, request):
    """Select ``request.param`` for the duration of one test."""
    prefs = i18n.LanguagePreferences(
        tmp_path / "settings.json", system_locale=lambda: "en_US")
    prefs.set_language(request.param)
    monkeypatch.setattr(i18n, "_preferences", prefs)
    i18n._translate.cache_clear()
    yield request.param
    i18n._translate.cache_clear()


@pytest.mark.parametrize("path", TRANSLATION_MODULES, ids=lambda path: path.name)
def test_translation_modules_have_no_duplicate_dict_keys(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    assert any(isinstance(node, ast.Dict) for node in ast.walk(tree)), path
    assert _duplicate_dict_keys(path) == []


def test_shipped_catalogs_have_the_same_keys():
    # English is the fallback, not a dict: a partial translation is allowed at
    # runtime (tested below).  The *shipped* catalogs are maintained as a
    # complete set, so any drift between them is a regression, not a feature.
    catalogs = {language: i18n._CATALOGS.get(language, {}) for language in CATALOG_LANGUAGES}
    reference = set(catalogs["zh-TW"])
    assert reference
    for language in CATALOG_LANGUAGES[1:]:
        keys = set(catalogs[language])
        assert keys == reference, (
            f"{language}: missing {sorted(reference - keys)[:10]}, "
            f"unexpected {sorted(keys - reference)[:10]}")


@pytest.mark.parametrize("language", CATALOG_LANGUAGES)
def test_placeholders_match_between_english_key_and_translation(language):
    mismatches = [
        f"{key!r} -> {value!r}"
        for key, value in i18n._CATALOGS[language].items()
        if set(_fields(key)) != set(_fields(value))
    ]
    assert mismatches == []


@pytest.mark.parametrize("language", CATALOG_LANGUAGES)
def test_every_catalog_template_formats_cleanly(language):
    failures = []
    for key, value in i18n._CATALOGS[language].items():
        # A pair is sound when one sample value formats both the English key
        # and its translation: "{v:d}" vs "{v:s}" would leave no common type.
        last_error = None
        for sample in ("text", 5, 5.0):
            try:
                key.format(**_values(key, sample))
                value.format(**_values(value, sample))
            except (KeyError, IndexError, ValueError, TypeError, AttributeError) as exc:
                last_error = exc
                continue
            break
        else:
            failures.append(f"{key!r} -> {value!r}: {last_error!r}")
    assert failures == []


@pytest.mark.parametrize("language", CATALOG_LANGUAGES)
def test_catalog_text_has_no_stray_braces(language):
    problems = []
    for key, value in i18n._CATALOGS[language].items():
        for text in (key, value):
            try:
                rendered = text.format(**_values(text, _AnyValue()))
            except ValueError as exc:      # unmatched "{" or "}"
                problems.append(f"{text!r}: {exc}")
                continue
            if "{" in rendered or "}" in rendered:
                problems.append(f"{text!r}: brace survives formatting")
    assert problems == []


@pytest.mark.parametrize("language", ALL_LANGUAGES, indirect=True)
def test_t_never_crashes_for_any_catalog_key(language):
    # English has no dict; every key is still an English template, so t() must
    # render it in every language without raising.
    keys = set().union(*(set(catalog) for catalog in i18n._CATALOGS.values()))
    for key in keys:
        rendered = i18n.t(key, **_values(key, _AnyValue()))
        assert isinstance(rendered, str)


@pytest.mark.parametrize("language", ["zh-TW"], indirect=True)
def test_a_missing_entry_falls_back_to_english(language, monkeypatch):
    key = "Start"
    catalog = i18n._CATALOGS[language]
    assert i18n.translate(key) == catalog[key] != key

    monkeypatch.delitem(catalog, key)
    i18n._translate.cache_clear()
    assert i18n.translate(key) == key

    template = "Level {level}"
    monkeypatch.delitem(catalog, template)
    assert i18n.t(template, level=5) == "Level 5"


@pytest.mark.parametrize("language", CATALOG_LANGUAGES)
def test_every_ship_name_is_translated_with_its_number(language):
    catalog = i18n._CATALOGS[language]
    word = catalog["ship01"].removesuffix(" 01")
    for ship in SHIPS.values():
        if ship.id != "daybreak":
            assert catalog.get(ship.name) == f"{word} {ship.id.removeprefix('ship')}"
