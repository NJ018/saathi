"""20 Questions without a server: the mystery bank, how words are read, and the two-player rules: both secrets,
alternating turns, a counter each, the companion's guessing threshold, judging, winning, drawing, erasing,
what the browser may see, and matches saved under the old one-host rules."""
import json
from random import Random

import pytest

from app.games import GAMES
from app.games.base import IllegalMove
from app.games.twenty_questions import bank, legacy, lines, rules, wording

NOW = 1_800_000_000_000
TQ = GAMES["20-questions"]
USER, COMPANION = rules.USER, rules.COMPANION
FRIDGE = {"secret": "Refrigerator", "aliases": ["Fridge", "Frij"], "category": "everyday_objects", "seed": 7}
# How these Hinglish matches name the companion's bank secret, Umbrella, once it is shown (since Phase 5C).
# The user's own secret is shown as they wrote it.
SHOWN = "Chhata"


def context(seed=1, **extra):
    return rules.Context(now=NOW, rng=Random(seed), language="hinglish", **extra)


def begin(companion="arjun", threshold=None, theirs="Umbrella", **options):
    """A match with the user's fridge locked. The companion's secret is drawn in a game; here it's fixed."""
    state = TQ.begin([companion], "hinglish", NOW, {**FRIDGE, **options})
    if threshold is not None:
        state["threshold"] = threshold
    if theirs and state["mysteries"][COMPANION]:
        state["mysteries"][COMPANION] = rules.bank_record(bank.load().named(theirs))
    return state


def question(number):
    """A question no fact settles and no name is in."""
    return f"Is it used by people in situation number {number}?"


def user_turn(state, number=1, answer="no"):
    """The user asks; the companion, whose facts don't settle it, answers `answer` through its request."""
    state = TQ.act(state, rules.Question(question(number)), context()).state
    assert rules.owed(state) == {"kind": "answer", "seat": COMPANION}
    return TQ.host_said(TQ.reserve_request(state, "answer"), answer, "Hmm, nahi.", crisis=False, context=context()).state


def companion_asks(state, text, answer=None):
    """The companion's turn: it asks `text`, and the user answers if `answer` is given."""
    state = TQ.acted(state, {"action_type": "question", "question": text, "guess": None}, f"Achha. {text}",
                     crisis=False, context=context()).state
    return TQ.act(state, rules.HostAnswer(answer), context()).state if answer else state


def companion_guesses(state, text):
    return TQ.acted(state, {"action_type": "guess", "question": None, "guess": text}, f"Mera guess: {text}!",
                    crisis=False, context=context()).state


def rounds(state, count, start=1):
    """`count` full rounds: the user asks, then the companion asks and the user answers yes."""
    for number in range(start, start + count):
        state = companion_asks(user_turn(state, number), question(number), "yes")
    return state


# --- The bank --------------------------------------------------------------------------------

def test_the_bank_loads_every_record_in_fifteen_categories():
    found = bank.load_file(bank.PATH)
    assert found.rejected == ()
    assert len(found.mysteries) == 180
    assert {mystery.category for mystery in found.mysteries} == set(bank.CATEGORIES)
    assert all(mystery.group_safe and not mystery.adults_only for mystery in found.mysteries)


def test_ids_names_and_aliases_are_unique_across_the_bank():
    mysteries = bank.load().mysteries
    assert len({mystery.id for mystery in mysteries}) == len(mysteries)
    names = [found for mystery in mysteries for found in mystery.names]
    assert len(names) == len(set(names))


def test_every_attribute_is_a_checked_value():
    for mystery in bank.load().mysteries:
        assert mystery.facts and all(value in (True, False, "sometimes") for value in mystery.facts.values())


@pytest.mark.parametrize("record, reason", [
    ({"id": "tq_animals_001"}, "missing"),
    ({**json.loads('{"id": "tq_animals_900", "answer": "Lion", "aliases": [], "category": "animals", '
                   '"attributes": {"animal": true}, "group_safe": true, "adults_only": false}'), "extra": 1},
     "unknown field"),
    ({"id": "tq_places_900", "answer": "Lion", "aliases": [], "category": "animals", "attributes": {"animal": True},
      "group_safe": True, "adults_only": False}, "id doesn't match"),
    ({"id": "tq_animals_900", "answer": "Lion", "aliases": [], "category": "animals", "attributes": {"animal": "maybe"},
      "group_safe": True, "adults_only": False}, "attribute must be"),
    ({"id": "tq_animals_900", "answer": "Lion", "aliases": [""], "category": "animals", "attributes": {"animal": True},
      "group_safe": True, "adults_only": False}, "alias"),
    ({"id": "tq_animals_900", "answer": "Lion", "aliases": [], "category": "animals", "attributes": {},
      "group_safe": True, "adults_only": False}, "attributes"),
])
def test_a_bad_record_is_left_out_never_repaired(record, reason):
    found = bank.read([record])
    assert found.mysteries == () and reason in found.rejected[0][1]


def test_a_record_sharing_a_name_with_an_earlier_one_is_a_duplicate():
    first = {"id": "tq_animals_900", "answer": "Lion", "aliases": ["sher"], "category": "animals",
             "attributes": {"animal": True}, "group_safe": True, "adults_only": False}
    second = {**first, "id": "tq_animals_901", "answer": "Big cat", "aliases": ["Sher"]}
    found = bank.read([first, second])
    assert [mystery.id for mystery in found.mysteries] == ["tq_animals_900"]
    assert found.rejected == (("tq_animals_901", "duplicate"),)


def test_an_unreadable_file_gives_an_empty_bank(tmp_path):
    broken = tmp_path / "mysteries.json"
    broken.write_text("{not json")
    assert bank.load_file(broken).mysteries == ()


def test_eligibility_follows_category_table_and_age():
    found = bank.read([
        {"id": "tq_animals_900", "answer": "Lion", "aliases": [], "category": "animals", "attributes": {"animal": True},
         "group_safe": True, "adults_only": False},
        {"id": "tq_animals_901", "answer": "Tiger", "aliases": [], "category": "animals", "attributes": {"animal": True},
         "group_safe": False, "adults_only": True},
    ])
    assert [mystery.answer for mystery in found.eligible("animals", group=False, adult=True)] == ["Lion", "Tiger"]
    assert [mystery.answer for mystery in found.eligible("animals", group=True, adult=True)] == ["Lion"]
    assert [mystery.answer for mystery in found.eligible("any", group=False, adult=False)] == ["Lion"]
    assert found.eligible("places", group=False, adult=True) == []


# --- Reading words -------------------------------------------------------------------------------

FRIDGE_NAMES = bank.load().named("refrigerator").names


@pytest.mark.parametrize("guess", ["Refrigerator", "refrigerator", "  REFRIGERATOR!! ", "Fridge", "frij", "फ्रिज",
                                   "a fridge", "Is it a refrigerator?", "Mera final guess refrigerator hai",
                                   "My guess is the fridge", "Ｒｅｆｒｉｇｅｒａｔｏｒ", "fridges"])
def test_the_name_or_any_verified_alias_is_correct(guess):
    assert wording.judge(guess, FRIDGE_NAMES) == "correct"


@pytest.mark.parametrize("guess", ["Freezer", "Microwave", "Air conditioner", "Cooler", "kitchen"])
def test_related_things_are_not_the_same_thing(guess):
    assert wording.judge(guess, FRIDGE_NAMES) == "wrong"


def test_more_aliases_in_hindi_and_hinglish():
    for answer, alias in (("Elephant", "Haathi"), ("Umbrella", "Chhata"), ("Car", "Automobile"), ("Laptop", "लैपटॉप")):
        mystery = bank.load().named(answer)
        assert mystery is not None and wording.judge(alias, mystery.names) == "correct", (answer, alias)
    assert wording.judge("Desktop computer", bank.load().named("laptop").names) == "wrong"


def test_a_near_miss_is_a_typo_and_a_shared_word_is_partial():
    assert wording.judge("Refrigerater", FRIDGE_NAMES) == "typo"
    assert wording.judge("tower", ("eiffel tower",)) == "partial"
    assert wording.judge("laptop computer", ("laptop",)) == "correct"


@pytest.mark.parametrize("a, b", [
    ("Kya ise electricity chahiye?", "Kya ye bijli se chalti hai?"),
    ("Kya ise electricity chahiye?", "Does it need electrical power?"),
    ("Is it a living thing?", "Kya ye living thing hai?"),
    ("Is it alive?", "Is it alive??"),
])
def test_the_same_question_in_other_words_is_recognised(a, b):
    assert wording.same_question(a, b)


def test_different_questions_are_not_duplicates():
    assert not wording.same_question("Is it red?", "Is it yellow?")
    assert not wording.same_question("Is it found in a kitchen?", "Does it need electricity?")


@pytest.mark.parametrize("question, fact", [
    ("Does it need electricity?", ("electric", True)), ("Kya ye bijli se chalti hai?", ("electric", True)),
    ("Is it a living thing?", ("living", True)), ("Is it fictional?", ("real", False)),
    ("Kya ye usually kitchen mein hoti hai?", ("kitchen", True)), ("Is it made by humans?", ("human_made", True)),
    ("Is it larger than a human?", ("large", True)), ("Is it from a movie?", ("from_movie", True)),
    ("Kya ise aasani se carry kar sakte hain?", ("portable", True)),
    ("Kya isme khana store karte hain?", ("stores_food", True)), ("Does it keep food fresh?", ("stores_food", True)),
    ("Kya ismein doodh rakhte hain?", ("stores_food", True)), ("Kya ye garam hota hai?", ("served_hot", True)),
    ("Kya main ise kha sakta hoon?", ("edible", True)),     # "main" is "I" here, not "mainly"
])
def test_a_plain_question_reads_as_one_fact(question, fact):
    assert wording.read(question) == fact


@pytest.mark.parametrize("question", ["Is it not alive?", "Is it red or green?", "Does it have shelves inside?",
                                      "Kya ye bada hai aur kitchen mein hai?", "Can you tell me the answer?",
                                      # "Mainly" claims more than a fact records.
                                      "Kya is object ka primary use dry food store karna hai?",
                                      "Kya is object ka main use liquids store karna hai?", "Is it only found in India?",
                                      # Heating water isn't being served hot.
                                      "Kya is object ka use paani garam karne ke liye hota hai?"])
def test_a_negated_compound_or_unknown_question_is_left_to_the_host(question):
    assert wording.read(question) is None


def test_two_options_in_one_question_are_refused_with_a_plain_way_out():
    problem = wording.question_problem("Kya is object ka cord ya power cable hota hai?", [], frozenset(), False)
    assert problem.startswith("Ask about one thing only") and '"ya"' in problem


def test_answers_come_from_recorded_facts_only():
    facts = bank.load().named("refrigerator").facts
    assert wording.answer_from(facts, ("electric", True)) == "yes"
    assert wording.answer_from(facts, ("living", True)) == "no"
    assert wording.answer_from(facts, ("real", False)) == "no"
    assert wording.answer_from(facts, ("dice", True)) is None


def test_a_question_that_names_a_thing_is_a_guess():
    names = bank.load().all_names
    for question in ("Is it a refrigerator?", "Kya ye fridge hai?", "Is the answer Mumbai?", "Is it Elephant?"):
        assert wording.names_a_thing(question, names), question
    assert wording.names_a_thing("Is it a pressure cooker?", names, strict=True)
    for question in ("Is it an animal?", "Is it a kitchen appliance?", "Kya ye bada hai?", "Is it a toy?"):
        assert not wording.names_a_thing(question, names, strict=True), question


# --- Setting up ------------------------------------------------------------------------------

def test_the_threshold_is_drawn_once_between_ten_and_fifteen():
    drawn = {begin(seed=seed)["threshold"] for seed in range(300)}
    assert drawn == set(range(10, 16))
    state = begin(seed=42)
    again = json.loads(json.dumps(state))
    assert again["threshold"] == state["threshold"] and TQ.validate_state(again) == again


def test_only_the_user_and_one_companion_play():
    assert TQ.player_counts == (2,)
    with pytest.raises(IllegalMove) as refused:
        TQ.begin(["aarav", "meera"], "english", NOW, FRIDGE)
    assert refused.value.code == "invalid_players"


def test_the_user_locks_their_secret_and_the_companion_gets_its_own_from_the_same_category():
    state = TQ.begin(["arjun"], "hinglish", NOW, FRIDGE)
    mine, theirs = state["mysteries"]
    assert mine["source"] == "custom" and mine["answer"] == "Refrigerator" and mine["aliases"] == ["Fridge", "Frij"]
    assert set(mine["also"]) == {"फ्रिज", "रेफ्रिजरेटर"}
    assert theirs["source"] == "bank" and theirs["category"] == "everyday_objects" and theirs["answer"] != "Refrigerator"
    assert state["shown"] == [[theirs["id"], NOW]] and state["category"] == "everyday_objects"
    assert (state["turn"]["seat"], state["turn"]["phase"]) == (USER, rules.ACTING), "the user always goes first"
    assert rules.owed(state) is None and rules.moves_open(state) == ["question", "guess", "say"]
    assert [event["type"] for event in state["events"]] == ["locked", "opening"]
    assert state["events"][0]["category"] == "everyday_objects" and state["events"][1]["speaker"] == COMPANION


def test_the_companions_secret_is_never_the_users_by_any_name():
    for seed in range(40):
        for secret in ("Fridge", "Umbrella", "Chhatri"):
            state = TQ.begin(["arjun"], "english", NOW, {"secret": secret, "category": "everyday_objects", "seed": seed})
            mine = set(rules.names(state, USER))
            assert not mine & set(rules.names(state, COMPANION)), (seed, secret)
        picked = TQ.begin(["arjun"], "english", NOW, {"from_bank": True, "category": "animals", "seed": seed})
        assert picked["mysteries"][USER]["id"] != picked["mysteries"][COMPANION]["id"]


def test_a_user_without_a_secret_writes_it_in_the_match_and_both_lock_together():
    state = begin(secret=None, aliases=[])
    assert state["mysteries"] == [None, None] and rules.phase(state) == rules.SECRET
    assert rules.moves_open(state) == ["secret"] and rules.owed(state) is None
    with pytest.raises(IllegalMove):
        TQ.act(state, rules.Question("Is it alive?"), context())
    locked = TQ.act(state, rules.Secret("Steel almirah", ("Almari",)), context()).state
    assert locked["mysteries"][USER]["answer"] == "Steel almirah" and locked["mysteries"][USER]["category"] == "everyday_objects"
    assert locked["mysteries"][COMPANION]["category"] == "everyday_objects"
    assert (locked["turn"]["seat"], rules.phase(locked)) == (USER, rules.ACTING)
    with pytest.raises(IllegalMove) as refused:
        TQ.act(locked, rules.Secret("Delhi", ()), context())
    assert refused.value.code == "not_now"


def test_pick_one_for_me_draws_both_secrets_from_the_category():
    state = TQ.act(begin(secret=None, aliases=[], category="animals"), rules.Secret(None, (), True), context()).state
    mine, theirs = state["mysteries"]
    assert mine["source"] == theirs["source"] == "bank" and mine["category"] == theirs["category"] == "animals"
    assert mine["id"] != theirs["id"] and [found for found, _ in state["shown"]] == [mine["id"], theirs["id"]]


def test_surprise_me_draws_a_category_and_tells_both_players():
    drawn = set()
    for seed in range(30):
        state = TQ.begin(["arjun"], "english", NOW, {"category": "surprise", "secret": "Kite", "seed": seed})
        assert state["setup"]["category"] == "surprise" and state["category"] in rules.CATEGORIES
        assert state["mysteries"][COMPANION]["category"] == state["category"]
        assert state["events"][0]["category"] == state["category"]
        drawn.add(state["category"])
    assert len(drawn) > 3
    assert TQ.options_of(state) == {"category": "surprise"}, "a rematch draws again"


def test_a_category_without_enough_mysteries_is_refused(monkeypatch):
    one = next(mystery for mystery in bank.load().mysteries if mystery.category == "animals")
    monkeypatch.setattr(bank, "load", lambda: bank.Bank((one,)))
    with pytest.raises(IllegalMove) as refused:
        TQ.begin(["arjun"], "english", NOW, {"category": "animals", "secret": "Tiger"})
    assert refused.value.code == "no_mysteries"


@pytest.mark.parametrize("secret, aliases", [("", ()), ("x" * 70, ()), ("one two three four five six seven", ()),
                                             ("!!!", ()), ("Fridge", tuple(f"alias {n}" for n in range(9)))])
def test_a_secret_that_isnt_a_short_name_is_refused(secret, aliases):
    assert rules.secret_problem(secret, aliases)


# --- Playing ---------------------------------------------------------------------------------

def test_turns_alternate_and_each_player_has_their_own_counter():
    state = begin(threshold=12)
    state = TQ.act(state, rules.Question("Does it need electricity?"), context()).state
    # Umbrella's facts answer it at once: one attempt for the user, and the companion's turn.
    assert state["log"][-1] == {"n": 1, "seat": USER, "kind": "question", "text": "Does it need electricity?",
                                "answer": "no"}
    assert (state["attempts"], state["clues"]) == ([1, 0], [1, 0])
    assert rules.owed(state) == {"kind": "action", "seat": COMPANION} and rules.moves_open(state) == ["say"]
    state = companion_asks(state, "Kya ye ghar ke andar milti hai?")
    assert rules.moves_open(state) == ["host_answer", "say"], "the user answers; answering uses no attempt"
    assert state["attempts"] == [1, 0]
    state = TQ.act(state, rules.HostAnswer("yes"), context()).state
    assert (state["attempts"], state["clues"]) == ([1, 1], [1, 1])
    assert (state["turn"]["seat"], state["turn"]["phase"]) == (USER, rules.ACTING) and rules.owed(state) is None


def test_the_companion_never_asks_twice_in_a_row_while_the_user_has_attempts():
    state = rounds(begin(threshold=15), 6)
    seats = [entry["seat"] for entry in state["log"]]
    assert seats == [USER, COMPANION] * 6 and state["attempts"] == [6, 6]


def test_a_wrong_guess_uses_an_attempt_and_passes_the_turn():
    state = TQ.act(begin(threshold=12), rules.Guess("Mirror"), context()).state
    assert state["attempts"] == [1, 0] and state["result"] is None and state["turn"]["seat"] == COMPANION
    assert state["events"][-1]["type"] == "verdict" and state["events"][-1]["speaker"] == COMPANION
    assert state["events"][-1]["text"] in lines.LINES["hinglish"]["wrong"]
    state = rounds(companion_asks(state, question(1), "no"), 1, start=2)
    state = user_turn(state, 9)
    state["threshold"] = 2
    state = companion_guesses(state, "Elephant")
    assert state["attempts"] == [3, 3] and state["turn"]["seat"] == USER and rules.wrong_counts(state) == [1, 1]


def test_the_user_may_guess_on_any_turn_and_a_right_guess_wins_at_once():
    state = TQ.act(begin(threshold=12), rules.Guess("umbrella"), context()).state
    assert (state["result"], state["winner"], state["attempts"]) == (rules.WIN, USER, [1, 0])
    assert state["turn"]["phase"] == rules.OVER and rules.moves_open(state) == ["end"]
    assert rules.owed(state) == {"kind": "line", "seat": COMPANION, "role": "react"}, "only the closing line is left"
    reveal = [event for event in state["events"] if event["type"] == "reveal"][-1]
    assert reveal["answers"] == ["Refrigerator", SHOWN] and reveal["winner"] == USER
    assert TQ.result(TQ.act(TQ.said(TQ.reserve(state), "Wah, pakad liya!").state, rules.End(), context()).state) == "win"


def test_the_companion_wins_by_guessing_the_users_secret_after_its_threshold():
    state = rounds(begin(threshold=3), 3)
    state = user_turn(state, 4)
    assert rules.ai_may_guess(state)
    state = companion_guesses(state, "Fridge")
    assert (state["result"], state["winner"], state["attempts"]) == (rules.LOSS, COMPANION, [4, 4])
    assert TQ.result({**state, "ended": True}) == "loss"


def test_the_companions_threshold_counts_only_its_own_answered_questions():
    state = begin(threshold=3)
    for number in range(1, 4):
        state = companion_asks(user_turn(state, number), question(number), "unknown")
    state = user_turn(state, 4)
    assert state["clues"] == [4, 3] and rules.ai_may_guess(state)
    early = begin(threshold=3)
    early = rounds(early, 2)
    early = user_turn(early, 3)
    assert early["clues"] == [3, 2] and not rules.ai_may_guess(early), "the user's questions don't count"
    for fields, text in (
        ({"action_type": "guess", "question": None, "guess": "Refrigerator"}, "Final guess!"),
        ({"action_type": "question", "question": "Kya ye fridge hai?", "guess": None}, "Hmm"),
        ({"action_type": "question", "question": "Does it keep food cold?", "guess": None}, "My guess is a fridge!"),
    ):
        assert rules.action_problem(early, fields, text), fields
        with pytest.raises(IllegalMove):
            TQ.acted(early, fields, text, crisis=False, context=context())


def test_wrong_guesses_dont_count_toward_the_threshold():
    state = user_turn(begin(threshold=1), 1)
    state["threshold"] = 0      # a guess is open now; a wrong one isn't an answered question
    state = companion_guesses(state, "Elephant")
    state["threshold"] = 1
    state = user_turn(state, 2)
    assert state["clues"] == [2, 0] and not rules.ai_may_guess(state) and state["attempts"] == [2, 1]


def test_an_exhausted_player_only_answers_and_the_other_plays_on():
    state = begin(threshold=12)
    state["attempts"] = [rules.MAX_ATTEMPTS - 1, 5]
    state = user_turn(state, 1)
    assert state["attempts"][USER] == rules.MAX_ATTEMPTS and state["turn"]["seat"] == COMPANION
    state = companion_asks(state, question(1), "yes")
    assert state["turn"]["seat"] == COMPANION and rules.owed(state)["kind"] == "action", "the companion goes again"
    assert "question" not in rules.moves_open(state) and "guess" not in rules.moves_open(state)
    with pytest.raises(IllegalMove):
        TQ.act(state, rules.Guess("Umbrella"), context())
    state = companion_asks(state, question(2))
    assert rules.moves_open(state) == ["host_answer", "say"], "they still answer"


def test_both_players_out_of_attempts_is_a_draw_with_both_secrets_revealed():
    state = begin(threshold=12)
    state["attempts"] = [rules.MAX_ATTEMPTS - 1, rules.MAX_ATTEMPTS]
    state = user_turn(state, 1)
    assert (state["result"], state["winner"], state["turn"]["phase"]) == (rules.DRAW, None, rules.OVER)
    view = rules.result_view(state)
    assert view["answers"] == ["Refrigerator", SHOWN] and view["remaining"] == [0, 0]
    reveal = state["events"][-1]
    assert reveal["type"] == "reveal" and SHOWN in reveal["text"] and reveal["result"] == "draw"
    assert TQ.result({**state, "ended": True}) == "draw"


def test_an_ambiguous_guess_at_the_users_own_secret_waits_for_them_and_counts_once():
    state = user_turn(rounds(begin(threshold=1), 1), 2)
    state = companion_guesses(state, "Refrigerater")
    assert state["turn"]["phase"] == rules.JUDGING and rules.owed(state) is None
    assert rules.moves_open(state) == ["judge", "say"]
    judged = TQ.act(state, rules.Judge(True), context()).state
    assert (judged["result"], judged["attempts"]) == (rules.LOSS, [2, 2])


def test_another_known_thing_is_wrong_without_asking_the_user():
    state = companion_guesses(user_turn(rounds(begin(threshold=1), 1), 2), "Elephant")
    assert state["turn"]["phase"] == rules.ACTING and state["turn"]["seat"] == USER and state["counts"]["wrong"] == 1


def test_a_failed_turn_costs_nothing_and_can_be_retried_or_skipped():
    state = TQ.act(begin(threshold=12), rules.Question("Does it need electricity?"), context()).state
    reserved = TQ.reserve_request(state, "action")
    failed = TQ.request_failed(reserved, "action").state
    assert failed["turn"]["status"] == rules.FAILED and rules.owed(failed) is None and failed["attempts"] == [1, 0]
    assert rules.moves_open(failed) == ["retry", "skip", "say"]
    retried = TQ.act(failed, rules.Retry(), context()).state
    assert rules.owed(retried) == {"kind": "action", "seat": COMPANION}
    skipped = TQ.act(TQ.request_failed(retried, "action").state, rules.Skip(), context()).state
    assert skipped["attempts"] == [1, 0] and skipped["turn"]["seat"] == USER and skipped["counts"]["skipped"] == 1


def test_a_question_the_companion_couldnt_answer_is_withdrawn_and_the_user_asks_again():
    state = TQ.act(begin(threshold=12), rules.Question(question(1)), context()).state
    reserved = TQ.reserve_request(state, "answer")
    turn_id, tries, number = reserved["turn"]["id"], reserved["turn"]["tries"], reserved["turn"]["number"]
    failed = TQ.request_failed(reserved, "answer").state
    withdrawn = TQ.act(failed, rules.Skip(), context()).state
    turn = withdrawn["turn"]
    assert (turn["seat"], turn["phase"], turn["number"], turn["question"]) == (USER, rules.ACTING, number, None)
    assert withdrawn["attempts"] == [0, 0] and not TQ.owes(withdrawn, turn_id, "answer", tries)
    assert withdrawn["events"][-1] == {**withdrawn["events"][-1], "type": "skipped", "phase": rules.ANSWERING}


def test_tries_run_out_and_only_skipping_is_left():
    state = TQ.act(begin(threshold=12), rules.Question("Does it need electricity?"), context()).state
    for _ in range(rules.Limits().action_attempts):
        state = TQ.request_failed(TQ.reserve_request(state, "action"), "action").state
        if "retry" in rules.moves_open(state):
            state = TQ.act(state, rules.Retry(), context()).state
    assert "retry" not in rules.moves_open(state) and "skip" in rules.moves_open(state)
    with pytest.raises(IllegalMove):
        TQ.reserve_request(TQ.act(state, rules.Retry(), context()).state, "action")


def test_a_late_result_for_an_old_try_or_turn_isnt_owed():
    state = TQ.act(begin(threshold=12), rules.Question("Does it need electricity?"), context()).state
    state = TQ.reserve_request(state, "action")
    turn_id, tries = state["turn"]["id"], state["turn"]["tries"]
    assert TQ.owes(state, turn_id, "action", tries) and not TQ.owes(state, turn_id, "answer", tries)
    skipped = TQ.act(TQ.request_failed(state, "action").state, rules.Skip(), context()).state
    assert not TQ.owes(skipped, turn_id, "action", tries)
    won = TQ.act(skipped, rules.Guess("Umbrella"), context()).state
    assert not any(TQ.owes(won, won["turn"]["id"], kind, won["turn"]["tries"]) for kind in ("action", "answer"))


def test_the_companion_answers_from_its_own_secrets_facts_without_a_model():
    state = TQ.act(begin(threshold=12), rules.Question("Is it a living thing?"), context()).state
    assert state["log"][-1]["answer"] == "no" and state["attempts"] == [1, 0]
    answer = state["events"][-1]
    assert answer["type"] == "answer" and answer["speaker"] == COMPANION
    assert answer["text"] in lines.LINES["hinglish"]["no"]


def test_the_user_naming_a_thing_is_told_to_guess_instead():
    with pytest.raises(IllegalMove) as refused:
        TQ.act(begin(), rules.Question("Is it an umbrella?"), context())
    assert refused.value.code == "invalid_question" and "Make a guess" in refused.value.detail


def test_a_question_the_facts_dont_cover_waits_for_the_companion_and_its_answer_is_checked():
    state = TQ.act(begin(threshold=12), rules.Question("Would my grandmother like it?"), context()).state
    assert rules.owed(state) == {"kind": "answer", "seat": COMPANION}
    reserved = TQ.reserve_request(state, "answer")
    for answer, text in (("yes", "Haan, umbrella sabko pasand hai"), ("yes", "Chhatri toh hai hi"),
                         ("probably", "Shayad")):
        with pytest.raises(IllegalMove):
            TQ.host_said(reserved, answer, text, crisis=False, context=context())
    answered = TQ.host_said(reserved, "sometimes", "Kabhi-kabhi!", crisis=False, context=context()).state
    assert answered["log"][-1]["answer"] == "sometimes" and answered["attempts"] == [1, 0]


def test_the_two_investigations_stay_apart():
    state = companion_asks(TQ.act(begin(threshold=12), rules.Question("Does it need electricity?"), context()).state,
                           "Does it need electricity?", "yes")
    assert rules.asked(state, USER) == [("Does it need electricity?", "no")]
    assert rules.asked(state, COMPANION) == [("Does it need electricity?", "yes")]
    # The companion's question doesn't settle the user's own, nor the other way round.
    assert rules.host_answer_for(state, "Kya ise bijli chahiye?") == "no"
    assert rules.action_problem(state, {"action_type": "question", "question": "Kya ise bijli chahiye?",
                                        "guess": None}, "Hmm, phir se?")
    fresh = TQ.act(begin(threshold=12), rules.Question("Is it found at home?"), context()).state
    assert rules.action_problem(fresh, {"action_type": "question", "question": "Is it found at home?",
                                        "guess": None}, "Pehle jagah dekhte hain.") == ""


def test_table_talk_plans_a_reply_and_never_uses_an_attempt():
    state = begin(threshold=12)
    talked = TQ.act(state, rules.Say("Ready ho?", None), context(speakers=(COMPANION,))).state
    assert talked["attempts"] == [0, 0] and [step["speaker"] for step in talked["turn"]["steps"]] == [COMPANION]
    assert rules.owed(talked)["kind"] == "line"
    replied = TQ.said(TQ.reserve(talked), "Haan bilkul!").state
    assert replied["events"][-1]["type"] == "reply" and replied["attempts"] == [0, 0]
    assert rules.owed(replied) is None and rules.moves_open(replied)[:2] == ["question", "guess"]


def test_ending_is_a_move_only_once_the_game_is_over():
    with pytest.raises(IllegalMove) as refused:
        TQ.act(begin(), rules.End(), context())
    assert refused.value.code == "not_now"


def test_ending_erases_every_word_and_the_users_secret():
    state = TQ.act(begin(threshold=12), rules.Guess("Chhatri"), context()).state
    ended = TQ.act(state, rules.End(), context()).state
    assert ended["ended"] and ended["erased"] and TQ.outcome(ended).finished and TQ.outcome(ended).winner == USER
    assert ended["events"] == [] and ended["mysteries"][USER]["answer"] == "" and ended["mysteries"][USER]["aliases"] == []
    assert all(entry["text"] == "" for entry in ended["log"])
    assert "Refrigerator" not in json.dumps(ended) and "Fridge" not in json.dumps(ended)
    result = rules.result_view(ended)
    assert result["outcome"] == "win" and result["answers"] == [None, SHOWN] and result["winning_guess"] is None


def test_abandoning_early_ends_without_a_winner_and_keeps_the_bank_answer():
    state = rounds(begin(threshold=12), 2)
    abandoned = TQ.erase(state)
    assert abandoned["ended"] and abandoned["result"] == rules.ENDED and abandoned["winner"] is None
    assert rules.result_view(abandoned)["answers"] == [None, SHOWN] and TQ.result(abandoned) is None
    assert rules.result_view(abandoned)["attempts"] == [2, 2] and "Refrigerator" not in json.dumps(abandoned)


def test_a_finished_game_keeps_its_length_and_an_abandoned_one_has_none():
    state = TQ.act(begin(threshold=12), rules.Guess("Chhatri"), context()).state
    ended = TQ.act(state, rules.End(), rules.Context(now=NOW + 125_000, rng=Random(1), language="hinglish")).state
    assert TQ.view_at(ended, NOW + 9_000_000)["duration_s"] == 125
    assert TQ.view_at(begin(), NOW + 60_000)["duration_s"] == 60, "a game still going is timed until now"
    assert TQ.view_at(TQ.erase(begin()), NOW + 9_000_000)["duration_s"] is None


# --- What the browser sees -------------------------------------------------------------------------

def test_the_view_never_shows_the_threshold_or_the_companions_secret_before_the_end():
    state = rounds(TQ.begin(["arjun"], "english", NOW, {**FRIDGE, "seed": 11}), 2)
    theirs = state["mysteries"][COMPANION]
    for shown in (json.dumps(TQ.view_at(state, NOW)), json.dumps(TQ.preview(state))):
        assert theirs["answer"] not in shown and theirs["id"] not in shown and "threshold" not in shown
    view = TQ.view_at(state, NOW)
    assert view["attempts"] == [2, 2] and view["remaining"] == [18, 18] and view["clues"] == [2, 2]
    assert view["wrong"] == [0, 0] and view["result"] is None and view["category"] == "everyday_objects"


def test_the_user_sees_their_own_secret():
    view = TQ.view_at(begin(), NOW)
    assert view["secret"]["answer"] == "Refrigerator" and view["secret"]["aliases"] == ["Fridge", "Frij"]
    assert "Umbrella" not in json.dumps(view)


def test_stored_moves_never_carry_words_or_the_secret():
    assert rules.stored(rules.Secret("Refrigerator", ("Fridge",)), 1) == {"type": "secret", "turn": 1,
                                                                          "source": "custom"}
    assert rules.stored(rules.Question("Is it alive?"), 2) == {"type": "question", "turn": 2, "chars": 12}
    assert rules.stored(rules.HostAnswer("yes"), 2) == {"type": "host_answer", "turn": 2, "answer": "yes"}


def test_parse_refuses_what_isnt_a_move():
    for action in ({"type": "question", "text": "  "}, {"type": "host_answer", "answer": "maybe"},
                   {"type": "judge", "correct": "yes"}, {"type": "secret"}, {"type": "secret", "aliases": "x"}):
        with pytest.raises(IllegalMove):
            rules.parse(action)
    assert rules.parse({"type": "secret", "from_bank": True, "text": "ignored"}) == rules.Secret(None, (), True)


# --- Matches saved under the old rules ------------------------------------------------------------

def old_match(**changes):
    """A match as the one-host rules saved it: the user hosted a fridge and two companions guessed."""
    return {"schema": 1, "players": ["user", "aarav", "meera"], "language": "hinglish", "mode": "companions_guess",
            "host": 0, "setup": {"host": "user", "category": "any", "from_bank": False}, "category": None,
            "mystery": {"source": "custom", "id": None, "answer": "Refrigerator", "aliases": ["Fridge"], "also": [],
                        "category": None},
            "threshold": 12, "max_attempts": 20, "attempts": 4, "clues": 4, "order": [1, 2], "next": 4,
            "turn": {"number": 5, "id": "abc", "seat": 1, "phase": "acting", "status": "ready", "question": None,
                     "guess": None, "steps": []},
            "log": [{"n": 1, "seat": 1, "kind": "question", "text": "Is it alive?", "answer": "no"}],
            "result": None, "solved_by": None, "events": [{"seq": 1, "speaker": 1, "type": "question",
                                                            "text": "Is it alive?"}],
            "digest": "", "seq": 1, "shown": [], "counts": {}, "requests": 3, "started_at": NOW, "ended_at": None,
            "ended": False, "erased": False, **changes}


def test_an_old_one_host_match_is_shown_and_can_only_be_ended():
    state = old_match()
    view = TQ.view_at(state, NOW + 60_000)
    assert view["legacy"] and view["moves"] == ["end"] and view["owed"] is None and view["events"] == []
    assert "Refrigerator" not in json.dumps(view) and TQ.legal_moves(state) == ["end"]
    assert TQ.owed(state) is None and TQ.pending(state) is None and not TQ.owes(state, "abc", "action", 0)
    for move in (rules.Question("Is it alive?"), rules.Guess("Fridge"), rules.Skip()):
        with pytest.raises(IllegalMove) as refused:
            TQ.act(state, move, context())
        assert refused.value.code == "old_rules"
    ended = TQ.act(state, rules.End(), context()).state
    assert ended["ended"] and ended["erased"] and ended["result"] == "ended" and ended["schema"] == 1
    assert ended["mystery"]["answer"] == "" and ended["events"] == [] and ended["log"][0]["text"] == ""
    assert ended["attempts"] == 4 and ended["order"] == [1, 2], "nothing is reinterpreted"
    assert TQ.outcome(ended).finished and TQ.result(ended) is None
    assert TQ.legal_moves(ended) == [] and TQ.seat_to_move(ended) is None


def test_an_old_match_lists_with_its_old_result_and_a_bank_answer():
    solved = old_match(result="solved", ended=True, mystery={"source": "bank", "id": "tq_animals_001",
                                                              "answer": "Elephant", "aliases": [], "also": []})
    assert TQ.preview(solved) == {"schema": 1, "legacy": True, "phase": "ended", "players": ["user", "aarav", "meera"],
                                  "attempts": 4, "max_attempts": 20, "result": "solved", "answer": "Elephant"}
    assert TQ.preview(old_match())["answer"] is None
    assert TQ.options_of(old_match()) == {"category": "surprise"}
    assert legacy.erase(old_match())["mystery"]["answer"] == "" and TQ.erase(old_match())["schema"] == 1
