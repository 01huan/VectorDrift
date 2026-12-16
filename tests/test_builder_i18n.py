"""The Builder's player text has a translation in every shipped language."""

import pytest

from vector_drift import i18n
from vector_drift.scenes import game_builder

LANGUAGES = ("zh-TW", "ja", "ko")
TEXTS = [*game_builder.TAB_LABELS, "+ Add block", game_builder.DETACHED_TEXT, game_builder.TYPED_TEXT,
         game_builder.REUSE_LABEL, game_builder.CONFIRM_TITLE, "Replace", "Cancel"]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("text", TEXTS)
def test_every_builder_text_has_a_translation(language, text):
    catalog = i18n._CATALOGS[language]
    assert text in catalog and catalog[text].strip() and catalog[text] != text
