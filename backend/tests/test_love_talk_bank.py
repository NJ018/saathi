"""Love Talk's six scenario files against their contract (app.games.love_talk.bank), and the bilingual
records Phase 5 may add. Checks only: Love Talk has no engine, endpoint or model call."""
import json

import pytest

from app.games import GAMES
from app.games.love_talk import bank

FIXED = [mode for mode in bank.MODES if mode in bank.LABELS]


def test_the_six_files_load_whole_and_in_order():
    loaded = bank.load_all()
    assert list(loaded) == list(bank.MODES)
    for mode, found in loaded.items():
        raw = json.loads((bank.SOURCE / f"{mode}.json").read_text(encoding="utf-8"))
        assert (len(found.scenarios), found.rejected) == (500, ()), mode
        assert [scenario.id for scenario in found.scenarios] == [f"{bank.PREFIXES[mode]}_{number:04}" for number in range(1, 501)]
        assert [scenario.id for scenario in found.scenarios] == [record["id"] for record in raw]
        assert all(set(record) == bank.FIELDS for record in raw)
        assert len({scenario.category for scenario in found.scenarios}) == 10, mode
        assert {(scenario.language, scenario.adults_only, scenario.wordings) for scenario in found.scenarios} == {("hinglish", True, ())}


@pytest.mark.parametrize("mode", FIXED)
def test_fixed_modes_answer_every_scenario_with_their_own_labels(mode):
    found = bank.load_all()[mode]
    assert {(scenario.option_a, scenario.option_b) for scenario in found.scenarios} == {bank.LABELS[mode]}


def test_love_language_compares_two_love_languages_with_options_of_its_own():
    found = bank.load_all()["love_language"]
    assert len({(scenario.option_a, scenario.option_b) for scenario in found.scenarios}) == 500
    for scenario in found.scenarios:
        first, second = scenario.category.split("_vs_")
        assert first in bank.LOVE_LANGUAGES and second in bank.LOVE_LANGUAGES and first != second


def test_love_talk_stays_unregistered():
    assert "love_talk" not in GAMES and not any("love" in key for key in GAMES)


def flags(**changes):
    base = {"id": "rf_9001", "mode": "red_flag_green_flag", "category": "trust_honesty", "language": "hinglish",
            "scenario": {"en": "Your partner tells you their plans honestly, even when they're boring.",
                         "hinglish": "Partner apne plans honestly bataye, chahe boring hi kyun na hon."},
            "option_a": "Red Flag", "option_b": "Green Flag", "adults_only": True}
    return {**base, **changes}


def love(**changes):
    base = {"id": "ll_9001", "mode": "love_language", "category": "quality_time_vs_thoughtful_gifts",
            "language": "hinglish",
            "scenario": {"en": "What would feel more special after a long week?",
                         "hinglish": "Lambe hafte ke baad kya zyada special lagega?"},
            "option_a": {"en": "A quiet evening walk together", "hinglish": "Saath mein shaant shaam ki walk"},
            "option_b": {"en": "A small book picked just for you", "hinglish": "Sirf tumhare liye chuni chhoti si kitaab"},
            "adults_only": True}
    return {**base, **changes}


def test_a_bilingual_scenario_keeps_the_fixed_labels_as_they_are():
    scenario = bank.read([flags()], "red_flag_green_flag").scenarios[0]
    assert scenario.scenario == "Partner apne plans honestly bataye, chahe boring hi kyun na hon."
    english = scenario.in_language("english")
    assert english.scenario.startswith("Your partner") and (english.option_a, english.option_b) == ("Red Flag", "Green Flag")
    assert english.id == scenario.id and scenario.languages == ("english", "hinglish")


def test_love_language_options_change_language_with_their_scenario():
    scenario = bank.read([love()], "love_language").scenarios[0]
    english = scenario.in_language("english")
    assert (english.option_a, english.option_b) == ("A quiet evening walk together", "A small book picked just for you")
    assert (scenario.option_a, scenario.option_b) == ("Saath mein shaant shaam ki walk", "Sirf tumhare liye chuni chhoti si kitaab")


@pytest.mark.parametrize("mode, record, reason", [
    ("red_flag_green_flag", flags(option_a={"en": "Red Flag", "hinglish": "Laal Jhanda"}), "options must be the mode's own labels"),
    ("red_flag_green_flag", flags(option_a="Red flag"), "options must be the mode's own labels"),
    ("red_flag_green_flag", flags(option_a="Green Flag", option_b="Red Flag"), "options must be the mode's own labels"),
    ("red_flag_green_flag", flags(scenario={"en": "Honest plans."}), "scenario: no hinglish wording"),
    ("red_flag_green_flag", flags(scenario={"en": "Too short", "hinglish": "Partner apne plans honestly bataye."}),
     "scenario length"),
    ("red_flag_green_flag", flags(language="hindi"), "language must be english or hinglish"),
    ("red_flag_green_flag", flags(mode="cute_or_cringe"), "mode doesn't match the file"),
    ("red_flag_green_flag", flags(id="cc_9001"), "id doesn't match rf_number"),
    ("red_flag_green_flag", flags(id="rf_01"), "id doesn't match rf_number"),
    ("red_flag_green_flag", flags(category="Trust Honesty"), "category isn't snake_case"),
    ("red_flag_green_flag", flags(adults_only="yes"), "adults_only must be true or false"),
    ("red_flag_green_flag", flags(selected_option="A"), "unknown field selected_option"),
    ("love_language", love(option_b="Ek chhoti si kitaab"), "only some text is in both languages"),
    ("love_language", love(category="quality_time_vs_quality_time"), "a Love Language category must compare two love languages"),
    ("love_language", love(category="quality_time_vs_physical_touch"), "a Love Language category must compare two love languages"),
    ("love_language", love(option_b={"en": "a quiet evening WALK together", "hinglish": "Kitaab"}), "the two options are the same"),
])
def test_bad_records_are_left_out_never_repaired(mode, record, reason):
    found = bank.read([record], mode)
    assert found.scenarios == () and found.rejected == ((record["id"], reason),)


def test_a_scenario_repeated_in_either_language_is_a_duplicate():
    plain = flags(id="rf_9002", language="english", scenario="Your partner tells you their  plans honestly, even when they're boring.")
    found = bank.read([flags(), plain], "red_flag_green_flag")
    assert [scenario.id for scenario in found.scenarios] == ["rf_9001"] and found.rejected == (("rf_9002", "duplicate"),)


def test_old_and_bilingual_records_share_a_file():
    plain = {**flags(id="rf_9003"), "scenario": "Partner har baat pe tumhari raay pooche, chhoti ho ya badi."}
    found = bank.read([plain, flags()], "red_flag_green_flag")
    assert [len(scenario.wordings) for scenario in found.scenarios] == [0, 2]


def test_an_unknown_or_unreadable_file_gives_an_empty_bank(tmp_path):
    assert bank.read([flags()], "flags").rejected == (("file", "unknown mode"),)
    broken = tmp_path / "cute_or_cringe.json"
    broken.write_text("{", encoding="utf-8")
    assert bank.load_file(broken).rejected == (("file", "unreadable or not JSON"),)
