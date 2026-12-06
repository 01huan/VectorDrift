"""Identifier completion: registry docs, prefix matching and insertion."""

import pytest

from vector_drift.expr_completion import (
    completions_for,
    identifier_span,
    insertion_for,
)
from vector_drift.expr_registry import (
    CONSTANTS,
    DOCS,
    FUNCTIONS,
    name_doc,
    register_function,
)


def names_at(text, col):
    result = completions_for(text, col)
    return None if result is None else [item.name for item in result.items]


def entry(text, col, name):
    result = completions_for(text, col)
    return next(item for item in result.items if item.name == name)


# --- the registry's documentation ------------------------------------------------

def test_every_builtin_name_has_editor_docs():
    for name in set(FUNCTIONS) | set(CONSTANTS):
        doc = DOCS.get(name)
        assert doc is not None, name
        assert doc.signature.startswith(name)
        assert doc.summary


def test_every_editor_doc_is_translated():
    """The autocomplete help is UI text: every language must carry it."""
    from vector_drift import i18n

    texts = {doc.summary for doc in DOCS.values()} | {"Tab / Enter"}
    for language in i18n.SUPPORTED_LANGUAGES:
        if language == "en":
            continue
        catalog = i18n._CATALOGS[language]
        missing = sorted(texts - set(catalog))
        assert not missing, f"{language}: {missing}"
        for text in texts:
            # An empty or English-identical value is not a translation.
            assert catalog[text].strip() and catalog[text] != text, (language, text)


def test_an_undocumented_function_gets_a_generic_signature():
    register_function("cube", lambda value: value ** 3)
    try:
        assert name_doc("cube").signature == "cube(x)"
        assert names_at("cu", 2) == ["cube"]
    finally:
        FUNCTIONS.pop("cube", None)
        DOCS.pop("cube", None)


def test_register_function_can_supply_editor_docs():
    register_function("cube", lambda value: value ** 3,
                      signature="cube(x)", summary="x cubed.")
    try:
        assert name_doc("cube").summary == "x cubed."
        assert names_at("cu", 2) == ["cube"]
    finally:
        FUNCTIONS.pop("cube", None)
        DOCS.pop("cube", None)


# --- what counts as the identifier at the cursor ---------------------------------

@pytest.mark.parametrize("text, col, span", [
    ("sin", 3, (0, 3)),
    ("2sin", 4, (1, 4)),          # a number before the name is not part of it
    ("2x", 2, (1, 2)),
    ("x2", 2, (0, 2)),            # a digit after a name stays in the run
    ("x + co", 6, (4, 6)),
    ("sin(x)", 3, (0, 3)),        # before the bracket the name is complete
    ("sin(x)", 4, None),         # right after '(' nothing is being typed
    ("sin(x)", 2, None),         # middle of a name: never replaced
    ("2", 1, None),             # a bare number is no name
    ("", 0, None),
    ("x_1", 3, (0, 3)),
])
def test_identifier_span(text, col, span):
    assert identifier_span(text, col) == span


# --- matching --------------------------------------------------------------------

def test_matching_is_prefix_only_and_case_insensitive():
    assert names_at("SQ", 2) == ["sqrt"]
    assert names_at("zz", 2) is None


def test_an_exact_name_is_listed_first():
    names = names_at("sin", 3)
    assert names[0] == "sin"
    assert "sinh" in names


def test_constants_complete_too():
    assert "pi" in names_at("p", 1)
    assert names_at("pi", 2) == ["pi"]


def test_the_limit_bounds_the_list():
    result = completions_for("s", 1, limit=1)
    assert len(result.items) == 1


# --- insertion -------------------------------------------------------------------

def test_a_function_inserts_its_signature_with_the_first_parameter_selected():
    text, selection = insertion_for(entry("sq", 2, "sqrt"))
    assert text == "sqrt(x)"
    assert text[selection[0]:selection[1]] == "x"


def test_existing_brackets_are_kept():
    assert insertion_for(entry("si", 2, "sin"), "(x)") == ("sin", None)


def test_a_constant_inserts_just_its_name():
    assert insertion_for(entry("p", 1, "pi")) == ("pi", None)


def test_a_two_argument_signature_selects_the_whole_argument_list():
    # Typing "8" alone must leave log(8), a valid one-argument call, and
    # typing "8, 2" must give log(8, 2): no dead "base" placeholder stays.
    text, selection = insertion_for(entry("lo", 2, "log"))
    assert text == "log(x, base)"
    assert text[selection[0]:selection[1]] == "x, base"
