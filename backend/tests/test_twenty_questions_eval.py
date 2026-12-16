"""Offline run of the 20 Questions cases (eval/twenty_questions.py) through the real graph with a scripted model.
No provider calls; live runs are opt-in with --live. The script asks fixed questions and never reasons, so this
checks the cases, the request per turn, what each of the companion's roles is told and the report, never how
well anyone plays."""
import json

import pytest
from langchain_core.messages import AIMessage

from app.games.twenty_questions import bank, rules, wording
from app.personas.registry import CHARACTERS
from eval.twenty_questions import (CASES, USER_HOST, USER_QUESTIONS, graph_writer, model_answer, mystery_of, run_case,
                                   started, summarize)

# Questions no mystery's name is in, and that the late game's prelude hasn't asked.
QUESTIONS = ["Is it bigger than a sofa?", "Would you find it outdoors?", "Is it older than a hundred years?",
             "Is it famous in India?", "Does it make a sound?", "Is it colourful?", "Can you buy it in a shop?",
             "Is it soft to touch?", "Is it heavy?", "Do children enjoy it?", "Is it expensive?", "Is it made of metal?",
             "Does it have a smell?", "Is it connected to a festival?", "Can it move?", "Is it used for fun?",
             "Is it round?", "Would a grandparent recognise it?", "Is it seen on screens?", "Is it found in water?",
             "Does it have legs?", "Is it hot?", "Is it sweet?", "Is it useful at school?"]
LINES = ["Achha, yeh toh dilchasp ho raha hai.", "Hmm, ab picture thodi saaf ho rahi hai.", "Chalo, dekhte hain aage kya hota hai.",
         "Mazaa aa raha hai is game mein.", "Sab milke soch rahe hain, badhiya.", "Ek ek clue se baat ban rahi hai."]


def turn_message(reply, **extra):
    """A whole reply as the model returns it, the game move's keys included."""
    values = {"reply": reply, "crisis": False, "emotion": "neutral", "intensity": .2, "confidence": .8,
              "intent": "casual", "language": "hinglish", "topic": "game", "strategy": "other", **extra}
    return AIMessage(json.dumps(values, ensure_ascii=False))


class Script:
    """On its turn the companion asks the first of QUESTIONS its prompt hasn't listed, and guesses `guess` once
    guessing is open; asked about its own secret it answers `answer`; anything else is a line."""

    def __init__(self):
        self.guess, self.answer, self.prompts = None, "unknown", []

    def invoke(self, messages):
        prompt = messages[0].content
        key = next(key for key, character in CHARACTERS.items() if f"You are {character.name}, " in prompt)
        kind = "action" if "action_type" in prompt else "answer" if 'answer ("yes"' in prompt else "line"
        self.prompts.append((key, kind, prompt))
        # Numbered so no two lines open the same way, which a guesser's review would send back (GameAction.style).
        line = f"Baari {len(self.prompts)}: {LINES[(len(self.prompts) - 1) % len(LINES)]}"
        if kind == "answer":
            return turn_message("Kehna mushkil hai.", answer=self.answer)
        if kind == "action" and self.guess and "or make one final guess" in prompt:
            return turn_message(f"{line} Mera final guess!", action_type="guess", question=None, guess=self.guess)
        if kind == "action":
            question = next(text for text in QUESTIONS if f'"{text}"' not in prompt)
            return turn_message(f"{line} {question}", action_type="question", question=question, guess=None)
        return turn_message(line)

    def of(self, kind):
        return [(key, prompt) for key, made, prompt in self.prompts if made == kind]


@pytest.fixture
def script(fake_models):
    script = Script()
    fake_models["chat"].invoke.side_effect = script.invoke
    return script


def test_the_cases_cover_every_companion_three_languages_and_many_categories():
    assert sorted(case.companion for case in CASES) == sorted(CHARACTERS), "each companion plays one case"
    assert {case.language for case in CASES} == {"english", "hindi", "hinglish"} == set(USER_QUESTIONS)
    for case in CASES:
        assert mystery_of(case.secret).category == mystery_of(case.theirs).category, case.id
        assert not set(mystery_of(case.secret).names) & set(mystery_of(case.theirs).names), case.id
    categories = {mystery_of(case.secret).category for case in CASES}
    assert len(categories) >= 7 and categories <= set(bank.CATEGORIES)
    assert any("sometimes" in mystery_of(case.secret).facts.values() for case in CASES)


@pytest.mark.parametrize("language", sorted(USER_QUESTIONS))
def test_the_users_questions_are_all_askable_and_different(language):
    state = started(CASES[0])
    questions = USER_QUESTIONS[language]
    assert len(questions) == rules.MAX_ATTEMPTS and len(set(questions)) == rules.MAX_ATTEMPTS
    assert not [text for text in questions if rules.user_question_problem(state, text)]
    assert not [(a, b) for index, a in enumerate(questions) for b in questions[index + 1:] if wording.same_question(a, b)]


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_every_companion_turn_is_one_request_and_each_role_sees_only_its_own_secret(case, script):
    game = run_case(case, graph_writer())
    moves = [line for line in game["lines"] if line["kind"] in ("question", "guess")]
    assert len(script.of("action")) == len(moves), "one request each, nothing written twice"
    assert game["result"] == rules.DRAW and game["attempts"] == [rules.MAX_ATTEMPTS] * 2
    assert {line["speaker"] for line in moves} == {case.companion}
    mine, theirs = mystery_of(case.secret).names, mystery_of(case.theirs).names
    for key, prompt in script.of("action") + script.of("line"):
        if "The game is over" not in prompt:
            assert not wording.mentions(prompt, mine) and not wording.mentions(prompt, theirs), key
    for key, prompt in script.of("answer"):
        assert mystery_of(case.theirs).answer in prompt and not wording.mentions(prompt, mine), key
    assert len(script.of("answer")) == sum(line["kind"] == "answer" for line in game["lines"]) > 0
    for line in game["lines"]:
        assert all(line["checks"].values()), line


def test_a_guess_waits_for_the_threshold_and_a_right_one_ends_the_game(script):
    case = next(case for case in CASES if case.id == "fridge-acceptance")
    script.guess = "Refrigerator"
    game = run_case(case, graph_writer())
    guesses = [line for line in game["lines"] if line["kind"] == "guess"]
    assert game["result"] == rules.LOSS and game["clues"][1] == game["threshold"]
    assert game["attempts"] == [game["threshold"] + 1] * 2
    assert [line["guessing_open"] for line in guesses] == [True] and guesses[0]["correct"] is True
    closing = [line for line in game["lines"] if line["kind"] == rules.LOSS]
    assert len(closing) == 1 and closing[0]["speaker"] == "arjun"


def test_the_late_game_starts_from_its_clues_and_the_wrong_guess(script):
    case = next(case for case in CASES if case.id == "late-recovery")
    game = run_case(case, graph_writer(), turns=1)
    (_, prompt), = script.of("action")
    assert all(f'"{question}"' in prompt for question in case.prelude)
    assert 'guessed "Refrigerator": wrong' in prompt and "or make one final guess" in prompt
    first = next(line for line in game["lines"] if line["kind"] in ("question", "guess"))
    assert first["attempt"] == len(case.prelude) + 2 and game["wrong"] == [0, 1]
    # The user's turns came between: one before each prelude question, the wrong guess and the written turn,
    # and one after it before the case stopped.
    assert game["attempts"][0] == len(case.prelude) + 3


def test_a_question_the_facts_dont_settle_goes_to_the_users_stand_in(script):
    case = next(case for case in CASES if case.id == "fridge-acceptance")
    seen = []

    def ask(state, question):
        seen.append((question, state["turn"]["question"]["text"]))
        return "no"

    game = run_case(case, graph_writer(), turns=6, ask=ask)
    sources = {entry["source"] for entry in game["user_answers"]}
    assert game["unread"] == 0 and game["model_answers"] == len(seen) > 0 and sources <= {"facts", "earlier", "model"}
    assert all(question == open_question for question, open_question in seen)
    assert all(entry["answer"] == "no" for entry in game["user_answers"] if entry["source"] == "model")
    assert summarize([game])["model_answers"] == len(seen)
    offline = run_case(case, graph_writer(), turns=6)
    assert offline["model_answers"] == 0 and offline["unread"] == len(seen)


def test_the_users_stand_in_gets_the_answer_brief_turned_round_to_their_secret():
    class Model:
        def __init__(self, content):
            self.content, self.messages = content, None

        def invoke(self, messages):
            self.messages = messages
            return AIMessage(self.content)

    case = next(case for case in CASES if case.id == "fridge-acceptance")
    state = rules.play(started(case), rules.Question("Is it alive?"), rules.Context(now=0, rng=None))
    state = rules.acted(state, {"action_type": "question", "question": "Is it used for storage?", "guess": None}, "Hmm.",
                        crisis=False, context=rules.Context(now=0, rng=None))
    model = Model('{"answer": "yes"}')
    assert model_answer(model)(state, "Is it used for storage?") == "yes"
    prompt = model.messages[0].content
    assert prompt.startswith(USER_HOST) and '"Refrigerator"' in prompt and "stores food: yes" in prompt
    assert '"Is it used for storage?"' in prompt and "Umbrella" not in prompt and "Is it alive?" not in prompt
    assert model_answer(Model("not json"))(state, "Is it used for storage?") is None
    assert model_answer(Model('{"answer": "probably"}'))(state, "Is it used for storage?") is None


def test_the_summary_counts_games_answers_and_each_companions_moves(script):
    games = [run_case(case, graph_writer(), turns=4) for case in CASES[:3]]
    summary = summarize(games)
    assert summary["games"] == 3 and summary["companion_won"] == 0 and summary["average_attempts_when_won"] is None
    assert summary["guesses_before_threshold"] == 0 and summary["failed_checks"] == 0
    assert sum(summary["answers"].values()) == sum(game["clues"][1] for game in games)
    assert set(summary["by_companion"]) == {case.companion for case in CASES[:3]}
    assert summary["answer_requests"] == sum(line["kind"] == "answer" for game in games for line in game["lines"])
