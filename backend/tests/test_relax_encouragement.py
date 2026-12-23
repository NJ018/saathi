"""Companions' Relax Together lines: written in advance, in all three languages, and kind. No model is asked."""
import re

import pytest

from app.personas.registry import CHARACTERS
from app.relax import content, encouragement

LANGUAGES = ("english", "hinglish", "hindi")
# Verb forms that would assume the user's gender ("thak gaye ho", "kar sakti ho", "आओगे").
USER_GENDERED = {
    "hinglish": re.compile(r"\b(?:rahe|rahi|gaye|gayi|sakte|sakti|thake|thaki|baithe|baithi) ho\b|\b\w+(?:oge|ogi)\b", re.IGNORECASE),
    "hindi": re.compile(r"(?:रहे|रही|गए|गई|सकते|सकती|थके|थकी|बैठे|बैठी) हो|\S+(?:ोगे|ोगी)(?=[\s।?!,]|$)"),
}
# A companion's own verbs: "main baithi hoon" is hers, "main baitha hoon" his.
SELF = {
    "woman": re.compile(r"\b(?:baitha|raha|gaya|karta|chahta) hoon\b|(?:बैठा|रहा|गया|करता|चाहता) हूँ"),
    "man": re.compile(r"\b(?:baithi|rahi|gayi|karti|chahti) hoon\b|(?:बैठी|रही|गई|करती|चाहती) हूँ"),
}
PRESSURE = re.compile(r"\b(?:don't stop|keep going|you must|you have to|disappoint|let me down|for me)\b", re.IGNORECASE)
MEDICAL = re.compile(r"\b(?:cure|treat|therapy|diagnos\w*|disorder|heal\w*|symptom\w*|medicine)\b", re.IGNORECASE)


def every_line():
    for character, moments in encouragement.LINES.items():
        for moment, languages in moments.items():
            for language, options in languages.items():
                for index, line in enumerate(options):
                    yield character, moment, language, index, line


def test_every_companion_has_lines_for_every_moment_in_every_language():
    assert sorted(encouragement.LINES) == sorted(CHARACTERS)
    for character, moments in encouragement.LINES.items():
        assert set(moments) == set(encouragement.MOMENTS), character
        for moment, languages in moments.items():
            assert set(languages) == set(LANGUAGES), (character, moment)
            counts = {len(options) for options in languages.values()}
            assert len(counts) == 1 and counts.pop() >= 2, (character, moment, "the same lines in each language")


def test_each_language_is_in_its_own_script_and_short():
    for character, moment, language, index, line in every_line():
        content.check_script(f"{character}.{moment}.{index}", language, line.replace("{child}", ""))
        assert len(line) <= 140, (character, moment, language, index)


def test_lines_never_assume_the_users_gender_and_companions_speak_as_themselves():
    for character, moment, language, index, line in every_line():
        where = (character, moment, language, index, line)
        if language in USER_GENDERED:
            assert not USER_GENDERED[language].search(line), where
        assert not SELF[CHARACTERS[character].gender].search(line), where


def test_only_papa_and_maa_use_the_chosen_form_of_address():
    for character, moment, language, index, line in every_line():
        if "{child}" in line:
            assert character in ("papa", "maa"), (character, moment, language, index)
    assert encouragement.text("maa.start.0", "hindi", "feminine") == "आओ बेटी, थोड़ी देर मेरे पास बैठो।"
    assert encouragement.text("papa.start.1", "english", None) == "Take your time, dear. There's no hurry."
    assert encouragement.text("papa.start.1", "hinglish", "masculine") == "Aaram se beta, koi jaldi nahi hai."


def test_lines_press_no_one_and_make_no_medical_claims():
    for character, moment, language, index, line in every_line():
        if language == "english":
            assert not PRESSURE.search(line), (character, moment, line)
            assert not MEDICAL.search(line), (character, moment, line)


@pytest.mark.parametrize("seed", ["a", "b", "c"])
def test_a_recent_line_is_avoided_while_another_is_left(seed):
    first = encouragement.pick("meera", "requested", [], seed)
    second = encouragement.pick("meera", "requested", [first], seed)
    assert first != second
    assert encouragement.pick("meera", "requested", ["meera.requested.0", "meera.requested.1"], seed) is not None
    assert encouragement.pick(None, "start", [], seed) is None
    assert encouragement.text("nobody.start.0", "english", None) is None


def test_sessions_show_the_companions_line_in_the_session_language_and_ask_no_model(local_client, fake_models):
    with local_client() as client:
        client.put("/profile", json={"preferred_name": "Asha", "age": 16, "preferred_language": "english", "hindi_address": "feminine"})
        session = client.post("/relax/sessions", json={"request_id": "req-encourage-01", "activity": "focus", "companion": "maa",
                                                       "language": "hindi", "start": True}).json()
        line = session["encouragement"]
        assert line["moment"] == "start" and line["companion"] == "maa" and line["seq"] == 1
        assert line["text"] in [option.replace("{child}", "बेटी") for option in encouragement.LINES["maa"]["start"]["hindi"]]
        asked = client.post(f"/relax/sessions/{session['id']}/encourage", json={"version": session["version"]}).json()
        assert asked["encouragement"]["moment"] == "requested" and asked["encouragement"]["seq"] == 2
        client.post(f"/relax/sessions/{session['id']}/actions", json={"type": "end", "version": asked["version"]})
        teen = client.post("/relax/sessions", json={"request_id": "req-encourage-02", "activity": "focus", "companion": "kiara",
                                                    "start": True})
        assert teen.status_code == 403, "a Partner is for adults, with or without encouragement"
    fake_models["chat"].invoke.assert_not_called()
    fake_models["guard"].invoke.assert_not_called()
