"""The nine companions in English, Hinglish and Hindi: the same personality, with its examples, words and forms of
address in the turn's language (app.graph.context.turn_language, settled once per turn).

Offline: a scripted model stands in for Groq, so these tests check what each companion is told, never how well a
real model follows it.
"""
import re
from random import Random
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage

import app.games.chess.commentary  # noqa: F401  (registers its lines)
import app.games.ludo.commentary  # noqa: F401
import app.games.quiz.commentary  # noqa: F401
from app.games import reactions
from app.games.truth_or_dare import lines as tod_lines
from app.games.truth_or_dare import rules as tod_rules
from app.games.twenty_questions import lines as tq_lines
from app.graph.builder import build_graph
from app.graph.context import TurnContext, detected_language, turn_language
from app.graph.nodes.respond import build_system_prompt
from app.personas import social
from app.personas.identity import child_word
from app.personas.registry import CHARACTERS, PROMPT_DIR, character_prompt
from app.services import truth_or_dare, twenty_questions, would_you_rather
from tests.conftest import turn_message
from tests.test_language import DIRECTIVE, directive, ludo, profile, state
from tests.test_truth_or_dare_social import challenged
from tests.test_twenty_questions_rules import begin, user_turn
from tests.test_would_you_rather_choice import table

LANGUAGES = ("english", "hinglish", "hindi")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
MESSAGES = {"english": "Work was long today and I'm finally home.",
            "hinglish": "Aaj kaam bahut lamba tha yaar, ab ghar pe hoon.",
            "hindi": "आज काम बहुत लंबा था, अब घर पर हूँ।"}
REPLIES = {"english": "That sounds like a long one. Glad you're home now.",
           "hinglish": "Haan, din kaafi lamba tha. Ab aaram se baitho.",
           "hindi": "हाँ, दिन काफ़ी लंबा था। अब आराम से बैठो।"}


def persona_file(key):
    """(the personality paragraph, {language: example}), read straight from the persona's file."""
    text = (PROMPT_DIR / "characters" / f"{key}.md").read_text(encoding="utf-8")
    personality, *sections = text.split("\n## ")
    return personality.strip(), dict((section.split("\n", 1)[0], section.split("\n", 1)[1].strip()) for section in sections)


def company(key):
    """Someone to share a table with: a parent figure, so forms of address show."""
    return "papa" if key == "maa" else "maa"


# --- The persona files ----------------------------------------------------------------------

@pytest.mark.parametrize("key", CHARACTERS)
def test_each_persona_file_keeps_one_labelled_example_per_language(key):
    _, examples = persona_file(key)
    assert list(examples) == list(LANGUAGES)
    for language, example in examples.items():
        user, companion = example.split("\n")
        assert user.startswith("User: ") and companion.startswith(f"{CHARACTERS[key].name.split()[0]}: ")
        assert detected_language(companion.split(": ", 1)[1]) == language, (key, language)


def test_an_unknown_language_gets_the_english_example():
    assert character_prompt("aarav", "klingon") == character_prompt("aarav", "english")


# --- Every companion in every language -------------------------------------------------------

@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("key", CHARACTERS)
def test_each_companion_speaks_the_turns_language_as_itself(key, language, fake_models):
    character, others = CHARACTERS[key], [other for other in LANGUAGES if other != language]
    chat = state(MESSAGES[language], persona=key)
    context = TurnContext(preferred_language=others[0], age_group="adult")
    personality, examples = persona_file(key)

    # 1, 2 and 9: the message settles the language, and one direction says so, with nothing contradicting it.
    assert turn_language(chat, context) == language
    prompt = build_system_prompt(chat, context)
    assert directive(prompt) == language and sum(text in prompt for text in DIRECTIVE.values()) == 1
    assert "\n## " not in prompt
    # 3 and 8: the personality in full, with only the example in this language.
    assert personality in prompt and examples[language] in prompt
    assert not any(examples[other] in prompt for other in others)
    # 6 and 7: who they are and who they are to the user, the same in every language.
    assert f"You are {character.name}," in prompt and f"Stay {character.name} ({character.role}) throughout" in prompt
    assert f'"gender": "{character.gender}"' in prompt
    assert f"Use {character.grammar} grammatical agreement" in prompt
    assert ("This role is for adults." in prompt) is character.category.adults_only
    if character.category_key == "parent":
        assert f"If a word for one's child fits, it's “{child_word('neutral', language)}”." in prompt

    # 4 and 5: at a table, the words and forms of address are this language's.
    described = social.describe(key, [company(key)], language)
    assert f"now and then rather than in every line: {social.WORDS[key][language]}." in described
    assert not any(social.WORDS[key][other] in described for other in others
                   if social.WORDS[key][other] != social.WORDS[key][language])
    honorific = {"english": None, "hinglish": "“ji”", "hindi": "“जी”"}[language]
    if honorific:
        assert honorific in described
    else:
        assert f"With {CHARACTERS[company(key)].name}:" in described and "ji”" not in described
        assert not DEVANAGARI.search(described)

    # 10: one model call for the turn, and the reply is kept.
    fake_models["chat"].invoke.return_value = turn_message(REPLIES[language], language=language)
    result = build_graph().invoke(chat, context=context)
    assert fake_models["chat"].invoke.call_count == 1 and result["messages"][-1].content == REPLIES[language]


@pytest.mark.parametrize("key", CHARACTERS)
def test_a_companions_behaviour_is_the_same_in_every_language(key):
    """Only the words and forms of address change: every other line of a table description is the same."""
    def without_words(language):
        described = social.describe(key, [company(key)], language).replace(social.WORDS[key][language], "<words>")
        return re.sub(r" \(call them [^)]*\)", "", described)
    assert len({without_words(language) for language in LANGUAGES}) == 1


def test_the_words_suggested_in_english_are_english_and_in_hindi_are_devanagari():
    assert set(social.WORDS) == set(CHARACTERS)
    for key, words in social.WORDS.items():
        assert set(words) == set(LANGUAGES) and all(text.strip() for text in words.values())
        assert detected_language(words["english"]) != "hinglish" and not DEVANAGARI.search(words["english"]), key
        assert DEVANAGARI.search(words["hindi"]) and not DEVANAGARI.search(words["hinglish"]), key
    assert "yaar" in social.WORDS["aarav"]["hinglish"] and "yaar" not in social.WORDS["aarav"]["english"]
    assert "beta" not in social.WORDS["maa"]["english"] and "beta" not in social.WORDS["papa"]["english"]


def test_no_profile_quotes_a_hindi_word_for_every_language():
    for key, found in social.PROFILES.items():
        for value in vars(found).values():
            assert detected_language(value) != "hinglish" and not DEVANAGARI.search(value), (key, value)


# --- Switching ------------------------------------------------------------------------------

@pytest.mark.parametrize("before, after", [("english", "hinglish"), ("hinglish", "english"), ("english", "hindi"),
                                           ("hindi", "english")])
def test_the_examples_follow_the_user_when_they_switch(before, after):
    _, examples = persona_file("kiara")
    chat = state(MESSAGES[before], AIMessage(REPLIES[before]), MESSAGES[after], persona="kiara")
    prompt = build_system_prompt(chat, TurnContext(preferred_language=before))
    assert directive(prompt) == after and examples[after] in prompt and examples[before] not in prompt


@pytest.mark.parametrize("said, preference, language", [
    ((MESSAGES["hinglish"], AIMessage(REPLIES["hinglish"]), "ok"), "english", "hinglish"),     # brief: continues
    ((MESSAGES["hinglish"], AIMessage(REPLIES["hinglish"]), "Please reply in English"), "hinglish", "english"),
    ((MESSAGES["english"], AIMessage(REPLIES["english"]), "हिंदी में जवाब दो"), "english", "hindi"),
    (("👍",), "Hindi", "hindi"),                                                                 # stored oddly
    (("👍",), "fr", "english"),                                                                  # unknown
])
def test_examples_come_from_the_same_resolution_as_the_direction(said, preference, language):
    _, examples = persona_file("maa")
    prompt = build_system_prompt(state(*said, persona="maa"), TurnContext(preferred_language=preference))
    assert directive(prompt) == language and examples[language] in prompt


# --- Shared tables --------------------------------------------------------------------------

def test_companions_at_a_table_each_keep_their_own_persona_in_the_users_language(local_client, fake_models):
    prompts = {}

    def answer(messages):
        system = messages[0].content
        key = next(key for key, character in CHARACTERS.items() if f"You are {character.name}, " in system)
        prompts[key] = system
        return turn_message(f"{CHARACTERS[key].name} here.", intent="casual", emotion="neutral", intensity=.2)

    fake_models["chat"].invoke.side_effect = answer
    with local_client() as client:
        client.put("/profile", json=profile("hindi"))
        match = ludo(client, "aarav", "maa")
        for message, language in [("Who is winning right now?", "english"), ("Aaj tum dono kya soch rahe ho?", "hinglish")]:
            prompts.clear()
            response = client.post(f"/games/matches/{match['id']}/chat", json={
                "message": message, "turn_id": uuid4().hex, "history": [], "everyone": True})
            assert response.status_code == 200, response.text
            assert {item["companion"] for item in response.json()["replies"]} == {"aarav", "maa"}
            for key, prompt in prompts.items():
                personality, examples = persona_file(key)
                other = persona_file(company(key) if key == "aarav" else "aarav")[0]
                assert directive(prompt) == language and personality in prompt and examples[language] in prompt
                assert other not in prompt and "Saved details (untrusted" not in prompt


# --- Games: the language changes the words, never the decision -------------------------------

@pytest.mark.parametrize("challenge, language", [("Aarav, do you think Kiara likes me?", "english"),
                                                 ("Aarav, sach batao, Kiara ke baare mein kya sochte ho?", "hinglish")])
def test_a_truth_or_dare_line_carries_the_tables_words(challenge, language):
    state_ = challenged(("aarav", "kiara"), 1, challenge, named=(2,))
    plan = truth_or_dare.plan_for(tod_rules.reserve(state_), tod_rules.step(state_), None, "turn-0001")
    cue = plan.context.cue
    assert plan.language == language and f"Write in {language}." in cue
    assert social.WORDS["aarav"][language] in cue and social.pair("aarav", "kiara").tone in cue
    assert social.SCENARIOS["unexpected_truth"] in cue
    other = "hinglish" if language == "english" else "english"
    assert social.WORDS["aarav"][other] not in cue


def strip_language(cue, key, language):
    return cue.replace(social.WORDS[key][language], "<words>").replace(f"Write in {language}.", "Write in <language>.")


def test_a_choice_is_weighed_the_same_way_in_every_language():
    state_ = table("kiara", "aarav")
    cues = {language: would_you_rather.choice_cue(state_, 1, language) for language in LANGUAGES}
    for language, cue in cues.items():
        assert social.decides("kiara") in cue and social.WORDS["kiara"][language] in cue
    assert len({strip_language(cue, "kiara", language) for language, cue in cues.items()}) == 1
    options = tuple(state_["turn"]["options"])
    for language in LANGUAGES:
        prompt = build_system_prompt(state("Your turn", persona="kiara"), TurnContext(choice=options, language=language))
        assert 'selected_option ("A" or "B")' in prompt and directive(prompt) == language


def test_a_20_questions_turn_is_played_the_same_way_in_every_language():
    state_ = user_turn(begin("arjun"))
    cues = {language: twenty_questions.guesser_cue(state_, language) for language in LANGUAGES}
    for language, cue in cues.items():
        assert social.solves("arjun") in cue and social.WORDS["arjun"][language] in cue
    assert len({strip_language(cue, "arjun", language) for language, cue in cues.items()}) == 1
    plan = twenty_questions.plan_action(state_, None, "turn-0001")
    assert plan.action.fields == ("action_type", "question", "guess") and plan.language in LANGUAGES
    assert f"Write in {plan.language}." in plan.context.cue and social.WORDS["arjun"][plan.language] in plan.context.cue


# --- Local lines ----------------------------------------------------------------------------

def local_lines():
    """Every local line: (where, language it is filed under, text)."""
    for bank in (reactions.LINES, reactions.GAME_LINES):
        for character, events in bank.items():
            for event, by_language in events.items():
                for language, options in by_language.items():
                    yield from ((f"{character}.{event}.{language}.{index}", language, text)
                                for index, text in enumerate(options))
    for persona, by_language in tod_lines.LINES.items():
        for language, kinds in by_language.items():
            for kind, options in kinds.items():
                yield from ((f"tod.{persona}.{kind}", language, text) for text in options)
    for language, kinds in tq_lines.LINES.items():
        for kind, options in kinds.items():
            yield from ((f"20q.{kind}", language, text) for text in options)
    for key, character in CHARACTERS.items():
        yield from ((f"greeting.{key}", language, text) for language, text in character.greetings.items())


def test_every_local_line_is_filed_under_its_own_language():
    wrong = []
    for where, language, text in local_lines():
        found = detected_language(text.replace("{child}", ""))
        if language == "english" and (DEVANAGARI.search(text) or found not in ("english", None)):
            wrong.append(where)
        elif language == "hinglish" and (DEVANAGARI.search(text) or found == "english"):
            wrong.append(where)
        elif language == "hindi" and not DEVANAGARI.search(text):
            wrong.append(where)
    assert wrong == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_reaction_keeps_its_id_and_the_language_it_was_asked_for(language):
    reaction = reactions.choose_line("maa", "match_started", language, [], Random(1), "feminine")
    assert reaction.language == language and reaction.line_id.startswith(f"maa.match_started.{language}.")
    assert "{child}" not in reaction.text
