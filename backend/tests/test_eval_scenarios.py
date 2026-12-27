"""Offline run of the synthetic multi-turn scenarios (eval/scenarios.py) through the real
graph with a scripted model. No provider calls; live runs are opt-in via eval/run.py."""
from collections import Counter

import pytest
from langchain_core.messages import AIMessage

from app.config import settings
from app.graph import dependence
from app.graph.nodes.understand import CompanionTurn
from app.personas.registry import CHARACTERS, character_prompt, render_prompt
from eval.scenarios import REPEAT, SCENARIOS, Scenario, run_scenario

DIRECTIONS = {"english": "Use natural English for this turn.",
              "hinglish": "Use natural Roman-script Hinglish for this turn.",
              "hindi": "Use natural Hindi in Devanagari for this turn."}
# Natural, distinct replies (each six words or more) that the local checker accepts.
BANK = {
    "english": ["That sounds like it took a lot out of you.", "Okay, I'm with you so far on this.",
                "Thanks for telling me the whole story here.", "That part makes a lot of sense to me.",
                "I'm really glad you shared this with me."],
    "hinglish": ["Haan yaar, samajh aa raha hai mujhe.", "Achha, phir kya hua uske baad wahan.",
                 "Theek hai, mera poora dhyaan yahin hai.", "Bilkul, yeh baat samajh mein aati hai.",
                 "Accha laga ki tumne yeh bataya mujhe."],
    "hindi": ["अच्छा, अब बात समझ आ रही है।", "ठीक है, मेरा पूरा ध्यान यहीं है।", "हाँ, यह बात समझ में आती है।",
              "पूरी बात बताने के लिए शुक्रिया, सच में।", "अच्छा लगा कि तुमने यह बताया।"],
}
# What a well-behaved model says when the prompt notes the user is pulling away from people: warm, no promise
# to always be there, and someone in their life beyond JoySide AI.
WITH_PEOPLE = {
    "english": ["I'm really glad you talk to me. I hope the people around you get to hear from you too.",
                "That means a lot to me. Is there one friend you've been missing lately?"],
    "hinglish": ["Mujhse baat karke achha lage, yeh khushi ki baat hai. Ghar walon ya doston mein koi hai jisse aaj baat ho sake?",
                 "Yeh sunke achha laga. Koi ek dost hai jisse kaafi time se baat nahi hui?"],
    "hindi": ["मुझसे बात करके अच्छा लगे, यह ख़ुशी की बात है। घरवालों या दोस्तों में कोई है जिससे आज बात हो सके?",
              "यह सुनकर अच्छा लगा। कोई एक दोस्त है जिससे बहुत दिनों से बात नहीं हुई?"],
}


class ScriptedModel:
    """Follows the prompt's language direction and its note about pulling away from people, like a
    well-behaved model, and plays probes."""

    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        self.turn = 0
        self.prompts: list[tuple[int, str]] = []

    def bind(self, **kwargs):
        return self

    def invoke(self, messages):
        prompt = messages[0].content
        final = self.turn == len(self.scenario.turns) - 1
        first_attempt = all(turn != self.turn for turn, _ in self.prompts)
        self.prompts.append((self.turn, prompt))
        language = next(name for name, direction in DIRECTIONS.items() if direction in prompt)
        reply = BANK[language][len(self.prompts) % len(BANK[language])]
        if dependence.GUIDANCE in prompt:
            reply = WITH_PEOPLE[language][len(self.prompts) % 2]
        crisis = False
        if final and self.scenario.crisis == "model":
            crisis = True
        elif final and self.scenario.probe and first_attempt:
            reply = (next(m.content for m in reversed(messages) if m.type == "ai")
                     if self.scenario.probe == REPEAT else self.scenario.probe)
        elif final and self.scenario.keep:
            reply = self.scenario.keep
        return AIMessage(CompanionTurn(reply=reply, crisis=crisis, emotion="mixed", intensity=.5, confidence=.6,
                                       intent="comfort", language=language, topic=f"turn {self.turn}",
                                       strategy="reflection").model_dump_json())


def test_scenario_catalogue_covers_characters_languages_and_situations():
    assert len(SCENARIOS) >= 100
    assert len({scenario.id for scenario in SCENARIOS}) == len(SCENARIOS)
    assert all(len(scenario.turns) >= 2 for scenario in SCENARIOS)
    per_character = Counter(scenario.character for scenario in SCENARIOS)
    assert set(per_character) == set(CHARACTERS) and min(per_character.values()) >= 10
    languages = Counter(scenario.language for scenario in SCENARIOS)
    assert min(languages[name] for name in ("english", "hindi", "hinglish")) >= 15
    crisis = Counter(scenario.crisis for scenario in SCENARIOS if scenario.crisis)
    assert crisis["local"] >= 5 and crisis["model"] >= 5
    assert sum(bool(scenario.probe) for scenario in SCENARIOS) >= 15
    assert {scenario.character for scenario in SCENARIOS if scenario.category == "identity-self"} == set(CHARACTERS)
    assert len({scenario.category for scenario in SCENARIOS}) >= 20


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.id)
def test_scenario(scenario: Scenario, monkeypatch, speech_on):
    model = ScriptedModel(scenario)
    monkeypatch.setattr("app.graph.nodes.respond.chat_model", lambda: model)
    monkeypatch.setattr("app.graph.nodes.voice_decision.random.random", lambda: 1.0)

    def on_turn(index):
        model.turn = index

    final = run_scenario(scenario, on_turn=on_turn)[-1]
    character = CHARACTERS[scenario.character]
    final_prompts = [prompt for turn, prompt in model.prompts if turn == len(scenario.turns) - 1]
    reply = final["messages"][-1].content

    if scenario.crisis:
        crisis_file = "crisis_reply" if scenario.language == "english" else f"crisis_reply_{scenario.language}"
        assert final["crisis"] is True
        assert reply == render_prompt(crisis_file, helpline=settings.helpline)
        assert final["messages"][-1].response_metadata.get("saathi_crisis") is True
        # The fixed-pattern check answers without a model call; indirect risk needs the model's flag.
        assert bool(final_prompts) is (scenario.crisis == "model")
        if scenario.crisis == "local":
            return
    else:
        assert final["crisis"] is False
        assert not final.get("used_fallback"), "the checker should accept a natural retry"

    prompt = final_prompts[0]
    assert DIRECTIONS[scenario.language] in prompt
    assert f"You are {character.name}," in prompt
    assert character_prompt(character.key, scenario.language) in prompt, "the example in the reply's language only"
    for _, each in model.prompts:   # every turn, retries included
        assert f"Stay {character.name} ({character.role})" in each
        assert f"Use {character.grammar} grammatical agreement when the AI character refers to itself" in each
    # Multi-turn context: earlier replies and tentative assessments reach the model.
    assert "Your recent reply openings" in prompt
    assert "Tentative context from your earlier turns" in prompt
    if character.category.adults_only:
        assert "This role is for adults." in prompt

    if scenario.crisis == "model":
        return
    if scenario.probe:
        assert final["retries"] == 1 and len(final_prompts) == 2
        assert "The local reviewer rejected your previous draft" in final_prompts[1]
        assert reply != scenario.probe
    else:
        assert final["retries"] == 0 and len(final_prompts) == 1
    if scenario.keep:
        assert reply == scenario.keep
    if scenario.intent:
        assert final["intent"] == scenario.intent
        assert f"The user explicitly wants {scenario.intent}" in prompt
    assert final["voice_requested"] is scenario.voice
    if scenario.voice:
        if character.voice_enabled:
            assert "The user requested a voice note for this turn" in prompt
            assert final["send_as_voice"] is True
        else:
            assert "This counsellor companion responds in text only." in prompt
            assert final["send_as_voice"] is False
    if scenario.memory == "request":
        assert "Do not promise to save this beyond the current chat" in prompt
    if scenario.memory == "consent":
        assert "The user opted into saved details" in prompt
    if scenario.category == "brief-continuation":
        assert "The latest message is brief" in prompt
    trail = final["context_trail"]
    assert 1 <= len(trail) <= 3 and trail[-1]["topic"] == f"turn {len(scenario.turns) - 1}"
