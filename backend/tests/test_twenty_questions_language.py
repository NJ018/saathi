"""20 Questions in the account's content language: every mystery's English and Hinglish display names, which
one a match shows and where, guesses judged the same in every language, matches saved before there was a
content language, and the secrets kept apart (no view, list or companion request gets a name early)."""
import hashlib
import json
import re
from random import Random

import pytest

from app.games import GAMES, localized
from app.games.twenty_questions import bank, lines, rules, wording
from app.services import games as service
from app.services import truth_or_dare, twenty_questions
from tests.test_bank_languages import ADDED_ALIASES
from tests.test_truth_or_dare_api import arrange
from tests.test_twenty_questions_api import (ADULT, SECRET_WORDS, events, lines_through, move, owed, saved, setup,
                                             spoken, store, table)  # noqa: F401 (table is a fixture)
from tests.test_would_you_rather_api import read

START = 1_800_000_000_000
TQ = GAMES["20-questions"]
USER, COMPANION = rules.USER, rules.COMPANION
LION = {"secret": "Lion", "aliases": [], "category": "animals", "seed": 7}
FRIDGE = {"secret": "Refrigerator", "aliases": ["Fridge", "Frij"], "category": "everyday_objects", "seed": 7}


@pytest.fixture(autouse=True)
def steady(monkeypatch):
    monkeypatch.setattr(service, "now_ms", lambda: START)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)
    truth_or_dare._writing.clear()
    twenty_questions._running.clear()


def digest(items):
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:16]


def context(language="hinglish", seed=1):
    return rules.Context(now=START, rng=Random(seed), language=language)


def start(preference="hinglish", theirs="Umbrella", options=FRIDGE):
    """A match whose account prefers `preference`, with the user's own secret locked and the companion's fixed."""
    state = TQ.begin(["arjun"], preference, START, dict(options))
    state["mysteries"][COMPANION] = rules.bank_record(bank.load().named(theirs))
    return state


def every_name(mystery):
    """Every name a mystery goes by, its display names included, as words to look for."""
    return {*mystery.names, *(wording.name(name) for _, name in mystery.display)}


def mentions(text, names):
    text = wording.plain(text)
    return [name for name in names if re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text)]


def win(state, guess="Umbrella", language="hinglish"):
    """The user's first move: a right guess."""
    return TQ.act(state, rules.Guess(guess), context(language)).state


def user_asks(state, number, answer="no", language="hinglish"):
    """The user asks a question no fact settles; the companion answers it through its own request."""
    state = TQ.act(state, rules.Question(f"Is it used by people in situation number {number}?"), context(language)).state
    return TQ.host_said(TQ.reserve_request(state, "answer"), answer, "Hmm.", crisis=False,
                        context=context(language)).state


def companion_asks(state, text, answer="yes", language="hinglish"):
    state = TQ.acted(state, {"action_type": "question", "question": text, "guess": None}, text, crisis=False,
                     context=context(language)).state
    return TQ.act(state, rules.HostAnswer(answer), context(language)).state


def companion_wins(state, language="hinglish"):
    """One round each, then the companion, its guessing open after one clue, guesses the user's fridge."""
    state["threshold"] = 1
    state = companion_asks(user_asks(state, 1, language=language), "Is it used in the kitchen?", language=language)
    state = user_asks(state, 2, "yes", language=language)
    return TQ.acted(state, {"action_type": "guess", "question": None, "guess": "Fridge"}, "Fridge!", crisis=False,
                    context=context(language)).state


# --- The bank ------------------------------------------------------------------------------------

def test_every_mystery_has_an_english_and_a_hinglish_name_it_already_had():
    loaded = bank.load()
    assert (len(loaded.mysteries), loaded.rejected) == (180, ())
    for mystery in loaded.mysteries:
        english, hinglish = mystery.display_name("english"), mystery.display_name("hinglish")
        assert [language for language, _ in mystery.display] == list(localized.LANGUAGES), mystery.id
        assert english == mystery.answer, "English names stay the canonical answer"
        assert wording.name(hinglish) in mystery.names, mystery.id
        assert hinglish == " ".join(hinglish.split()) and not any("ऀ" <= char <= "ॿ" for char in hinglish), mystery.id
        assert loaded.named(english).id == loaded.named(hinglish).id == mystery.id
    # 50 mysteries have a Hinglish name of their own; the rest are called the same in both.
    assert sum(mystery.display_name("hinglish") != mystery.answer for mystery in loaded.mysteries) == 50
    assert digest(f"{mystery.id}={mystery.display_name('hinglish')}" for mystery in loaded.mysteries) == "6da00a2feaf23af5"


def test_every_original_field_is_unchanged():
    records = json.loads(bank.PATH.read_text(encoding="utf-8"))
    assert all(list(record)[-1] == "display_answer" for record in records)
    original = [{key: value for key, value in record.items() if key != "display_answer"} for record in records]
    for record in original:
        # An alias approved since is the last one; without it the record is the one pinned below.
        kept = len(record["aliases"]) - len(ADDED_ALIASES.get(record["id"], ()))
        assert tuple(record["aliases"][kept:]) == ADDED_ALIASES.get(record["id"], ()), record["id"]
        record["aliases"] = record["aliases"][:kept]
    # The whole record before Phase 5C: ID, answer, aliases, category, every fact and both flags, in order.
    assert digest(json.dumps(record, ensure_ascii=False, sort_keys=True) for record in original) == "5b50f6f1f0b726cd"
    assert all(record["display_answer"]["en"] == record["answer"] for record in records)


@pytest.mark.parametrize("mystery_id, english, hinglish", [
    ("tq_animals_001", "Elephant", "Haathi"), ("tq_fruits_vegetables_001", "Mango", "Aam"),
    ("tq_everyday_objects_001", "Refrigerator", "Fridge"), ("tq_everyday_objects_002", "Umbrella", "Chhata"),
    ("tq_vehicles_007", "Aeroplane", "Hawai jahaz"), ("tq_technology_002", "Laptop", "Laptop"),
    ("tq_famous_personalities_002", "Sachin Tendulkar", "Sachin Tendulkar"), ("tq_movies_001", "Sholay", "Sholay"),
])
def test_examples_of_display_names(mystery_id, english, hinglish):
    found = bank.load().by_id(mystery_id)
    assert (found.display_name("english"), found.display_name("hinglish")) == (english, hinglish)


def test_display_names_add_no_name_so_no_two_mysteries_share_one():
    loaded = bank.load()
    names = [name for mystery in loaded.mysteries for name in every_name(mystery)]
    assert len(names) == len(set(names)) and set(names) == loaded.all_names


# --- Guesses ---------------------------------------------------------------------------------------

GUESSES = {"Elephant": "correct", "elephants": "correct", "Is it an elephant?": "correct", "Haathi": "correct",
           "hathi": "correct", "हाथी": "correct", "gaj": "correct", "Elefant": "wrong", "Tiger": "wrong",
           "Sher": "wrong", "Gajraj": "wrong", "animal": "wrong", "elephant seal": "wrong"}


def test_a_guess_is_judged_the_same_in_every_content_language():
    for preference in ("english", "hindi", "hinglish", "saved before 5C"):
        state = start(preference, "Elephant", LION)
        if preference == "saved before 5C":
            del state["content_language"]
        assert {guess: rules.verdict(state, guess, COMPANION) for guess in GUESSES} == GUESSES, preference
        # The user's own secret, Lion, takes the bank's names for it too.
        assert [rules.verdict(state, guess, USER) for guess in ("Sher", "शेर", "Babbar sher", "lions", "Tiger")] == [
            "correct", "correct", "correct", "correct", "wrong"]


@pytest.mark.parametrize("preference, guess, shown", [
    ("english", "छाता", "Umbrella"), ("english", "Chhata", "Umbrella"), ("hinglish", "Umbrella", "Chhata"),
    ("hindi", "umbrella", "Chhata"), ("hinglish", "छाता", "Chhata"),
])
def test_a_right_guess_in_another_language_wins(local_client, table, preference, guess, shown):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": preference})
        match = move(client, setup(client), {"type": "guess", "text": guess})
    result = match["position"]["result"]
    assert result["outcome"] == "win" and result["attempts"] == [1, 0] and result["answers"] == ["Refrigerator", shown]
    assert result["winning_guess"] == guess, "the user's words are kept as written"


def test_the_users_own_secret_in_hinglish_is_guessed_in_english():
    state = start("english", "Umbrella", {**LION, "secret": "Haathi"})
    assert state["mysteries"][USER]["answer"] == "Haathi" and rules.verdict(state, "Elephant", USER) == "correct"
    assert rules.view(state)["secret"]["answer"] == "Haathi", "a secret the user wrote is never renamed"


def test_a_partial_name_is_still_wrong_for_a_bank_secret():
    for preference in ("english", "hinglish"):
        state = start(preference, "Eiffel Tower", {**FRIDGE, "category": "places"})
        assert [rules.verdict(state, guess, COMPANION) for guess in ("tower", "Eiffel", "एफिल टावर")] == [
            "wrong", "correct", "correct"]


# --- "Cheen ki deewar", an alias approved after Phase 5C -------------------------------------------

WALL = "tq_places_008"


def test_cheen_ki_deewar_names_the_great_wall_and_changes_nothing_else_about_it():
    loaded = bank.load()
    wall = loaded.by_id(WALL)
    assert (wall.answer, wall.category, wall.display_name("english"), wall.display_name("hinglish")) == (
        "Great Wall of China", "places", "Great Wall of China", "Great Wall of China")
    assert wall.names == ("great wall of china", "great wall", "चीन की दीवार", "cheen ki deewar")
    for said in ("cheen ki deewar", "Cheen Ki Deewar", "Is it cheen ki deewar?", "Kya ye cheen ki deewar hai?",
                 "चीन की दीवार", "Great Wall"):
        assert loaded.named(said).id == WALL, said
        assert wording.judge(said, wall.names) == "correct", said


def test_cheen_ki_deewar_is_wrong_for_every_other_mystery_and_no_other_name_is_right_for_the_wall():
    loaded = bank.load()
    wall = loaded.by_id(WALL)
    others = [mystery for mystery in loaded.mysteries if mystery.id != WALL]
    assert len(others) == 179 and loaded.rejected == ()
    assert [mystery.id for mystery in others if wording.judge("cheen ki deewar", mystery.names) != "wrong"] == []
    assert [(mystery.id, name) for mystery in others for name in mystery.names
            if wording.judge(name, wall.names) != "wrong"] == []
    assert "cheen ki deewar" in loaded.all_names and len(loaded.all_names) == sum(len(m.names) for m in loaded.mysteries)


@pytest.mark.parametrize("preference", ["english", "hindi", "hinglish"])
def test_cheen_ki_deewar_wins_against_the_companions_great_wall(local_client, table, preference):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": preference})
        match = move(client, setup(client, theirs="Great Wall of China"), {"type": "guess", "text": "Cheen ki deewar"})
    result = match["position"]["result"]
    assert result["outcome"] == "win" and result["answers"] == ["Refrigerator", "Great Wall of China"]
    assert result["winning_guess"] == "Cheen ki deewar"


def test_the_new_alias_counts_as_naming_the_wall_in_questions_and_lines():
    names = bank.load().all_names
    # Each check below turns on the new alias: without it, none of them would see a name.
    for check, text, known in ((wording.names_a_thing, "Kya ye cheen ki deewar hai?", names),
                               (wording.reveals_guess, "Mujhe lagta hai answer cheen ki deewar hai", names),
                               (wording.mentions, "Socho, cheen ki deewar jitna lamba?", bank.load().by_id(WALL).names)):
        assert check(text, known) and not check(text, tuple(n for n in known if n != "cheen ki deewar")), text
    # One of its words alone names nothing.
    assert not wording.names_a_thing("Kya ye deewar ke paas hai?", names)


# --- Which name a match shows ----------------------------------------------------------------------

@pytest.mark.parametrize("preference, language, shown", [
    ("english", "english", "Umbrella"), ("hindi", "hinglish", "Chhata"), ("hinglish", "hinglish", "Chhata"),
    (None, "english", "Umbrella"),
])
def test_the_reveal_names_the_companions_secret_in_the_accounts_content_language(local_client, table, preference,
                                                                                 language, shown):
    profile = {**ADULT, "preferred_language": preference}
    with local_client() as client:
        client.put("/profile", json={key: value for key, value in profile.items() if value is not None})
        match = move(client, setup(client), {"type": "guess", "text": "Umbrella"})
        state = saved(client, match)
        match = lines_through(client, match)
        ended = move(client, match, {"type": "end"})
        recent = client.get("/games/matches?view=recent&game=20-questions").json()["items"]
    assert state["content_language"] == language and state["language"] == (preference or "english")
    assert match["position"]["result"]["answers"] == ["Refrigerator", shown]
    assert events(match, "reveal")[0]["answers"] == ["Refrigerator", shown]
    assert ended["position"]["result"]["answers"] == [None, shown] and recent[0]["position"]["answer"] == shown
    # The saved secret keeps its canonical name and nothing else: no display names in the state.
    assert state["mysteries"][COMPANION] == rules.bank_record(bank.load().named("Umbrella"))
    assert '"en":' not in json.dumps(state) and "display" not in json.dumps(state)


@pytest.mark.parametrize("preference", ["french", "", "en", "hi", None])
def test_an_unknown_preference_shows_english_names(preference):
    state = win(start(preference))
    assert state["content_language"] == "english" and rules.result_view(state)["answers"] == ["Refrigerator", "Umbrella"]


def test_a_secret_the_game_picked_for_the_user_shows_on_their_card_in_the_content_language():
    for preference, shown in (("english", "Chair"), ("hinglish", "Kursi")):
        state = start(preference)
        state["mysteries"][USER] = rules.bank_record(bank.load().named("Chair"))
        assert rules.view(state)["secret"]["answer"] == shown and state["mysteries"][USER]["answer"] == "Chair"
        assert rules.verdict(state, "Chair", USER) == rules.verdict(state, "Kursi", USER) == "correct"
        assert rules.result_view(win(state))["answers"] == [shown, "Umbrella" if preference == "english" else "Chhata"]


def test_the_reveal_line_follows_the_tables_language_and_the_name_the_match_shows():
    # A Hinglish match at a table talking English: an English line with the Hinglish name.
    english_table = companion_wins(start("hinglish"), language="english")
    reveal = english_table["events"][-1]
    assert reveal["type"] == "reveal" and reveal["answers"] == ["Refrigerator", "Chhata"]
    assert reveal["text"] in {template.format(answer="Chhata") for template in lines.LINES["english"]["reveal"]}
    # And the other way round.
    hinglish_table = companion_wins(start("english"), language="hinglish")
    assert hinglish_table["events"][-1]["text"] in {template.format(answer="Umbrella")
                                                    for template in lines.LINES["hinglish"]["reveal"]}
    assert english_table["result"] == hinglish_table["result"] == rules.LOSS


def test_the_closing_line_is_told_the_names_the_user_saw():
    for preference, shown in (("english", "Umbrella"), ("hinglish", "Chhata")):
        state = win(start(preference))
        task = twenty_questions.line_task(state, state["turn"]["steps"][0])
        assert f'"{shown}"' in task and '"Refrigerator"' in task


def test_the_companion_still_talks_in_the_language_the_user_writes():
    state = start("english")
    state["events"].append({"seq": 99, "speaker": USER, "type": "message", "text": "Yaar ye kitna mushkil hai, kya karun?",
                            "to": ["arjun"]})
    assert twenty_questions.turn_language(state, None) == "hinglish" and state["content_language"] == "english"


def test_the_same_seed_draws_the_same_secret_in_every_language():
    for seed in range(5):
        drawn = {preference: TQ.begin(["arjun"], preference, START, {**FRIDGE, "seed": seed})["mysteries"][COMPANION]
                 for preference in ("english", "hindi", "hinglish")}
        assert len({json.dumps(found, sort_keys=True) for found in drawn.values()}) == 1


def test_counters_turns_and_results_are_the_same_in_every_language():
    def projection(state):
        return (state["attempts"], state["clues"], state["result"], state["winner"], state["counts"],
                [(entry["seat"], entry["kind"], entry.get("answer"), entry.get("correct")) for entry in state["log"]],
                [(event["speaker"], event["type"]) for event in state["events"]])

    games = {preference: companion_wins(start(preference)) for preference in ("english", "hinglish", "hindi")}
    legacy = start("hinglish")
    del legacy["content_language"]
    games["saved before 5C"] = companion_wins(legacy)
    assert len({json.dumps(projection(state)) for state in games.values()}) == 1
    assert games["english"]["attempts"] == [2, 2] and games["english"]["result"] == rules.LOSS


# --- Saved matches ---------------------------------------------------------------------------------

@pytest.mark.parametrize("preference", ["english", "hinglish"])
def test_a_match_saved_before_content_languages_shows_the_stored_name(local_client, table, preference):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": preference})
        match = arrange(client, setup(client), lambda state: state.pop("content_language"))
        match = move(client, match, {"type": "guess", "text": "Chhata"})
        state = saved(client, match)
        move(client, lines_through(client, match), {"type": "end"})
        recent = client.get("/games/matches?view=recent&game=20-questions").json()["items"]
    assert match["position"]["result"]["answers"] == ["Refrigerator", "Umbrella"]
    assert recent[0]["position"]["answer"] == "Umbrella" and recent[0]["position"]["result"] == "win"
    # Its conversational `language` is never read as a content language, and none is added later.
    assert "content_language" not in state and state["language"] == preference


def test_a_reveal_saved_before_content_languages_is_never_rewritten():
    finished = win(start("hinglish"))
    finished["events"][-1]["answers"] = ["Refrigerator", "Umbrella"]     # as a match revealed before Phase 5C saved it
    assert rules.view(finished)["events"][-1]["answers"] == ["Refrigerator", "Umbrella"]


@pytest.mark.parametrize("stored", ["french", None, 3, "hindi"])
def test_a_content_language_the_rules_dont_know_shows_the_stored_name(stored):
    state = start("hinglish")
    state["content_language"] = stored
    assert rules.result_view(win(state))["answers"] == ["Refrigerator", "Umbrella"]


def test_changing_the_preference_mid_match_keeps_the_matchs_names(local_client, table):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "english"})
        match = setup(client)
        client.put("/profile", json=ADULT)
        match = move(client, match, {"type": "guess", "text": "Umbrella"})
        state = saved(client, match)
        fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": "restart-1"}).json()
        restarted = saved(client, fresh)
    assert state["content_language"] == "english" and match["position"]["result"]["answers"][1] == "Umbrella"
    # A restart begins a new match, which takes the preference saved by then.
    assert (restarted["content_language"], restarted["language"]) == ("hinglish", "hinglish")


def test_ending_keeps_the_companions_name_and_erases_the_users():
    ended = rules.end(win(start("hinglish")), context())
    assert ended["erased"] and rules.result_view(ended)["answers"] == [None, "Chhata"]
    assert ended["mysteries"][COMPANION]["answer"] == "Umbrella" and ended["mysteries"][USER]["answer"] == ""


# --- Secrets kept apart ----------------------------------------------------------------------------

def test_no_view_or_list_names_the_companions_secret_before_the_result():
    umbrella = every_name(bank.load().named("Umbrella"))
    for preference in ("english", "hinglish"):
        state = start(preference)
        state["mysteries"][USER] = rules.bank_record(bank.load().named("Chair"))
        steps = [lambda state: user_asks(state, 1), lambda state: companion_asks(state, "Is it soft?", "no"),
                 lambda state: TQ.act(state, rules.Guess("Mirror"), context()).state,
                 lambda state: companion_asks(state, "Is it made of wood?")]
        for step in steps:
            assert not mentions(json.dumps(rules.view(state, START), ensure_ascii=False), umbrella), preference
            assert not mentions(json.dumps(rules.preview(state), ensure_ascii=False), umbrella), preference
            state = step(state)
        assert state["result"] is None and state["attempts"] == [2, 2] and state["turn"]["seat"] == USER
        assert not mentions(json.dumps(rules.view(state, START), ensure_ascii=False), umbrella)
        shown = "Umbrella" if preference == "english" else "Chhata"
        assert rules.view(win(state), START)["result"]["answers"][COMPANION] == shown


def test_each_companion_request_carries_only_what_it_may_know(local_client, table):
    chair, umbrella = bank.load().named("Chair"), bank.load().named("Umbrella")
    with local_client() as client:
        client.put("/profile", json=ADULT)
        match = setup(client)
        state = saved(client, match)
        state["mysteries"][USER] = rules.bank_record(chair)     # the user let the game pick theirs
        store(client, match, state)
        match = read(client, match)
        assert match["position"]["secret"]["answer"] == "Kursi"
        match = move(client, match, {"type": "question", "text": "Would my grandmother enjoy it?"})
        table.answers.append({"answer": "sometimes", "reply": "Kabhi-kabhi."})
        match = spoken(client, match)
        table.moves.append({"action_type": "question", "question": "Is it made of wood?", "guess": None})
        match = spoken(client, match)
        assert owed(match) is None and match["position"]["turn"]["seat"] == COMPANION
        match = move(client, match, {"type": "host_answer", "answer": "yes"})
        view = json.dumps(match, ensure_ascii=False)
    answering, guessing = table.prompts("answer"), table.prompts("action")
    assert len(answering) == 1 and len(guessing) == 1
    # Its own answer request has its own secret by its canonical name, and nothing of the user's.
    assert "Umbrella" in answering[0] and not mentions(answering[0], every_name(chair))
    assert not mentions(answering[0], set(SECRET_WORDS))
    # Its turn has neither secret, in any language.
    assert not mentions(guessing[0], every_name(chair) | every_name(umbrella))
    assert not mentions(view, every_name(umbrella)), "nor the browser"
