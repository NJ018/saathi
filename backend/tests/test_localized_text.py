"""Bank text in one or two languages (app.games.localized): which wording a content language gets, and
which values a bank must reject. Data only: nothing is translated."""
import pytest

from app.games import localized
from app.graph.context import content_language

BOTH = {"en": "Which would you keep?", "hinglish": "Tum kya rakhoge?"}


def test_plain_text_comes_back_as_it_is_in_any_language():
    for language in ("english", "hinglish", "en"):
        assert localized.resolve_localized_text("Tum kya rakhoge?", language) == "Tum kya rakhoge?"


def test_a_bilingual_value_gives_the_wording_of_the_language_asked_for():
    assert localized.resolve_localized_text(BOTH, "english") == "Which would you keep?"
    assert localized.resolve_localized_text(BOTH, "en") == "Which would you keep?"
    assert localized.resolve_localized_text(BOTH, "hinglish") == "Tum kya rakhoge?"


@pytest.mark.parametrize("preference, wording", [
    ("english", "Which would you keep?"), ("hinglish", "Tum kya rakhoge?"), ("hindi", "Tum kya rakhoge?"),
    (None, "Which would you keep?"), ("french", "Which would you keep?"),
])
def test_an_account_preference_reaches_bank_text_only_through_content_language(preference, wording):
    assert localized.resolve_localized_text(BOTH, content_language(preference)) == wording


@pytest.mark.parametrize("language", ["hindi", "english ", "English", "fr", "", None])
def test_only_content_languages_and_their_bank_keys_are_accepted(language):
    with pytest.raises(ValueError):
        localized.resolve_localized_text(BOTH, language)
    with pytest.raises(ValueError):
        localized.resolve_localized_text("Plain text", language)


def test_there_is_one_mapping_between_content_languages_and_bank_keys():
    assert localized.KEYS == {"english": "en", "hinglish": "hinglish"}
    assert localized.LANGUAGES == ("english", "hinglish")
    assert [localized.key(language) for language in ("english", "en", "hinglish")] == ["en", "en", "hinglish"]
    assert [localized.content(language) for language in ("en", "english", "hinglish")] == ["english", "english", "hinglish"]


@pytest.mark.parametrize("value, reason", [
    ("", "empty text"),
    ("   \n", "empty text"),
    (7, "not text"),
    (None, "not text"),
    (["Which?", "Kya?"], "not text"),
    ({"en": "Which?"}, "no hinglish wording"),
    ({"hinglish": "Kya?"}, "no en wording"),
    ({}, "no en or hinglish wording"),
    ({"english": "Which?", "hinglish": "Kya?"}, "no en wording"),
    ({"en": "Which?", "hinglish": "Kya?", "hindi": "क्या?"}, "a language other than en and hinglish"),
    ({"en": "Which?", "hinglish": "  "}, "a wording is empty or not text"),
    ({"en": 7, "hinglish": "Kya?"}, "a wording is empty or not text"),
    ({"en": {"en": "Which?"}, "hinglish": "Kya?"}, "a wording is empty or not text"),
])
def test_malformed_values_are_rejected_with_a_reason(value, reason):
    assert localized.problem(value) == reason
    with pytest.raises(ValueError, match=reason):
        localized.resolve_localized_text(value, "english")


def test_reasons_never_quote_the_text():
    secret = "a sentence nobody should see in a log"
    for value in ({"en": secret}, {"en": secret, "hinglish": secret, "fr": secret}, {"en": secret, "hinglish": ""}):
        assert secret not in localized.problem(value)


def test_unicode_comes_back_unchanged():
    value = {"en": "“Café” — naïve 🎬", "hinglish": "चाय ya coffee? ‘Achha’ 😄"}
    assert localized.resolve_localized_text(value, "english") == "“Café” — naïve 🎬"
    assert localized.resolve_localized_text(value, "hinglish") == "चाय ya coffee? ‘Achha’ 😄"
    assert localized.resolve_localized_text("हाथी 🐘", "english") == "हाथी 🐘"


def test_wordings_label_plain_text_with_its_record_language_never_another():
    assert localized.wordings("Tum kya rakhoge?", "hinglish") == {"hinglish": "Tum kya rakhoge?"}
    assert localized.wordings(BOTH, "hinglish") == {"english": "Which would you keep?", "hinglish": "Tum kya rakhoge?"}
    with pytest.raises(ValueError):
        localized.wordings({"en": "Which?"}, "english")


def test_a_record_translated_only_in_part_is_mixed():
    assert localized.mixed([BOTH, "Plain"])
    assert not localized.mixed([BOTH, BOTH]) and not localized.mixed(["One", "Two"]) and not localized.mixed([])
