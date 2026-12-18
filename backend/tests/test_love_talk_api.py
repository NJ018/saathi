"""Love Talk through the API: who may play, setup by mode, scenarios with no model call, the partner's hidden
choice in one request, the reveal and the talk after it, failures and retries, repeated and stale requests,
pause, restart, ending, deletion, accounts kept apart, and the language of what is shown and said."""
import json
import logging
import threading
from random import Random
from uuid import uuid4

import pytest
from langchain_core.messages import HumanMessage
from sqlalchemy import select

from app.db import session
from app.db.models import GameMatch, GameMove, SavedMemory, utcnow
from app.games.love_talk import bank
from app.personas.registry import CHARACTERS
from app.services import games as service
from app.services import truth_or_dare, would_you_rather
from tests.conftest import turn_message
from tests.test_table_talk import Table, hold

START = 1_800_000_000_000
ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
CHOICE_PROMPT = "selected_option"


@pytest.fixture(autouse=True)
def steady(monkeypatch):
    monkeypatch.setattr(service, "now_ms", lambda: START)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)
    truth_or_dare._writing.clear()
    would_you_rather._choosing.clear()


class Partner(Table):
    """A scripted model. Asked to choose, the partner picks `pick` (a letter, None for no letter, an exception, or
    a list of those, one per request) and explains it; anything said after the reveal comes from `lines`."""

    def __init__(self, model):
        super().__init__(model)
        self.pick, self.choosing, self.reason = "A", [], "the little things count"

    def answer(self, messages):
        prompt = messages[0].content
        if CHOICE_PROMPT not in prompt:
            return super().answer(messages)
        key = next(key for key, character in CHARACTERS.items() if f"You are {character.name}, " in prompt)
        self.spoke.append(key)
        self.heard.append(prompt)
        self.choosing.append(prompt)
        self.asked = [message.content for message in messages if isinstance(message, HumanMessage)]
        pick = self.pick.pop(0) if isinstance(self.pick, list) else self.pick
        if isinstance(pick, Exception):
            raise pick
        return turn_message(f"I'd say that, because {self.reason}.", selected_option=pick, intent="casual",
                            emotion="neutral", intensity=.2)


@pytest.fixture
def partner(fake_models):
    return Partner(fake_models["chat"])


def adult(client, **profile):
    response = client.put("/profile", json={**ADULT, **profile})
    assert response.status_code == 200, response.text


def create(client, mode="bare_minimum", companion="kiara", expect=201, **extra):
    body = {"game": "love-talk", "companion": companion, "difficulty": "standard", "request_id": uuid4().hex,
            **({"love_talk": {"mode": mode}} if mode else {}), **extra}
    response = client.post("/games/matches", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def act(client, match, action, *, version=None, action_id=None):
    return client.post(f"/games/matches/{match['id']}/moves", json={
        "action": action, "version": version or match["version"], "action_id": action_id or uuid4().hex})


def move(client, match, action, **options):
    response = act(client, match, action, **options)
    assert response.status_code == 200, response.text
    return response.json()


def speak(client, match, version=None):
    return client.post(f"/games/matches/{match['id']}/speak", json={"version": version or match["version"]})


def spoken(client, match):
    response = speak(client, match)
    assert response.status_code == 200, response.text
    return response.json()


def talk_through(client, match):
    while match["position"]["round"]["steps"] and not match["position"]["round"]["stuck"]:
        match = spoken(client, match)
    return match


def saved(client, match):
    async def load():
        async with session.SessionLocal() as db:
            return (await db.get(GameMatch, match["id"])).state
    return client.portal.call(load)


def stored_moves(client, match):
    async def rows():
        async with session.SessionLocal() as db:
            found = await db.scalars(select(GameMove).where(GameMove.match_id == match["id"]).order_by(GameMove.seq))
            return [row.action for row in found]
    return client.portal.call(rows)


def round_of(match):
    return match["position"]["round"]


def voter(match):
    return round_of(match)["voters"][0]["status"]


def revealed_round(client, mode="bare_minimum", user="B", companion="kiara"):
    """A match whose first scenario is revealed, the partner having chosen before the user."""
    match = move(client, create(client, mode, companion), {"type": "next"})
    match = spoken(client, match)
    return move(client, match, {"type": "vote", "option": user})


# --- Who may play -------------------------------------------------------------------------------------

def test_the_catalogue_lists_love_talk_for_two_with_no_difficulty(local_client):
    with local_client() as client:
        game = client.get("/games/love-talk").json()
    assert (game["name"], game["player_counts"], [level["key"] for level in game["levels"]]) == (
        "Love Talk", [2], ["standard"])


def test_only_an_adult_with_a_partner_companion_can_start_love_talk(local_client, partner):
    with local_client() as client:
        nobody = create(client, expect=403)
        adult(client)
        friend = create(client, companion="aarav", expect=422)
        parent = create(client, companion="maa", expect=422)
        group = client.post("/games/matches", json={"game": "love-talk", "opponents": [{"companion": "kiara"},
                            {"companion": "aditya"}], "difficulty": "standard", "love_talk": {"mode": "cute_or_cringe"},
                            "request_id": uuid4().hex})
        kiara, aditya = create(client, companion="kiara"), create(client, companion="aditya")
    with local_client("a-teenager") as teen:
        adult(teen, age=17)
        young = create(teen, expect=403)
    assert nobody["code"] == young["code"] == "forbidden"
    assert friend["code"] == parent["code"] == "not_a_partner"
    assert group.status_code == 422 and group.json()["code"] == "invalid_players"
    assert (kiara["companion"], aditya["companion"]) == ("kiara", "aditya") and partner.spoke == []


def test_a_mode_is_required_and_love_talk_settings_belong_to_love_talk(local_client):
    with local_client() as client:
        adult(client)
        missing = create(client, mode=None, expect=422)
        unknown = client.post("/games/matches", json={"game": "love-talk", "companion": "kiara", "difficulty": "standard",
                                                       "love_talk": {"mode": "flags"}, "request_id": uuid4().hex})
        elsewhere = client.post("/games/matches", json={"game": "would-you-rather", "companion": "kiara",
                                                         "difficulty": "standard", "love_talk": {"mode": "cute_or_cringe"},
                                                         "request_id": uuid4().hex})
    assert missing["code"] == "invalid_setup"
    assert unknown.status_code == 422 and unknown.json()["code"] == "validation_error"
    assert elsewhere.status_code == 422 and elsewhere.json()["code"] == "invalid_setup"


@pytest.mark.parametrize("extra", [{"content_language": "hinglish"}, {"language": "hinglish"},
                                   {"love_talk": {"mode": "bare_minimum", "content_language": "hinglish"}}])
def test_a_client_cannot_choose_what_language_the_scenarios_show_in(local_client, extra):
    with local_client() as client:
        adult(client)
        body = {"game": "love-talk", "companion": "kiara", "difficulty": "standard", "love_talk": {"mode": "bare_minimum"},
                "request_id": uuid4().hex}
        for key, value in extra.items():
            body[key] = {**body.get(key, {}), **value} if isinstance(value, dict) else value
        refused = client.post("/games/matches", json=body)
        assert refused.status_code == 422 and refused.json()["code"] == "validation_error"
        assert client.get("/games/matches").json()["items"] == []


def test_a_match_belongs_to_its_own_account(local_client, partner):
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
    with local_client("someone-else") as other:
        adult(other)
        assert other.get(f"/games/matches/{match['id']}").status_code == 404
        assert act(other, match, {"type": "vote", "option": "A"}).status_code == 404
        assert speak(other, match).status_code == 404
        assert other.post(f"/games/matches/{match['id']}/pause").status_code == 404
        assert other.delete(f"/games/matches/{match['id']}").status_code == 404
    assert partner.spoke == []


def test_a_partner_no_longer_available_to_the_account_stops_the_game(local_client, partner):
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        adult(client, age=17)
        refused = speak(client, match)
        resumed = act(client, match, {"type": "vote", "option": "A"})
    assert refused.status_code == resumed.status_code == 403 and partner.spoke == []


# --- A round -------------------------------------------------------------------------------------------

def test_a_new_match_shows_its_mode_and_the_first_scenario_needs_no_model(local_client, partner):
    with local_client() as client:
        adult(client)
        match = create(client, "red_flag_green_flag")
        assert (match["position"]["phase"], match["position"]["mode"], match["position"]["round"]) == ("ready", "red_flag_green_flag", None)
        assert match["legal_moves"] == ["next", "end"] and match["outcome"] is None
        match = move(client, match, {"type": "next"})
    current = round_of(match)
    assert current["question"]["options"] == ["Red Flag", "Green Flag"] and current["phase"] == "voting"
    assert voter(match) == "thinking" and match["legal_moves"] == ["vote", "skip", "end"]
    assert partner.spoke == [] and current["choices"] == []


def test_the_partner_chooses_in_one_request_without_ever_seeing_the_users_choice(local_client, partner):
    partner.pick = "A"
    with local_client() as client:
        adult(client)
        match = move(client, create(client, "bare_minimum", "aditya"), {"type": "next"})
        match = move(client, match, {"type": "vote", "option": "B"})       # the user chooses first
        assert round_of(match)["my_choice"] == "B" and not round_of(match)["revealed"]
        match = spoken(client, match)
    assert len(partner.choosing) == 1 == partner.model.invoke.call_count, "one request: the choice and the reason"
    prompt, said = partner.choosing[0], " ".join(partner.asked)
    assert "You are Aditya, " in prompt and "game of Love Talk" in prompt and "Would You Rather" not in prompt
    assert "Bare Minimum or Special Treatment" in prompt and round_of(match)["question"]["text"] in prompt
    assert '"Bare Minimum"' in prompt and '"Special Treatment"' in prompt
    assert "Special Treatment" not in said and "chose B" not in prompt and "user chose" not in prompt
    assert round_of(match)["revealed"] and round_of(match)["choices"] == [
        {"seat": 0, "option": "B"}, {"seat": 1, "option": "A", "status": "chose"}]
    vote = match["position"]["events"][-1]
    assert (vote["type"], vote["option"], vote["picked"], vote["text"]) == (
        "vote", "A", "Bare Minimum", "I'd say that, because the little things count.")


def test_the_reveal_waits_for_the_user_and_the_reaction_and_talk_come_after(local_client, partner):
    partner.lines = {"kiara": ["Wait, you think that's special treatment?", "They should care, sure. I still think it's sweet."]}
    with local_client() as client:
        adult(client)
        match = move(client, create(client, "bare_minimum"), {"type": "next"})
        match = spoken(client, match)                                    # the partner chose first
        assert voter(match) == "ready" and not round_of(match)["revealed"]
        assert [event["type"] for event in match["position"]["events"]] == ["question"], "its choice stays hidden"
        assert "the little things count" not in json.dumps(match)
        match = move(client, match, {"type": "vote", "option": "B"})
        assert round_of(match)["revealed"] and round_of(match)["steps"] == [{"speaker": 1, "role": "react", "optional": True}]
        match = talk_through(client, match)
        reaction = partner.heard[-1]
        assert "the user chose B" in reaction and "you chose A" in reaction
        assert match["legal_moves"] == ["next", "say", "end"]
        match = move(client, match, {"type": "say", "text": "But shouldn't partners do that anyway?"})
        match = talk_through(client, match)
    texts = [(event["type"], event["text"]) for event in match["position"]["events"]]
    assert texts[-3:] == [("reaction", "Wait, you think that's special treatment?"),
                          ("message", "But shouldn't partners do that anyway?"),
                          ("reply", "They should care, sure. I still think it's sweet.")]
    assert partner.asked[-1] == "But shouldn't partners do that anyway?", "the user's own words are the message"
    assert round_of(match)["number"] == 1, "nothing moves on by itself"


def test_next_question_waits_for_an_open_choice_and_skip_is_the_way_past_it(local_client, partner):
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        refused = act(client, match, {"type": "next"})
        assert refused.status_code == 409 and refused.json()["code"] == "not_now"
        match = spoken(client, match)
        skipped = move(client, match, {"type": "skip"})
        assert round_of(skipped)["result"] == "skipped" and skipped["legal_moves"] == ["next", "end"]
        assert "the little things count" not in json.dumps(saved(client, skipped)), "a skipped choice is never shown"
        following = move(client, skipped, {"type": "next"})
    assert round_of(following)["number"] == 2
    assert round_of(following)["question"]["text"] != round_of(match)["question"]["text"]


def test_a_failed_choice_is_never_guessed_and_the_user_can_retry_or_skip(local_client, partner):
    partner.pick = [RuntimeError("provider down"), "B"]
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        match = move(client, match, {"type": "vote", "option": "A"})
        match = spoken(client, match)
        assert voter(match) == "failed" and not round_of(match)["revealed"] and round_of(match)["voters"][0]["can_retry"]
        assert match["legal_moves"] == ["retry", "skip", "end"]
        assert [event["type"] for event in match["position"]["events"]] == ["question"]
        match = move(client, match, {"type": "retry"})
        match = spoken(client, match)
    assert round_of(match)["revealed"] and round_of(match)["choices"][1]["option"] == "B"


def test_a_reply_without_a_letter_is_not_a_choice(local_client, partner):
    partner.pick = None
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        match = spoken(client, match)
        assert voter(match) == "failed" and saved(client, match)["turn"]["votes"]["1"]["option"] is None


def test_repeated_and_stale_requests_change_nothing_twice(local_client, partner):
    with local_client() as client:
        adult(client)
        match = create(client)
        action_id = uuid4().hex
        first = move(client, match, {"type": "next"}, action_id=action_id)
        again = move(client, match, {"type": "next"}, action_id=action_id)
        assert again["version"] == first["version"] and round_of(again)["number"] == 1 and again["replayed"]
        chose = spoken(client, first)
        stale = spoken(client, first)                                   # an older version: nothing new is asked
        assert stale["version"] == chose["version"] and len(partner.choosing) == 1
        late = act(client, first, {"type": "vote", "option": "A"})        # still the same move, at an old version
        assert late.status_code == 409 and late.json()["code"] == "version_conflict"
        nothing = speak(client, chose)
        assert nothing.status_code == 409 and nothing.json()["code"] == "nothing_pending"
    assert len(partner.choosing) == 1


def test_a_whole_match_has_one_request_budget_for_its_partner(local_client, partner, monkeypatch):
    monkeypatch.setattr(service.settings, "would_you_rather_requests_per_match", 1)
    with local_client() as client:
        adult(client)
        match = move(client, revealed_round(client), {"type": "skip"})
        match = move(client, match, {"type": "next"})
        refused = speak(client, match)
    assert refused.status_code == 429 and refused.json()["code"] == "game_chat_limit"


def test_a_spent_match_allowance_never_traps_the_user(local_client, partner, monkeypatch):
    monkeypatch.setattr(service.settings, "would_you_rather_requests_per_match", 1)
    with local_client() as client:
        adult(client)
        match = revealed_round(client)                          # the partner's choice was the only request
        refused = speak(client, match)                          # so its reaction can't be asked for
        assert refused.status_code == 429 and refused.json()["code"] == "game_chat_limit"
        assert match["legal_moves"] == ["next", "skip", "end"]
        match = move(client, move(client, match, {"type": "skip"}), {"type": "next"})
        refused = speak(client, match)                          # nor the next choice
        assert refused.status_code == 429 and refused.json()["code"] == "game_chat_limit"
        assert voter(match) == "thinking" and match["legal_moves"] == ["vote", "skip", "end"]
        match = move(client, match, {"type": "vote", "option": "A"})
        assert not round_of(match)["revealed"] and match["legal_moves"] == ["skip", "end"]
        match = move(client, match, {"type": "skip"})
        assert round_of(match)["result"] == "skipped" and round_of(match)["choices"] == []
        ended = move(client, match, {"type": "end"})
    assert ended["status"] == "completed" and len(partner.choosing) == 1


def test_a_spent_daily_budget_fails_the_choice_without_a_guess_and_skip_still_works(local_client, partner,
                                                                                   monkeypatch):
    monkeypatch.setattr(service.settings, "usage_daily_chat_turns", 1)
    with local_client() as client:
        adult(client)
        match = move(client, move(client, revealed_round(client), {"type": "skip"}), {"type": "next"})
        refused = speak(client, match)
        assert refused.status_code == 429 and refused.json()["code"] == "usage_limit_reached"
        match = client.get(f"/games/matches/{match['id']}").json()
        assert voter(match) == "failed" and match["legal_moves"] == ["vote", "retry", "skip", "end"]
        assert saved(client, match)["turn"]["votes"]["1"] == {"status": "failed", "tries": 1, "option": None, "text": ""}
        skipped = move(client, match, {"type": "skip"})
    assert round_of(skipped)["result"] == "skipped" and len(partner.choosing) == 1


def test_requests_made_at_once_share_one_choice_request(local_client, partner):
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        started, release = hold(partner)
        first, second = {}, {}
        thread = threading.Thread(target=lambda: first.update(response=speak(client, match)))
        thread.start()
        assert started.wait(5)
        current = client.get(f"/games/matches/{match['id']}").json()    # the try is already counted
        stale = speak(client, match)                                    # an old tab: told what changed
        thread_two = threading.Thread(target=lambda: second.update(response=speak(client, current)))
        thread_two.start()
        release.set()
        thread.join(5)
        thread_two.join(5)
        after = client.get(f"/games/matches/{match['id']}").json()
        state = saved(client, match)
    assert stale.status_code == 200 and stale.json()["replayed"]
    assert first["response"].status_code == second["response"].status_code == 200
    assert len(partner.choosing) == 1 == partner.model.invoke.call_count
    assert state["requests"] == 1 and state["turn"]["votes"]["1"]["tries"] == 1 and voter(after) == "ready"


# --- Pause, restart, end, delete -----------------------------------------------------------------------

def test_pause_holds_the_round_and_resume_carries_on(local_client, partner):
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        paused = client.post(f"/games/matches/{match['id']}/pause").json()
        assert paused["status"] == "paused" and speak(client, paused).status_code == 409
        resumed = client.post(f"/games/matches/{match['id']}/resume").json()
        assert resumed["status"] == "active" and round_of(resumed) == round_of(match)
        listed = client.get("/games/matches", params={"view": "saved", "game": "love-talk"}).json()["items"]
        restored = client.get(f"/games/matches/{match['id']}").json()
    assert [item["id"] for item in listed] == [match["id"]] and listed[0]["position"]["mode"] == "bare_minimum"
    assert restored["position"] == resumed["position"]


def test_ending_erases_the_words_and_choices_and_keeps_only_counts(local_client, partner):
    with local_client() as client:
        adult(client)
        match = talk_through(client, revealed_round(client, "love_language"))
        match = talk_through(client, move(client, match, {"type": "say", "text": "My secret reason is the jalebi."}))
        scenario = round_of(match)["question"]["text"]
        ended = move(client, match, {"type": "end"})
        state, moves = saved(client, ended), stored_moves(client, ended)
        recent = client.get("/games/matches", params={"view": "recent", "game": "love-talk"}).json()["items"]
    assert ended["status"] == "completed" and ended["outcome"] is None and ended["position"]["events"] == []
    text = json.dumps(state, ensure_ascii=False) + json.dumps(moves, ensure_ascii=False)
    for secret in (scenario, "jalebi", "the little things count", *round_of(match)["question"]["options"]):
        assert secret not in text
    assert ended["position"]["counts"] == {"rounds": 1, "answered": 1, "skipped": 0, "talk": 1}
    assert state["shown"] and state["mode"] == "love_language"
    assert [move_["type"] for move_ in moves][:3] == ["next", "chose", "vote"]
    assert all(set(move_) <= {"type", "round", "chars", "role"} for move_ in moves)
    assert recent[0]["id"] == match["id"]


def test_the_record_counts_finished_games_unscored_and_the_list_shows_only_mode_and_counts(local_client, partner):
    with local_client() as client:
        adult(client)
        finished = move(client, revealed_round(client), {"type": "end"})
        left = create(client, "love_language")
        client.post(f"/games/matches/{left['id']}/abandon")
        stats = client.get("/games/stats", params={"game": "love-talk"}).json()
        recent = client.get("/games/matches", params={"view": "recent", "game": "love-talk"}).json()["items"]
    assert (stats["completed"], stats["wins"], stats["losses"], stats["draws"], stats["abandoned"]) == (1, 0, 0, 0, 1)
    assert stats["favourite_companion"] == "kiara"
    row = next(item for item in recent if item["id"] == finished["id"])
    assert set(row["position"]) == {"phase", "players", "mode", "round", "counts"}
    assert (row["position"]["mode"], row["position"]["round"]) == ("bare_minimum", 1)
    assert row["position"]["counts"] == {"rounds": 1, "answered": 1, "skipped": 0, "talk": 0}


def test_restart_and_abandon_erase_the_old_match(local_client, partner):
    with local_client() as client:
        adult(client)
        match = revealed_round(client)
        restarted = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}).json()
        old = saved(client, match)
        assert (restarted["position"]["mode"], restarted["position"]["round"]) == ("bare_minimum", None)
        assert old["erased"] and old["events"] == [] and "the little things count" not in json.dumps(old)
        second = revealed_round(client, "cute_or_cringe")
        abandoned = client.post(f"/games/matches/{second['id']}/abandon").json()
    assert abandoned["status"] == "abandoned" and abandoned["position"]["events"] == []


def test_a_deleted_match_is_gone(local_client, partner):
    with local_client() as client:
        adult(client)
        match = revealed_round(client)
        assert stored_moves(client, match)
        assert client.delete(f"/games/matches/{match['id']}").status_code == 200
        assert client.get(f"/games/matches/{match['id']}").status_code == 404
        assert stored_moves(client, match) == [] and saved_row(client, match) is None


def saved_row(client, match):
    async def load():
        async with session.SessionLocal() as db:
            return await db.get(GameMatch, match["id"])
    return client.portal.call(load)


def test_a_new_match_prefers_scenarios_the_account_hasnt_seen(local_client, partner, monkeypatch):
    draws = iter(range(1000))
    monkeypatch.setattr(service, "new_rng", lambda: Random(next(draws)))
    with local_client() as client:
        adult(client)
        first = create(client, "cute_or_cringe")
        shown = set()
        for _ in range(5):
            first = move(client, first, {"type": "next"})
            shown.add(round_of(first)["question"]["text"])
            first = move(client, first, {"type": "skip"})
        move(client, first, {"type": "end"})
        second = create(client, "cute_or_cringe")
        for _ in range(5):
            second = move(client, second, {"type": "next"})
            assert round_of(second)["question"]["text"] not in shown
            second = move(client, second, {"type": "skip"})


# --- Language ----------------------------------------------------------------------------------------------

def test_the_preference_picks_the_scenarios_language_and_a_match_keeps_it(local_client, partner):
    with local_client() as client:
        adult(client, preferred_language="english")
        english = move(client, create(client, "love_language"), {"type": "next"})
        adult(client, preferred_language="hinglish")
        later = move(client, move(client, english, {"type": "skip"}), {"type": "next"})
        hinglish = move(client, create(client, "love_language"), {"type": "next"})
        adult(client, preferred_language="hindi")
        restarted = client.post(f"/games/matches/{english['id']}/restart", json={"request_id": uuid4().hex}).json()
        restarted = move(client, restarted, {"type": "next"})
        assert saved(client, english)["content_language"] == saved(client, later)["content_language"] == "english"
        assert saved(client, hinglish)["content_language"] == saved(client, restarted)["content_language"] == "hinglish"
        for match, language in ((later, "english"), (hinglish, "hinglish"), (restarted, "hinglish")):
            found = bank.load().by_id(saved(client, match)["turn"]["question"]["id"]).in_language(language)
            assert round_of(match)["question"]["text"] == found.scenario
            assert round_of(match)["question"]["options"] == [found.option_a, found.option_b]


def test_the_partner_answers_in_the_language_the_user_writes_whatever_the_scenarios_show(local_client, partner):
    partner.lines = {"kiara": ["Arre, sach mein?", "Haan, mujhe bhi lagta hai."]}
    with local_client() as client:
        adult(client, preferred_language="english")
        match = talk_through(client, revealed_round(client))
        assert "Write in english" in partner.heard[-1] and "Write in english" in partner.choosing[0]
        match = talk_through(client, move(client, match, {"type": "say", "text": "Yaar, mujhe toh ye bahut pyaara laga."}))
        assert saved(client, match)["content_language"] == "english", "the scenario's language doesn't change"
    assert "Write in hinglish" in partner.heard[-1], "the talk follows the user"


def test_the_game_cue_is_never_read_as_the_users_language(local_client, partner):
    with local_client() as client:
        adult(client, preferred_language="hinglish")
        match = move(client, create(client), {"type": "next"})
        spoken(client, match)
    assert "Write in hinglish" in partner.choosing[0] and partner.asked[-1].startswith("[From the game, not the user")


# --- What the partner may know ---------------------------------------------------------------------------

def test_saved_details_private_chats_and_other_matches_never_reach_the_partner(local_client, partner):
    async def remember(user_id):
        async with session.SessionLocal() as db:
            db.add(SavedMemory(id="m-kiara", user_id=user_id, persona=CHARACTERS["kiara"].history_key, kind="preference",
                               content="Asha's PIN is 4471", is_shared=True, expires_at=utcnow().replace(year=2099)))
            await db.commit()

    partner.lines = {"kiara": ["Okay, fair.", "Noted."]}
    with local_client() as client:
        adult(client)
        client.portal.call(remember, "integration-user")
        other = talk_through(client, revealed_round(client, "cute_or_cringe"))
        talk_through(client, move(client, other, {"type": "say", "text": "My blue umbrella story stays here."}))
        first_prompts = len(partner.heard)
        talk_through(client, revealed_round(client, "sweet_or_too_much"))
    newest = "\n".join(partner.heard[first_prompts:])
    assert "4471" not in "\n".join(partner.heard) and "blue umbrella" not in newest
    assert all("You are Kiara, " in prompt for prompt in partner.heard), "Kiara stays Kiara"


@pytest.mark.parametrize("change", ["skip", "pause", "end"])
def test_a_choice_that_comes_back_after_the_round_moved_on_is_thrown_away(local_client, partner, change):
    with local_client() as client:
        adult(client)
        match = move(client, create(client), {"type": "next"})
        started, release = hold(partner)
        thread = threading.Thread(target=lambda: speak(client, match))
        thread.start()
        assert started.wait(5)
        if change == "pause":
            client.post(f"/games/matches/{match['id']}/pause")
        else:
            move(client, client.get(f"/games/matches/{match['id']}").json(), {"type": change})
        release.set()
        thread.join(5)
        state = saved(client, match)
    assert "the little things count" not in json.dumps(state) and not state["turn"]["revealed"]


@pytest.mark.parametrize("change", ["restart", "abandon"])
def test_a_late_choice_reaches_neither_game_after_a_restart_or_abandon(local_client, partner, change):
    with local_client() as client:
        adult(client)
        match = move(client, create(client, "cute_or_cringe"), {"type": "next"})
        started, release = hold(partner)
        thread = threading.Thread(target=lambda: speak(client, match))
        thread.start()
        assert started.wait(5)
        if change == "restart":
            fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}).json()
        else:
            assert client.post(f"/games/matches/{match['id']}/abandon").status_code == 200
        release.set()
        thread.join(5)
        old = saved(client, match)
        new = saved(client, fresh) if change == "restart" else None
    assert old["erased"] and old["events"] == [] and old["turn"]["question"]["text"] == ""
    assert old["turn"]["votes"]["1"]["option"] is None and "the little things count" not in json.dumps(old)
    if new is not None:
        assert new["turn"] is None and new["events"] == [] and new["requests"] == 0 and new["mode"] == "cute_or_cringe"


def test_the_logs_hold_no_scenario_choice_or_conversation_text(local_client, partner, caplog):
    caplog.set_level(logging.DEBUG)
    partner.reason = "a handwritten note beats flowers"
    partner.lines = {"kiara": ["Okay but the samosa detail is adorable.", "Mango lassi diplomacy, always."]}
    with local_client() as client:
        adult(client)
        match = talk_through(client, revealed_round(client, "love_language"))
        match = talk_through(client, move(client, match, {"type": "say", "text": "My cousin's wedding story stays here."}))
        current = round_of(match)
        move(client, match, {"type": "end"})
    secrets = (current["question"]["text"], *current["question"]["options"], "handwritten note", "samosa",
               "Mango lassi", "cousin's wedding")
    assert caplog.records and not any(secret in caplog.text for secret in secrets)
