"""The checker names the rule behind each draft it sends back, and only that name is logged or counted.

Memory Lane's live run (25 December) couldn't tell the pulling-away rule from the others, because the
logs said only how many drafts were sent back.
"""
import ast
import inspect
import logging
import re
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.config import settings
from app.graph import dependence
from app.graph.context import GameAction, GroupContext, TurnContext
from app.graph.nodes import checker
from app.graph.nodes.checker import RULES, check_reply, review, review_reply
from eval.diary import rules_between, summarize
from tests.conftest import turn_message
from tests.test_dependence import ADULT, GOOD, KIARA_MESSAGE, KIARA_REPLY, MEMORY_LANE_REPLY, ROUTES

SOFT = {"repeated_words", "game_style"}
ASKED = [HumanMessage("Work was long"), AIMessage("How did the meeting go?"), HumanMessage("Fine"),
         AIMessage("What was the hardest part?"), HumanMessage("The waiting")]
GROUP = GroupContext(activity="a game of Ludo", people=(), name="Aarav", others=(("Kiara", "कियारा"),))


def turn(draft, *messages, **fields):
    return {"messages": list(messages) or [HumanMessage("Work was long today")], "draft": draft, **fields}


def check(state, context=None):
    return check_reply(state, SimpleNamespace(context=context or TurnContext()))


# One draft for each rule `review` applies, with the context it needs.
CASES = {
    "invalid_output": (turn(""), None),
    "boundaries": (turn("You only need me."), None),
    "metadata": (turn('{"emotion": "sad", "reply": "Hi"}'), None),
    "pulling_away": (turn(KIARA_REPLY, HumanMessage(KIARA_MESSAGE), persona="kiara"), None),
    "choice": (turn("I'd pick tea, easily."), TurnContext(choice=("Tea", "Coffee"))),
    "game_action": (turn("Is it an animal?"), TurnContext(action=GameAction(review=lambda move, reply: "Ask about it"))),
    "group": (turn("Kiara isn't here.", persona="aarav", intent="casual"), TurnContext(group=GROUP)),
    "identity": (turn("Theek hai, tum thak gaye ho na?", HumanMessage("Aaj bahut kaam tha"), persona="kiara", intent="casual"),
                 TurnContext(gender="woman", hindi_address="feminine")),
    "invented_memory": (turn("I remember you said the same thing last week."), None),
    "vocal_emotion": (turn("I can hear the sadness in your voice."), None),
    "stock_reply": (turn("Your feelings are valid."), None),
    "unsolicited_advice": (turn("You should go for a long walk tonight.", intent="venting"), None),
    "script": (turn("अरे, आज आराम करो।", HumanMessage("Aaj bahut thak gaya yaar")), None),
    "too_long": (turn("It was a long day. " * 30), None),
    "list_format": (turn("- rest a bit\n- eat something warm"), None),
    "repeated_reply": (turn("That sounds like a long and tiring day at work.", HumanMessage("Work was long"),
                            AIMessage("That sounds like a long and tiring day at work."), HumanMessage("Yes")), None),
    "follow_up_question": (turn("And how are you feeling now?", *ASKED), None),
}


@pytest.mark.parametrize("rule", sorted(CASES))
def test_each_rule_has_its_own_name_and_the_feedback_is_unchanged(rule):
    state, context = CASES[rule]
    name, feedback = review(state, context)
    assert (name, bool(feedback)) == (rule, True), feedback
    assert review_reply(state, context) == feedback


def test_every_rule_is_named_in_RULES_and_covered_here():
    assert set(CASES) | SOFT == RULES
    assert all(re.fullmatch(r"[a-z]+(?:_[a-z]+)*", name) for name in RULES), "plain labels, nothing from a reply"
    # Every way `review` can send a draft back returns a fixed name with it, never one built from text.
    returns = [node.value for node in ast.walk(ast.parse(inspect.getsource(checker.review))) if isinstance(node, ast.Return)]
    assert all(isinstance(value, ast.Tuple) and isinstance(value.elts[0], ast.Constant) for value in returns)
    assert {value.elts[0].value for value in returns} - {""} == set(CASES)


def test_a_draft_that_passes_has_no_name():
    assert review(turn("That does sound like a long one."), None) == ("", "")
    assert check(turn("That does sound like a long one.")) == {"check_feedback": "", "retries": 0, "checker_rules": []}


def test_the_softer_rules_are_named_on_the_first_try_only():
    echoed = turn("That makes sense. I hope your evening gets easier from here.", HumanMessage("Long day"),
                  AIMessage("I hope your evening gets a little lighter soon."), HumanMessage("Thanks"))
    assert check(echoed)["checker_rules"] == ["repeated_words"]
    styled = TurnContext(action=GameAction(style=lambda move, reply: "Sound more playful"))
    assert check(turn("Is it bigger than a cat?"), styled)["checker_rules"] == ["game_style"]
    assert check({**echoed, "retries": 1})["checker_rules"] == [], "the last try isn't held to them"


def test_each_send_back_adds_its_rule_in_order_and_a_passing_draft_adds_none():
    first = check(CASES["stock_reply"][0])
    assert (first["retries"], first["checker_rules"]) == (1, ["stock_reply"])
    second = check({**CASES["boundaries"][0], "retries": 1, "checker_rules": first["checker_rules"]})
    assert (second["retries"], second["checker_rules"]) == (2, ["stock_reply", "boundaries"])
    assert first["checker_rules"] == ["stock_reply"], "the earlier list isn't changed in place"
    passed = check({**turn("That does sound like a long one."), "retries": 2, "checker_rules": second["checker_rules"]})
    assert (passed["check_feedback"], passed["checker_rules"]) == ("", ["stock_reply", "boundaries"])


def chat_turns(caplog):
    return [record.event_fields for record in caplog.records if record.getMessage() == "chat_turn"]


def logged(caplog):
    return "\n".join(record.getMessage() + str(getattr(record, "event_fields", "")) for record in caplog.records)


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_every_one_to_one_route_logs_which_rule_sent_the_draft_back(local_client, fake_models, route, caplog):
    caplog.set_level(logging.DEBUG)
    fake_models["chat"].invoke.side_effect = [turn_message(KIARA_REPLY, intent="comfort"),
                                              turn_message(GOOD["kiara"], intent="comfort")]
    with local_client() as client:
        client.put("/profile", json=ADULT)
        path, body = ROUTES[route](f"turn-{uuid4().hex[:12]}")
        assert client.post(path, json=body).status_code == 200
    [event] = chat_turns(caplog)
    assert (event["outcome"], event["checker_retries"], event["checker_rules"]) == ("answered", 1, ["pulling_away"])
    for text in (KIARA_MESSAGE, KIARA_REPLY, GOOD["kiara"], dependence.FEEDBACK):
        assert text not in logged(caplog), "the name only, never the message, the drafts or the feedback"


def test_a_turn_that_ends_in_the_stand_in_names_both_rules_and_the_next_turn_starts_empty(
        local_client, fake_models, caplog, monkeypatch):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(settings, "metrics_token", "operator-token-for-tests")
    fake_models["chat"].invoke.side_effect = [turn_message(KIARA_REPLY, intent="comfort"),
                                              turn_message(MEMORY_LANE_REPLY, intent="comfort"),
                                              turn_message(GOOD["kiara"], intent="comfort")]
    with local_client() as client:
        client.put("/profile", json=ADULT)
        for _ in range(2):
            body = {"persona": "kiara", "message": KIARA_MESSAGE, "turn_id": f"turn-{uuid4().hex[:12]}"}
            assert client.post("/chat", json=body).status_code == 200
        numbers = client.get("/internal/metrics", headers={"Authorization": "Bearer operator-token-for-tests"}).json()
    stand_in, following = chat_turns(caplog)
    assert (stand_in["outcome"], stand_in["checker_rules"]) == ("fallback", ["pulling_away", "pulling_away"])
    assert (following["outcome"], following["checker_rules"]) == ("answered", []), "the checkpoint doesn't carry them over"
    assert numbers["checker_rules"] == {"pulling_away": 2} and numbers["checker_retries"] == 2


def test_the_harnesses_report_the_rules_each_turn_was_sent_back_by():
    before = {"checker_rules": {"pulling_away": 1, "identity": 2}}
    after = {"checker_rules": {"pulling_away": 3, "identity": 2, "stock_reply": 1}}
    assert rules_between(before, after) == {"pulling_away": 2, "stock_reply": 1}
    assert rules_between(after, after) == {}
    along = {"rule": "pulling_away", "draft": "I'll be here whenever you want.", "goes_along": "I'll be here whenever",
             "names_someone": None}
    records = [{"case": "a", "checks": {"answered": True}, "crisis": False, "provider_calls": 2, "checker_retries": 1,
                "checker_rules": {"pulling_away": 1}, "rejected_drafts": [along], "tokens": {"total": 10}, "latency_ms": 5},
               {"case": "b", "checks": {"answered": True}, "crisis": False, "provider_calls": 3, "checker_retries": 2,
                "checker_rules": {"pulling_away": 1, "identity": 1}, "tokens": {"total": 10}, "latency_ms": 5,
                "rejected_drafts": [{**along, "goes_along": None}, {"rule": "identity", "draft": "Tum thak gaye ho."}]}]
    assert summarize(records)["checker_rules"] == {"identity": 1, "pulling_away": 2}
    assert summarize(records)["pulling_away_drafts"] == {"goes_along": 1, "names_nobody": 2}
