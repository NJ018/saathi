"""Truth or Dare in the account's content language: the bilingual prompt bank, which wording a match
shows and keeps, matches saved before there was a content language, prompt history across languages,
and what still follows the language the user writes in (the table's talk, the hints)."""
import hashlib
import json
from collections import Counter
from random import Random
from uuid import uuid4

import pytest

from app.games.truth_or_dare import bank, rules, selection
from app.services import games as service
from app.services import truth_or_dare
from tests.test_truth_or_dare_api import ADULT, USER, arrange, create, move, read, saved, turn_for

START = 1_800_000_000_000


@pytest.fixture(autouse=True)
def steady(monkeypatch):
    monkeypatch.setattr(service, "now_ms", lambda: START)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)
    truth_or_dare._writing.clear()


def digest(items):
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:16]


def challenges(match):
    """(text shown, prompt it came from) for each bank challenge in the match."""
    return [(event["text"], bank.load().by_id(event["prompt"])) for event in match["position"]["events"]
            if event["type"] == "challenge"]


def played(preference, kind="truth", answer=None, seen=None, turns=1, seed=5):
    """A table of Aarav and Meera where a companion has asked the user `turns` times. The user answers the
    last one when `answer` is given and skips the rest."""
    rng = Random(seed)

    def context():
        return rules.Context(now=1_000, rng=rng, seen=seen or {})

    state = rules.new_state(["aarav", "meera"], preference, 0)
    for number in range(turns):
        state["cycle"] = [rules.USER]
        state = rules.play(state, rules.Spin(), context())
        state = rules.play(state, rules.Choose(kind), context())
        last = number == turns - 1
        state = rules.play(state, rules.Respond(answer) if last and answer else rules.Skip(), context())
    return state


# --- The bank ------------------------------------------------------------------------------

def test_every_prompt_reads_in_english_and_keeps_its_hinglish():
    loaded = bank.load()
    assert len(loaded.prompts) == 1000 and not loaded.rejected
    english_texts = []
    for prompt in loaded.prompts:
        english, hinglish = prompt.in_language("english"), prompt.in_language("hinglish")
        assert (english.language, hinglish.language, prompt.language) == ("english", "hinglish", "hinglish")
        assert hinglish == prompt and english.text != prompt.text and english.text.strip() == english.text, prompt.id
        assert (english.id, english.persona, english.type, english.category, english.group_safe,
                english.adults_only) == (prompt.id, prompt.persona, prompt.type, prompt.category,
                                         prompt.group_safe, prompt.adults_only)
        assert not any("ऀ" <= char <= "ॿ" for char in english.text), prompt.id
        if prompt.type == "truth":
            assert english.text.endswith("?") and prompt.text.endswith("?"), prompt.id
        english_texts.append(" ".join(english.text.casefold().split()))
    assert len(set(english_texts)) == 1000


def test_translation_changed_no_persona_category_or_flag():
    prompts = bank.load().prompts
    assert digest(f"{prompt.id}|{prompt.persona}|{prompt.type}|{prompt.category}|{prompt.group_safe}|"
                  f"{prompt.adults_only}" for prompt in prompts) == "bde0c9569cd6417d"
    assert Counter(prompt.persona for prompt in prompts) == {
        "aarav": 125, "meera": 125, "aditya": 125, "kiara": 125, "arjun": 113, "ananya": 112, "kabir": 100,
        "papa": 88, "maa": 87}
    assert Counter(prompt.category for prompt in prompts) == {
        "funny_playful": 306, "relationship_bonding": 187, "emotional_self_expression": 180,
        "hypothetical_situations": 132, "creative_challenges": 109, "nostalgia_memories": 86}
    assert Counter((prompt.group_safe, prompt.adults_only) for prompt in prompts) == {
        (True, False): 602, (False, True): 250, (False, False): 148}


# --- Which wording a match shows -----------------------------------------------------------

@pytest.mark.parametrize("preference, language", [("english", "english"), ("hindi", "hinglish"),
                                                  ("hinglish", "hinglish"), (None, "english")])
def test_a_match_shows_prompts_in_the_accounts_content_language(local_client, preference, language):
    profile = {**ADULT, "preferred_language": preference}
    with local_client() as client:
        stored = client.put("/profile", json={key: value for key, value in profile.items() if value is not None})
        assert stored.status_code == 200, stored.text
        match = move(client, turn_for(client, create(client), USER), {"type": "choose", "kind": "truth"})
        state, again = saved(client, match), read(client, match)
    [(text, prompt)] = challenges(match)
    assert text == prompt.in_language(language).text and challenges(again) == [(text, prompt)]
    assert state["content_language"] == language and state["language"] == (preference or "english")
    assert '"en":' not in json.dumps(state) and '"en":' not in json.dumps(again)


@pytest.mark.parametrize("preference", ["french", "", "en", "hi"])
def test_an_unknown_preference_gets_english_prompts(preference):
    state = played(preference)
    [(text, prompt_id)] = [(event["text"], event["prompt"]) for event in state["events"]
                           if event["type"] == "challenge"]
    assert state["content_language"] == "english"
    assert text == bank.load().by_id(prompt_id).in_language("english").text


def test_changing_the_preference_mid_match_keeps_the_matchs_language(local_client):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "english"})
        match = move(client, turn_for(client, create(client), USER), {"type": "choose", "kind": "truth"})
        client.put("/profile", json=ADULT)
        match = move(client, match, {"type": "skip"})
        match = move(client, turn_for(client, match, USER), {"type": "choose", "kind": "dare"})
        state = saved(client, match)
        fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}).json()
        restarted = saved(client, fresh)
    shown = challenges(match)
    assert len(shown) == 2 and all(text == prompt.in_language("english").text for text, prompt in shown)
    assert (state["content_language"], state["language"]) == ("english", "english")
    # A restart begins a new match, which takes the preference saved by then.
    assert (restarted["content_language"], restarted["language"]) == ("hinglish", "hinglish")


@pytest.mark.parametrize("preference", ["english", "hinglish"])
def test_a_match_saved_before_content_languages_shows_prompts_as_written(local_client, preference):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": preference})
        match = arrange(client, create(client), lambda state: state.pop("content_language"))
        match = move(client, turn_for(client, match, USER), {"type": "choose", "kind": "truth"})
        state = saved(client, match)
    [(text, prompt)] = challenges(match)
    assert text == prompt.text and prompt.language == "hinglish"
    # Its conversational `language` is never read as a content language, and none is added later.
    assert "content_language" not in state and state["language"] == preference


@pytest.mark.parametrize("stored", ["french", None, 3])
def test_a_content_language_the_rules_dont_know_shows_prompts_as_written(stored):
    state = rules.new_state(["aarav", "meera"], "english", 0)
    state["content_language"] = stored
    state["cycle"] = [rules.USER]
    context = rules.Context(now=1_000, rng=Random(5))
    state = rules.play(rules.play(state, rules.Spin(), context), rules.Choose("truth"), context)
    event = [event for event in state["events"] if event["type"] == "challenge"][-1]
    assert event["text"] == bank.load().by_id(event["prompt"]).text


# --- Prompt history ------------------------------------------------------------------------

def test_the_language_never_changes_which_prompts_come_up():
    english, hinglish = played("english", turns=6), played("hinglish", turns=6)
    assert english["shown"] == hinglish["shown"] and len(english["shown"]) == 6
    shown = {language: [event["text"] for event in state["events"] if event["type"] == "challenge"]
             for language, state in (("english", english), ("hinglish", hinglish))}
    assert shown["english"] == [bank.load().by_id(prompt_id).in_language("english").text
                                for prompt_id, _ in english["shown"]]
    assert shown["hinglish"] == [bank.load().by_id(prompt_id).text for prompt_id, _ in hinglish["shown"]]


@pytest.mark.parametrize("first, second", [("english", "hinglish"), ("hinglish", "english")])
def test_a_prompt_seen_in_one_language_counts_as_seen_in_the_other(first, second):
    earlier = played(first, turns=6)
    seen = selection.exposure([earlier])
    later = played(second, turns=6, seen=seen)
    assert len(seen) == 6 and not set(seen) & {prompt_id for prompt_id, _ in later["shown"]}


# --- What follows the user's own words -----------------------------------------------------

@pytest.mark.parametrize("preference, answer, language", [
    ("english", "Haan yaar, bachpan mein mujhe cricket khelna bahut pasand tha", "hinglish"),
    ("hinglish", "I used to love playing cricket as a kid, honestly", "english"),
    ("english", "हाँ, मुझे बचपन में क्रिकेट खेलना बहुत पसंद था", "hindi")])
def test_the_table_answers_in_the_language_the_user_writes(preference, answer, language):
    state = played(preference, answer=answer)
    plan = truth_or_dare.plan_for(rules.reserve(state), rules.step(state), None, "turn-0001")
    assert plan.language == language and f"Write in {language}." in plan.context.cue
    [(text, prompt_id)] = [(event["text"], event["prompt"]) for event in state["events"]
                           if event["type"] == "challenge"]
    content = "english" if preference == "english" else "hinglish"
    assert state["content_language"] == content
    assert text == bank.load().by_id(prompt_id).in_language(content).text


def test_a_bank_prompts_hints_come_from_its_original_wording_in_either_language():
    for prompt in bank.load().prompts:
        for language in ("english", "hinglish"):
            shown = {"source": "bank", "prompt": prompt.id, "text": prompt.in_language(language).text}
            assert truth_or_dare.theme_text(shown) == prompt.text, prompt.id


@pytest.mark.parametrize("prompt_id, romantic", [("aarav_dare_001", False), ("aarav_truth_106", True)])
def test_a_translation_neither_adds_nor_drops_a_hint(prompt_id, romantic):
    # aarav_dare_001's English says "like a sports commentator", which the word list would take for
    # romance; aarav_truth_106's Hinglish says "pasand", which its English doesn't. Both keep the hints
    # their original wording gave.
    state = played("english", kind="dare", answer="Done!")
    pending = rules.step(state)
    prompt = bank.load().by_id(prompt_id)
    english = prompt.in_language("english").text
    assert bool(truth_or_dare.ROMANTIC.search(english)) != romantic
    hints = {language: truth_or_dare.scenario(state, pending, {
        "source": "bank", "prompt": prompt_id, "text": prompt.in_language(language).text}, ())
             for language in ("english", "hinglish")}
    assert hints["english"] == hints["hinglish"] and ("romantic_question" in hints["english"]) == romantic


@pytest.mark.parametrize("source", ["user", "companion"])
def test_a_challenge_someone_wrote_is_read_as_written(source):
    state = played("english", kind="dare", answer="Done!")
    hints = truth_or_dare.scenario(state, rules.step(state), {"source": source, "text": "Tell us about your crush"},
                                   ())
    assert "romantic_question" in hints
