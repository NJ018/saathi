"""20 Questions without a server: the mystery bank, how words are read, and the rules: hosts, the locked
mystery, the attempt counter, the companions' guessing threshold, turns, judging, erasing and what the
browser may see."""
import json
from random import Random

import pytest

from app.games import GAMES
from app.games.base import IllegalMove
from app.games.twenty_questions import bank, lines, rules, wording

NOW = 1_800_000_000_000
TQ = GAMES["20-questions"]
FRIDGE = {"mode": "companions_guess", "secret": "Refrigerator", "aliases": ["Fridge", "Frij"],
          "category": "everyday_objects", "seed": 7}


def context(seed=1, **extra):
    return rules.Context(now=NOW, rng=Random(seed), language="hinglish", **extra)


def begin(companions=("aarav", "meera", "kabir"), threshold=None, **options):
    state = TQ.begin(list(companions), "hinglish", NOW, {**FRIDGE, **options})
    if threshold is not None:
        state["threshold"] = threshold
    return state


def ask(state, question, answer=None):
    """The companion whose turn it is asks `question`; the user, hosting, answers it if `answer` is given."""
    state = TQ.acted(state, {"action_type": "question", "question": question, "guess": None}, f"Achha. {question}",
                     crisis=False, context=context()).state
    return TQ.act(state, rules.HostAnswer(answer), context()).state if answer else state


def guess(state, text):
    return TQ.acted(state, {"action_type": "guess", "question": None, "guess": text}, f"Mera guess: {text}!",
                    crisis=False, context=context()).state


def questions(count):
    """`count` different questions none of which names a thing."""
    return [f"Is it used by people in situation number {number}?" for number in range(1, count + 1)]


def gather(state, count):
    for text in questions(count):
        state = ask(state, text, "yes")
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


def test_the_user_hosting_their_own_secret_locks_it_with_bank_names_added():
    state = begin()
    assert state["host"] == rules.USER and state["mystery"]["source"] == "custom"
    assert state["mystery"]["answer"] == "Refrigerator" and state["mystery"]["aliases"] == ["Fridge", "Frij"]
    assert set(state["mystery"]["also"]) == {"फ्रिज", "रेफ्रिजरेटर"}
    assert state["category"] == "everyday_objects" and state["order"] and rules.USER not in state["order"]
    assert rules.owed(state) == {"kind": "action", "seat": state["order"][0]}
    assert [event["type"] for event in state["events"]] == ["locked"]


def test_a_user_who_hosts_without_a_secret_chooses_it_in_the_match():
    state = begin(secret=None, aliases=[])
    assert state["mystery"] is None and rules.phase(state) == rules.SECRET
    assert rules.moves_open(state) == ["secret", "end"] and rules.owed(state) is None
    with pytest.raises(IllegalMove):
        TQ.act(state, rules.Question("Is it alive?"), context())
    locked = TQ.act(state, rules.Secret("Mumbai", (), "places"), context()).state
    assert locked["mystery"]["answer"] == "Mumbai" and locked["category"] == "places"
    assert rules.phase(locked) == rules.ACTING
    with pytest.raises(IllegalMove) as refused:
        TQ.act(locked, rules.Secret("Delhi", (), None), context())
    assert refused.value.code == "not_now"


def test_a_user_may_have_the_bank_pick_their_secret():
    state = TQ.act(begin(secret=None, aliases=[]), rules.Secret(None, (), "animals", True), context()).state
    assert state["mystery"]["source"] == "bank" and state["mystery"]["category"] == "animals"
    assert state["shown"] == [[state["mystery"]["id"], NOW]]


@pytest.mark.parametrize("secret, aliases", [("", ()), ("x" * 70, ()), ("one two three four five six seven", ()),
                                             ("!!!", ()), ("Fridge", tuple(f"alias {n}" for n in range(9)))])
def test_a_secret_that_isnt_a_short_name_is_refused(secret, aliases):
    assert rules.secret_problem(secret, aliases)


def test_a_companion_hosts_a_bank_mystery_and_the_user_guesses_first():
    state = TQ.begin(["aarav", "meera"], "english", NOW, {"mode": "guess_companion", "host": "aarav",
                                                          "category": "animals", "seed": 3})
    assert state["host"] == 1 and state["mystery"]["source"] == "bank"
    assert state["order"] == [rules.USER, 2] and state["turn"]["seat"] == rules.USER
    assert [event["type"] for event in state["events"]] == ["opening"]
    assert rules.owed(state) is None and "question" in rules.moves_open(state)


def test_a_surprise_host_is_drawn_from_the_table():
    hosts = {TQ.begin(["aarav", "meera"], "english", NOW, {"mode": "group", "host": "random", "seed": seed})["host"]
             for seed in range(40)}
    assert hosts == {0, 1, 2}
    companions_only = {TQ.begin(["aarav", "meera"], "english", NOW, {"mode": "guess_companion", "host": "random",
                                                                      "seed": seed})["host"] for seed in range(40)}
    assert companions_only == {1, 2}


@pytest.mark.parametrize("mode, host", [("companions_guess", "aarav"), ("guess_companion", "user"),
                                        ("group", "kiara"), ("chaos", None)])
def test_an_impossible_host_is_refused(mode, host):
    with pytest.raises(IllegalMove):
        TQ.begin(["aarav", "meera"], "english", NOW, {"mode": mode, "host": host, "seed": 1})


@pytest.mark.parametrize("companions", [("aarav",), ("aarav", "meera"), ("aarav", "meera", "kabir")])
def test_one_two_or_three_companions_take_turns_in_a_fixed_order(companions):
    state = begin(companions, threshold=15)
    order = state["order"]
    assert sorted(order) == list(range(1, len(companions) + 1))
    seen = []
    for text in questions(len(companions) * 2):
        seen.append(state["turn"]["seat"])
        state = ask(state, text, "no")
    assert seen == order * 2


# --- Playing ---------------------------------------------------------------------------------

def test_every_answered_question_is_one_attempt_and_one_clue():
    state = ask(begin(threshold=12), "Kya ye living thing hai?")
    assert (state["attempts"], state["clues"], state["turn"]["phase"]) == (0, 0, rules.ANSWERING)
    assert rules.moves_open(state)[:2] == ["host_answer", "skip"]
    state = TQ.act(state, rules.HostAnswer("unknown"), context()).state
    assert (state["attempts"], state["clues"]) == (1, 1)
    assert state["log"][-1] == {"n": 1, "seat": state["order"][0], "kind": "question", "text": "Kya ye living thing hai?",
                                "answer": "unknown"}


def test_companions_cant_guess_before_the_threshold_even_in_disguise():
    state = gather(begin(threshold=12), 11)
    assert not rules.ai_may_guess(state) and rules.permitted(state) == ("question",)
    for fields, text in (
        ({"action_type": "guess", "question": None, "guess": "Refrigerator"}, "Final guess!"),
        ({"action_type": "question", "question": "Kya ye fridge hai?", "guess": None}, "Hmm"),
        ({"action_type": "question", "question": "Is it a pressure cooker?", "guess": None}, "Hmm"),
        ({"action_type": "question", "question": "Does it keep food cold?", "guess": None}, "My guess is a fridge!"),
    ):
        assert rules.action_problem(state, fields, text), fields
        with pytest.raises(IllegalMove):
            TQ.acted(state, fields, text, crisis=False, context=context())
    state = ask(state, "Does it keep food cold?", "yes")
    assert state["clues"] == 12 and rules.ai_may_guess(state) and rules.permitted(state) == ("question", "guess")


def test_guesses_dont_count_toward_the_threshold():
    state = TQ.begin(["aarav"], "english", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 5})
    state["threshold"] = 1
    for text in ("Lion", "Tiger", "Cow"):
        if state["mystery"]["answer"] in (text,):
            continue
        state = TQ.act(state, rules.Guess(text), context()).state
    assert state["clues"] == 0 and state["attempts"] >= 2 and not rules.ai_may_guess(state)


def test_the_user_may_guess_on_any_turn_of_theirs():
    state = TQ.begin(["aarav"], "english", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 5})
    answer = state["mystery"]["answer"]
    solved = TQ.act(state, rules.Guess(answer), context()).state
    assert solved["result"] == rules.SOLVED and solved["solved_by"] == rules.USER and solved["attempts"] == 1


def test_the_acceptance_match_solved_on_attempt_thirteen():
    """User hosts Refrigerator; Aarav, Meera and Kabir take turns; threshold 12; solved on attempt 13."""
    state = begin(threshold=12)
    script = ["Kya ye living thing hai?", "Kya ye ghar mein milti hai?", "Kya ise electricity chahiye?",
              "Kya ise aasani se carry kar sakte hain?", "Kya ye usually kitchen mein hoti hai?",
              "Kya iska kaam food preserve karna hai?", "Kya iske andar shelves hoti hain?", "Kya iska door hota hai?",
              "Kya ye temperature kam karti hai?", "Kya ye normally poore din on rehti hai?",
              "Kya ismein bottles rakh sakte hain?", "Kya ismein freezer compartment bhi ho sakta hai?"]
    answers = ["no", "yes", "yes", "no", "yes", "yes", "yes", "yes", "yes", "yes", "yes", "yes"]
    for text, answer in zip(script, answers, strict=True):
        state = ask(state, text, answer)
    guesser = state["turn"]["seat"]
    state = guess(state, "Refrigerator")
    assert (state["result"], state["solved_by"], state["attempts"], state["clues"]) == (rules.SOLVED, guesser, 13, 12)
    result = rules.result_view(state)
    assert result == {"outcome": "solved", "answer": "Refrigerator", "solved_by": guesser, "attempts": 13, "clues": 12,
                      "wrong": 0, "remaining": 7, "guesses": [{"seat": guesser, "text": "Refrigerator", "correct": True}]}
    assert rules.moves_open(state) == ["end"]
    with pytest.raises(IllegalMove):
        TQ.acted(state, {"action_type": "guess", "question": None, "guess": "Fridge"}, "", crisis=False,
                 context=context())
    # Two teammates react; the solver already had their say with the guess.
    assert [step["moment"] for step in state["turn"]["steps"]] == ["solved", "solved"]
    assert guesser not in [step["speaker"] for step in state["turn"]["steps"]]


def test_a_wrong_guess_after_the_threshold_uses_an_attempt_and_play_goes_on():
    state = gather(begin(threshold=10), 10)
    guesser = state["turn"]["seat"]
    state = guess(state, "Washing machine")
    assert state["turn"]["phase"] == rules.JUDGING and state["attempts"] == 10     # the user hosts: they judge
    state = TQ.act(state, rules.Judge(False), context()).state
    assert (state["attempts"], state["counts"]["wrong"], state["result"]) == (11, 1, None)
    assert state["turn"]["seat"] != guesser
    assert [step["moment"] for step in state["turn"]["steps"]] == ["wrong_guess"]
    with pytest.raises(IllegalMove):        # the same wrong guess twice is refused, not counted
        guess(state, "washing machine!")
    state = TQ.act(state, rules.Skip(), context()).state
    state = guess(state, "Fridge")
    assert state["result"] == rules.SOLVED


def test_an_ambiguous_custom_guess_waits_for_the_user_and_counts_once():
    state = gather(begin(threshold=10), 10)
    state = guess(state, "Refrigerater")
    assert state["turn"]["phase"] == rules.JUDGING and rules.owed(state) is None
    assert rules.moves_open(state) == ["judge", "say", "end"]
    with pytest.raises(IllegalMove):
        TQ.act(state, rules.Skip(), context())
    judged = TQ.act(state, rules.Judge(True), context()).state
    assert (judged["result"], judged["attempts"], judged["mystery"]["answer"]) == (rules.SOLVED, 11, "Refrigerator")


def test_another_known_thing_is_wrong_without_asking_the_user():
    state = guess(gather(begin(threshold=10), 10), "Elephant")
    assert state["turn"]["phase"] == rules.ACTING and state["counts"]["wrong"] == 1


def test_twenty_attempts_end_the_game_unsolved_and_reveal_the_answer():
    state = gather(begin(threshold=15), 19)
    assert state["attempts"] == 19 and state["result"] is None
    state = ask(state, "Is it heavy to lift on your own?", "yes")
    assert (state["result"], state["attempts"], state["turn"]["phase"]) == (rules.UNSOLVED, 20, rules.OVER)
    reveal = state["events"][-1]
    assert reveal["type"] == "reveal" and reveal["answer"] == "Refrigerator" and reveal["result"] == "unsolved"
    assert rules.result_view(state)["remaining"] == 0 and rules.owed(state)["kind"] == "line"


def test_skipping_and_failures_cost_no_attempt():
    state = begin(threshold=12)
    first = state["turn"]["seat"]
    reserved = TQ.reserve_request(state, "action")
    failed = TQ.request_failed(reserved, "action").state
    assert failed["turn"]["status"] == rules.FAILED and rules.owed(failed) is None
    assert "retry" in rules.moves_open(failed) and failed["attempts"] == 0
    retried = TQ.act(failed, rules.Retry(), context()).state
    assert rules.owed(retried) == {"kind": "action", "seat": first}
    skipped = TQ.act(retried, rules.Skip(), context()).state
    assert skipped["attempts"] == 0 and skipped["turn"]["seat"] != first and skipped["counts"]["skipped"] == 1


def test_tries_run_out_and_only_skipping_is_left():
    state = begin(threshold=12)
    for _ in range(rules.Limits().action_attempts):
        state = TQ.request_failed(TQ.reserve_request(state, "action"), "action").state
        if "retry" in rules.moves_open(state):
            state = TQ.act(state, rules.Retry(), context()).state
    assert "retry" not in rules.moves_open(state) and "skip" in rules.moves_open(state)
    with pytest.raises(IllegalMove):
        TQ.reserve_request(TQ.act(state, rules.Retry(), context()).state, "action")


def test_a_late_result_for_an_old_try_or_turn_isnt_owed():
    state = TQ.reserve_request(begin(threshold=12), "action")
    turn_id, tries = state["turn"]["id"], state["turn"]["tries"]
    assert TQ.owes(state, turn_id, "action", tries)
    assert not TQ.owes(state, turn_id, "answer", tries)
    skipped = TQ.act(state, rules.Skip(), context()).state
    assert not TQ.owes(skipped, turn_id, "action", tries)


def test_the_user_asks_a_companion_host_who_answers_from_facts_without_a_model():
    state = TQ.begin(["aarav"], "hinglish", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 11})
    facts = bank.load().by_id(state["mystery"]["id"]).facts
    state = TQ.act(state, rules.Question("Is it a living thing?"), context()).state
    expected = "yes" if facts.get("living") is True else "no" if facts.get("living") is False else None
    if expected is None:
        assert rules.owed(state) == {"kind": "answer", "seat": 1}
        return
    assert state["log"][-1]["answer"] == expected and state["attempts"] == 1
    answer = state["events"][-1]
    assert answer["type"] == "answer" and answer["text"] in lines.LINES["hinglish"][expected]
    with pytest.raises(IllegalMove) as again:
        TQ.act(state, rules.Question("Kya ye living thing hai?"), context())
    assert again.value.code == "invalid_question"


def test_the_user_naming_a_thing_is_told_to_guess_instead():
    state = TQ.begin(["aarav"], "english", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 11})
    with pytest.raises(IllegalMove) as refused:
        TQ.act(state, rules.Question("Is it a refrigerator?"), context())
    assert "final guess" in refused.value.detail and state["attempts"] == 0


def test_a_question_facts_dont_cover_waits_for_the_host_and_its_answer_is_checked():
    state = TQ.begin(["aarav"], "english", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 11})
    state = TQ.act(state, rules.Question("Would my grandmother like it?"), context()).state
    assert rules.owed(state) == {"kind": "answer", "seat": 1}
    reserved = TQ.reserve_request(state, "answer")
    name = state["mystery"]["answer"]
    with pytest.raises(IllegalMove):
        TQ.host_said(reserved, "yes", f"Haan, {name} sabko pasand hai", crisis=False, context=context())
    with pytest.raises(IllegalMove):
        TQ.host_said(reserved, "probably", "Shayad", crisis=False, context=context())
    answered = TQ.host_said(reserved, "sometimes", "Kabhi-kabhi!", crisis=False, context=context()).state
    assert answered["log"][-1]["answer"] == "sometimes" and answered["attempts"] == 1
    again = TQ.act(answered, rules.Question("Would my grandmother like it??"), context()).state
    assert again["log"][-1]["answer"] == "sometimes", "the same question gets the same answer, without a model"


def test_table_talk_plans_replies_and_never_uses_an_attempt():
    state = begin(threshold=12)
    talked = TQ.act(state, rules.Say("Kitne smart ho tum log!", "everyone"), context(speakers=(2, 1))).state
    assert talked["attempts"] == 0 and [step["speaker"] for step in talked["turn"]["steps"]] == [2, 1]
    assert rules.owed(talked)["kind"] == "line"
    reserved = TQ.reserve(talked)
    replied = TQ.said(reserved, "Shukriya!").state
    assert replied["events"][-1]["type"] == "reply" and replied["attempts"] == 0
    dropped = TQ.drop(TQ.reserve(replied)).state
    assert dropped["events"][-1]["type"] == "missed" and rules.owed(dropped)["kind"] == "action"


def test_ending_erases_every_word_and_the_users_secret():
    state = guess(gather(begin(threshold=10), 10), "Refrigerator")
    ended = TQ.act(state, rules.End(), context()).state
    assert ended["ended"] and ended["erased"] and TQ.outcome(ended).finished
    assert ended["events"] == [] and ended["mystery"]["answer"] == "" and ended["mystery"]["aliases"] == []
    assert all(entry["text"] == "" for entry in ended["log"])
    assert "Refrigerator" not in json.dumps(ended) and "Fridge" not in json.dumps(ended)
    assert rules.result_view(ended)["outcome"] == "solved" and rules.result_view(ended)["answer"] is None


def test_ending_early_has_no_result_but_keeps_a_bank_answer():
    state = TQ.begin(["aarav"], "english", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 11})
    ended = TQ.act(state, rules.End(), context()).state
    assert rules.result_view(ended)["outcome"] == "ended"
    assert rules.result_view(ended)["answer"] == state["mystery"]["answer"]


# --- What the browser sees -------------------------------------------------------------------------

def test_the_view_never_shows_the_threshold_or_a_bank_mystery_before_the_end():
    state = TQ.begin(["aarav", "meera"], "english", NOW, {"mode": "guess_companion", "host": "aarav", "seed": 11})
    shown = json.dumps(TQ.view_at(state, NOW))
    assert state["mystery"]["answer"] not in shown and state["mystery"]["id"] not in shown
    assert "threshold" not in shown and str(state["threshold"]) not in json.dumps(TQ.view_at(state, NOW)["counts"])
    assert TQ.view_at(state, NOW)["secret"] is None
    assert json.dumps(TQ.preview(state)).find(state["mystery"]["answer"]) == -1


def test_the_user_hosting_sees_their_own_secret():
    view = TQ.view_at(begin(), NOW)
    assert view["secret"]["answer"] == "Refrigerator" and view["secret"]["aliases"] == ["Fridge", "Frij"]
    assert "threshold" not in json.dumps(view)


def test_stored_moves_never_carry_words_or_the_secret():
    assert rules.stored(rules.Secret("Refrigerator", ("Fridge",)), 1) == {"type": "secret", "turn": 1,
                                                                          "source": "custom"}
    assert rules.stored(rules.Question("Is it alive?"), 2) == {"type": "question", "turn": 2, "chars": 12}
    assert rules.stored(rules.HostAnswer("yes"), 2) == {"type": "host_answer", "turn": 2, "answer": "yes"}


def test_parse_refuses_what_isnt_a_move():
    for action in ({"type": "question", "text": "  "}, {"type": "host_answer", "answer": "maybe"},
                   {"type": "judge", "correct": "yes"}, {"type": "secret"}, {"type": "secret", "category": "nope",
                                                                              "text": "x"}):
        with pytest.raises(IllegalMove):
            rules.parse(action)
    assert rules.parse({"type": "secret", "from_bank": True, "text": "ignored"}) == rules.Secret(None, (), None, True)
