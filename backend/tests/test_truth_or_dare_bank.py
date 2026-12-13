"""Truth or Dare's prompt bank: the shipped file, record checks, and who may be asked what."""
import json

import pytest

from app.games.truth_or_dare import bank
from app.personas.registry import CHARACTERS


def record(**changes):
    base = {"id": "aarav_truth_001", "persona": "aarav", "type": "truth", "target": "user",
            "category": "funny_playful", "language": "hinglish", "prompt": "Sabse funny cheez kya hai?",
            "group_safe": True, "adults_only": False}
    return {**base, **changes}


def test_the_shipped_bank_loads_whole():
    loaded = bank.load()
    assert (len(loaded.prompts), loaded.rejected, loaded.ignored) == (1000, (), 0)
    assert len({prompt.id for prompt in loaded.prompts}) == 1000
    assert {prompt.persona for prompt in loaded.prompts} == set(CHARACTERS)


def test_every_companion_has_truths_and_dares_for_the_user_alone():
    loaded = bank.load()
    for key in CHARACTERS:
        for kind in bank.TYPES:
            assert loaded.eligible(key, kind, group=False, adult=True), (key, kind)


def test_group_tables_only_get_group_safe_prompts():
    loaded = bank.load()
    for key in CHARACTERS:
        found = loaded.eligible(key, "truth", group=True, adult=True)
        assert all(prompt.group_safe for prompt in found)
    # Partner prompts are personal: none are asked in front of others.
    assert not loaded.eligible("kiara", "truth", group=True, adult=True)
    assert not loaded.eligible("aditya", "dare", group=True, adult=True)


def test_adults_only_companions_ask_nothing_of_a_minor_whatever_the_flag_says():
    loaded = bank.load()
    assert not loaded.eligible("kiara", "truth", group=False, adult=False)
    assert all(prompt.adults_only for prompt in loaded.prompts if prompt.persona in ("kiara", "aditya"))
    flagged = bank.read([record(id="kiara_truth_001", persona="kiara", adults_only=False)])
    assert flagged.prompts[0].adults_only


def test_minors_never_get_adults_only_prompts():
    loaded = bank.load()
    for key in CHARACTERS:
        for kind in bank.TYPES:
            assert not any(prompt.adults_only for prompt in loaded.eligible(key, kind, group=False, adult=False))


@pytest.mark.parametrize("changes, reason", [
    ({"persona": "stranger", "id": "stranger_truth_001"}, "unknown persona"),
    ({"type": "secret"}, "type must be truth or dare"),
    ({"target": "everyone"}, "target must be user or companion"),
    ({"category": "spicy"}, "unknown category"),
    ({"language": "french"}, "unknown language"),
    ({"id": "aarav_dare_001"}, "id doesn't match persona_type_number"),
    ({"id": "meera_truth_001"}, "id doesn't match persona_type_number"),
    ({"prompt": "Kya?"}, "prompt length"),
    ({"prompt": "x" * 301 + "?"}, "prompt length"),
    ({"prompt": "Tell me your funniest story."}, "a truth must be a question"),
    ({"group_safe": "yes"}, "group_safe and adults_only must be true or false"),
    ({"prompt": 4}, "a text field isn't text"),
    ({"extra": 1}, "unknown field extra"),
])
def test_bad_records_are_left_out_never_repaired(changes, reason):
    bad = record(**changes)
    loaded = bank.read([bad])
    assert loaded.prompts == () and loaded.rejected == ((bad["id"], reason),)


def test_missing_fields_and_non_objects_are_rejected():
    incomplete = record()
    del incomplete["category"]
    loaded = bank.read([incomplete, "not a record"])
    assert loaded.rejected == (("aarav_truth_001", "missing category"), ("#1", "not an object"))


def test_duplicates_after_the_first_are_rejected():
    loaded = bank.read([record(), record(prompt="Doosra sawaal kya hai?"),
                        record(id="aarav_truth_002", prompt="  sabse FUNNY   cheez kya hai?")])
    assert [prompt.id for prompt in loaded.prompts] == ["aarav_truth_001"]
    assert [reason for _, reason in loaded.rejected] == ["duplicate", "duplicate"]


def test_companion_targeted_records_are_ignored_not_used():
    loaded = bank.read([record(target="companion"), record(id="aarav_truth_002", prompt="Kaunsa gaana pasand hai?")])
    assert [prompt.id for prompt in loaded.prompts] == ["aarav_truth_002"] and loaded.ignored == 1


def test_a_dare_needs_no_question_mark():
    loaded = bank.read([record(id="aarav_dare_001", type="dare", prompt="Apni favourite line ek filmy style mein bolo.")])
    assert loaded.prompts[0].type == "dare"


def test_an_unreadable_file_gives_an_empty_bank(tmp_path):
    broken = tmp_path / "prompts.json"
    broken.write_text("{not json", encoding="utf-8")
    assert bank.load_file(broken).prompts == ()
    broken.write_text(json.dumps({"prompts": []}), encoding="utf-8")
    assert bank.load_file(broken).rejected == (("file", "not a list"),)
    assert bank.load_file(tmp_path / "missing.json").prompts == ()
