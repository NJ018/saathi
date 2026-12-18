"""Love Talk's six scenario files against their contract (app.games.love_talk.bank), in English and
Hinglish since Phase 5E, and where the game reads them from since it became playable."""
import hashlib
import json
from pathlib import Path

import pytest

from app.games import GAMES
from app.games.love_talk import bank
from app.graph.context import content_language

FIXED = [mode for mode in bank.MODES if mode in bank.LABELS]

# Each file's ids, metadata and Hinglish text as they were before Phase 5E added the English:
# sha256 of one JSON line per record (see fingerprint). Translating must never change them.
ORIGINAL = {
    "bare_minimum": "1293263c4e4415f599481f8d53e67fa7167321cb9e493f8664e1de7911d5b2de",
    "cute_or_cringe": "7d4bdd545e7c480b5dc5ef45c83203a55185c3c7875c97c45bd1a028e0bbbc29",
    "red_flag_green_flag": "3a87c3242d0a6a7167adb1cf007714f3274d01fd62bc870bb7cba0d696f65369",
    "romantic_or_overrated": "20919066bd3726a1662d40ac137aa6f3ef0eb194555462d41e2ee909970bb41c",
    "sweet_or_too_much": "b8dee63d3e275cb0a5980c3f647d9ca5875a84c0214335ec2a64d0c2aeaa06d6",
    "love_language": "aa77c793750f0552d75212d91a7164f97facb92f21ab1082e9ea7a3057b4c54f",
}


# Each file's bytes when it moved from the repository's love_talk/ folder to scenarios/ beside the engine.
# Moving them changed nothing.
SHA256 = {
    "bare_minimum": "01d7a4c37c65f8daebfb748382e200f2069ae9f0a4bb21887747f18a03569010",
    "cute_or_cringe": "821d1fe15cf512aeaadeab109b23cb2744bab31350ba4a962f67134436520ce3",
    "red_flag_green_flag": "98ceced27e434c0a230a66a34e105edfacff65e208a7917515b42d029e745c8b",
    "romantic_or_overrated": "52bddee2c6200b147e913a5a9e23a7c694430ab8dec8b2c7de22022b3f50aa53",
    "sweet_or_too_much": "f3b3856410d674353f783518a0db88fd1523e2d812993c13777ba10b4286a837",
    "love_language": "6829a2b1e75aa139510bbd874287c9b3bb815c9061d4c006c33d8eb216f269aa",
}


def raw_file(mode):
    return json.loads((bank.SOURCE / f"{mode}.json").read_text(encoding="utf-8"))


def fingerprint(records):
    def hinglish(value):
        return value["hinglish"] if isinstance(value, dict) else value
    lines = [json.dumps([record["id"], record["mode"], record["category"], record["language"], record["adults_only"],
                         *(hinglish(record[key]) for key in ("scenario", "option_a", "option_b"))], ensure_ascii=False)
             for record in records]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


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
        assert {(scenario.language, scenario.adults_only, scenario.languages) for scenario in found.scenarios} == {
            ("hinglish", True, ("english", "hinglish"))}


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


def test_the_game_reads_the_six_files_beside_its_engine_as_they_were_moved():
    assert bank.SOURCE.parent == Path(bank.__file__).resolve().parent and bank.SOURCE.name == "scenarios"
    assert sorted(path.stem for path in bank.SOURCE.glob("*.json")) == sorted(bank.MODES)
    for mode, digest in SHA256.items():
        assert hashlib.sha256((bank.SOURCE / f"{mode}.json").read_bytes()).hexdigest() == digest, mode
    assert not (Path(bank.__file__).resolve().parents[4] / "love_talk").exists(), "one copy only"
    assert "love-talk" in GAMES and bank.load() is bank.load(), "registered, and read once per process"
    library = bank.load()
    assert {mode: len(found.scenarios) for mode, found in library.banks.items()} == dict.fromkeys(bank.MODES, 500)
    assert library.by_id("ll_0477").mode == "love_language" and library.by_id("bm_0001").text.startswith("Market se")
    assert library.by_id("xx_0001") is None
    assert library.scenarios("bare_minimum", adult=False) == [], "every scenario is for adults"
    assert len(library.scenarios("bare_minimum", adult=True)) == 500


@pytest.mark.parametrize("mode", bank.MODES)
def test_the_english_left_ids_metadata_and_hinglish_as_they_were(mode):
    assert fingerprint(raw_file(mode)) == ORIGINAL[mode]


@pytest.mark.parametrize("mode", bank.MODES)
def test_every_record_is_written_in_english_and_hinglish(mode):
    translated = ("scenario", "option_a", "option_b") if mode == "love_language" else ("scenario",)
    for record in raw_file(mode):
        for key in ("scenario", "option_a", "option_b"):
            if key in translated:
                assert list(record[key]) == ["en", "hinglish"], (record["id"], key)
            else:
                assert isinstance(record[key], str), (record["id"], key)
    found = bank.load_all()[mode]
    for scenario in found.scenarios:
        english, hinglish = scenario.in_language("english"), scenario.in_language("hinglish")
        assert english.scenario != hinglish.scenario == scenario.scenario
        assert (english.id, english.category) == (scenario.id, scenario.category)


def test_a_profile_language_picks_the_wording_through_content_language():
    scenario = bank.load_all()["red_flag_green_flag"].scenarios[0]
    english = scenario.in_language("english").scenario
    assert scenario.in_language(content_language("english")).scenario == english
    assert scenario.in_language(content_language("hindi")).scenario == scenario.scenario != english
    assert scenario.in_language(content_language("hinglish")).scenario == scenario.scenario


@pytest.mark.parametrize("mode", FIXED)
def test_fixed_labels_read_the_same_in_both_languages(mode):
    for scenario in bank.load_all()[mode].scenarios:
        for language in ("english", "hinglish"):
            shown = scenario.in_language(language)
            assert (shown.option_a, shown.option_b) == bank.LABELS[mode], (scenario.id, language)


def test_love_language_options_are_translated_as_a_pair():
    found = bank.load_all()["love_language"]
    english = [scenario.in_language("english") for scenario in found.scenarios]
    assert len({(shown.option_a, shown.option_b) for shown in english}) == 500
    for scenario, shown in zip(found.scenarios, english):
        assert shown.option_a.casefold() != shown.option_b.casefold(), scenario.id
        assert scenario.in_language("hinglish").option_a == scenario.option_a
        assert scenario.in_language("hinglish").option_b == scenario.option_b


def test_no_english_scenario_repeats_across_the_six_files():
    english = [" ".join(scenario.in_language("english").scenario.casefold().split())
               for found in bank.load_all().values() for scenario in found.scenarios]
    assert len(english) == len(set(english)) == 3000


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
