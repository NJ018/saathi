"""Quiz Battle through the API: setup, secrecy, the server's clock, retries, pausing, table talk,
question history across matches, two tabs at once, results and privacy."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from random import Random
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db import session
from app.db.models import GameMatch, GameMove
from app.games.quiz import engine as quiz_engine
from app.games.quiz.bank import CATEGORIES, load
from app.repositories import games as repository
from app.services import games as service

START = 1_800_000_000_000
ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, ms):
        self.now += ms


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(service, "now_ms", clock)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)
    return clock


def create(client, *companions, category=None, length=None, expect=201, **extra):
    body = {"game": "quiz-battle", "opponents": [{"companion": key} for key in companions or ("aarav",)],
            "difficulty": "standard", "request_id": uuid4().hex, **extra}
    if category or length:
        body["quiz"] = {key: value for key, value in (("category", category), ("length", length)) if value}
    response = client.post("/games/matches", json=body)
    assert response.status_code == expect, response.text
    return response.json()


def act(client, match, action, *, version=None, action_id=None):
    return client.post(f"/games/matches/{match['id']}/moves", json={
        "action": action, "version": version or match["version"], "action_id": action_id or uuid4().hex})


def next_question(client, match, **options):
    return act(client, match, {"type": "next"}, **options)


def answer(client, match, option, **options):
    return act(client, match, {"type": "answer", "option": option}, **options)


def advance(client, match, version=None):
    return client.post(f"/games/matches/{match['id']}/companion-move", json={"version": version or match["version"]})


def read(client, match):
    return client.get(f"/games/matches/{match['id']}").json()


def saved(client, match):
    async def load_state():
        async with session.SessionLocal() as db:
            return (await db.get(GameMatch, match["id"])).state

    return client.portal.call(load_state)


def arrange(client, match, change):
    """Edit the saved state directly, then read the match back."""
    async def save():
        async with session.SessionLocal() as db:
            row = await db.get(GameMatch, match["id"])
            state = json.loads(json.dumps(row.state))
            change(state)
            row.state = state
            await db.commit()

    client.portal.call(save)
    return read(client, match)


def stored(client, match):
    async def rows():
        async with session.SessionLocal() as db:
            found = await db.scalars(select(GameMove).where(GameMove.match_id == match["id"]).order_by(GameMove.seq))
            return [(row.seat, row.action) for row in found]

    return client.portal.call(rows)


def right_letter(client, match):
    state = saved(client, match)
    return state["questions"][state["index"]]["answer"]


def wrong_letter(client, match):
    state = saved(client, match)
    item = state["questions"][state["index"]]
    return next(option["id"] for option in item["options"] if option["id"] != item["answer"])


def asked(client, match, shown_only=False):
    return [item["id"] for item in saved(client, match)["questions"] if not shown_only or item["shown_at"]]


def keys(value):
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in keys(item)}
    if isinstance(value, list):
        return {key for item in value for key in keys(item)}
    return set()


def play_question(client, clock, match, correct=True):
    """Open a question, answer it and wait for it to close, as a client would."""
    match = next_question(client, match).json()
    clock.advance(4000)
    letter = right_letter(client, match) if correct else wrong_letter(client, match)
    response = answer(client, match, letter)
    assert response.status_code == 200, response.text
    match = response.json()
    while match["position"]["phase"] == "question":
        clock.advance(match["position"]["refresh_in_ms"] or 100)
        match = advance(client, match).json()
    return match


def finish(client, clock, match, correct=True):
    while match["status"] == "active":
        match = play_question(client, clock, match, correct)
        clock.advance(3000)
    return match


# --- Catalogue and setup ----------------------------------------------------------------------

def test_the_catalogue_lists_quiz_battle_without_difficulty_choices(local_client):
    with local_client() as client:
        game = client.get("/games/quiz-battle").json()
    assert (game["name"], game["player_counts"], game["default_level"], game["colours"]) == (
        "Quiz Battle", [2, 3, 4], "standard", [])
    assert [level["key"] for level in game["levels"]] == ["standard"]


def test_a_new_quiz_is_ten_surprise_me_questions_waiting_to_start(local_client):
    with local_client() as client:
        match = create(client, "aarav", "maa")
        state = saved(client, match)
    position = match["position"]
    assert (position["category"], position["category_name"], position["length"]) == ("mixed", "Surprise Me", 10)
    assert (position["phase"], position["number"], position["question"]) == ("ready", 0, None)
    assert [seat["points"] for seat in position["seats"]] == [0, 0, 0]
    assert [item["marker"] for item in match["participants"]] == ["lilac", "peach", "sage"]
    assert match["legal_moves"] == [{"type": "next"}] and match["turn"] == "human"
    assert match["reaction"]["event"] == "match_started" and match["difficulty"] == "standard"
    assert len(state["questions"]) == 10 and len({item["category"] for item in state["questions"]}) == 5


@pytest.mark.parametrize("category, length", [("brain-teasers", 5), ("nostalgia", 20), ("movie-clue", 10)])
def test_category_and_length_are_chosen_at_setup(local_client, category, length):
    with local_client() as client:
        match = create(client, category=category, length=length)
        state = saved(client, match)
    assert (match["position"]["category"], match["position"]["length"]) == (category, length)
    assert {item["category"] for item in state["questions"]} == {category}


@pytest.mark.parametrize("extra, status, code", [
    ({"quiz": {"category": "sports"}}, 422, "validation_error"),
    ({"quiz": {"length": 7}}, 422, "validation_error"),
    ({"quiz": {"length": 10, "seed": 4}}, 422, "validation_error"),
    ({"difficulty": "hard"}, 422, "invalid_difficulty"),
    ({"opponents": [{"companion": key} for key in ("aarav", "maa", "papa", "kabir")]}, 422, "validation_error"),
    ({"opponents": [{"companion": "aarav"}, {"companion": "aarav"}]}, 422, "duplicate_companion"),
])
def test_invalid_setups_are_refused(local_client, extra, status, code):
    with local_client() as client:
        refused = create(client, expect=status, **extra)
    assert refused["code"] == code


def test_quiz_settings_are_refused_for_other_games(local_client):
    with local_client() as client:
        response = client.post("/games/matches", json={"game": "ludo", "companion": "aarav", "difficulty": "medium",
                                                       "quiz": {"category": "movie"}, "request_id": uuid4().hex})
    assert response.status_code == 422 and response.json()["code"] == "invalid_setup"


def test_partner_companions_follow_the_adult_rule(local_client):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "age": 16})
        refused = create(client, "aarav", "kiara", expect=403)
    assert refused["code"] == "forbidden"


# --- Secrecy and the server's clock -------------------------------------------------------------

def test_an_open_question_never_reveals_its_answer(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client, "aarav", "maa")).json()
        clock.advance(3000)
        mine = answer(client, match, "a").json()
        listed = client.get("/games/matches?view=saved").json()
    for response in (match, mine):
        position = response["position"]
        assert position["phase"] == "question" and position["reveal"] is None and position["review"] is None
        assert not keys(position) & {"answer", "answers", "plans", "option"}
        assert set(position["question"]) == {"category", "category_name", "text", "options", "seconds"}
        assert all(move["seat"] == 0 for move in response["moves"]), "companions' answers are stored at the close"
    assert mine["position"]["my_answer"] == "a" and mine["legal_moves"] == []
    assert set(listed["items"][0]["position"]) == {"category", "category_name", "length", "number", "phase", "points"}


def test_the_question_closes_on_the_servers_clock(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        seconds = match["position"]["question"]["seconds"]
        assert match["position"]["deadline_in_ms"] == seconds * 1000
        clock.advance(seconds * 1000)
        early = advance(client, match).json()
        clock.advance(1000)
        closed = advance(client, early).json()
    assert early["position"]["phase"] == "question" and early["replayed"] and early["version"] == match["version"]
    assert closed["position"]["phase"] == "reveal" and closed["version"] == match["version"] + 1
    mine = closed["position"]["reveal"]["answers"][0]
    assert (mine["option"], mine["correct"], closed["position"]["seats"][0]["missed"]) == (None, False, 1)


def test_a_right_answer_scores_once_the_question_closes(local_client, clock):
    with local_client() as client:
        match = play_question(client, clock, create(client), correct=True)
        moves = stored(client, match)
    reveal = match["position"]["reveal"]
    assert reveal["answers"][0] == {"seat": 0, "option": reveal["answer"], "correct": True, "points": 100, "ms": 4000}
    assert match["position"]["seats"][0]["points"] == 100 and match["legal_moves"] == [{"type": "next"}]
    assert [seat for seat, _ in moves] == [0, 0, 1] and moves[2][1]["type"] == "answer"


def test_an_answer_in_the_last_second_counts_and_a_later_one_is_refused(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        clock.advance(match["position"]["deadline_in_ms"] + 500)
        late = answer(client, match, right_letter(client, match))
        other = next_question(client, create(client)).json()
        clock.advance(other["position"]["deadline_in_ms"] + 1500)
        too_late = answer(client, other, right_letter(client, other))
        after = read(client, other)
    assert late.status_code == 200 and late.json()["position"]["phase"] == "reveal"
    assert late.json()["position"]["reveal"]["answers"][0]["correct"]
    assert too_late.status_code == 409 and too_late.json()["code"] == "question_closed"
    assert too_late.json()["match"]["position"]["phase"] == "reveal", "the close is saved and shown"
    assert after["position"]["seats"][0]["missed"] == 1


def test_a_retried_answer_is_applied_once(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client, "aarav", "maa")).json()
        clock.advance(2000)
        first = answer(client, match, "b", action_id="tap-once")
        again = answer(client, match, "b", action_id="tap-once")
        changed = answer(client, first.json(), "c")
        moves = stored(client, match)
    assert first.status_code == again.status_code == 200 and again.json()["replayed"]
    assert changed.status_code == 409 and changed.json()["code"] == "already_answered"
    assert [action["type"] for seat, action in moves if seat == 0] == ["next", "answer"]


def test_a_retried_next_does_not_skip_a_question(local_client):
    with local_client() as client:
        match = create(client)
        first = next_question(client, match, action_id="next-once").json()
        again = next_question(client, match, action_id="next-once").json()
    assert first["position"]["number"] == again["position"]["number"] == 1 and again["replayed"]


def test_next_is_refused_while_a_question_is_open(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        early = next_question(client, match)
        clock.advance(match["position"]["deadline_in_ms"] + 1000)
        expired = next_question(client, read(client, match))
    assert early.status_code == 409 and early.json()["code"] == "question_open"
    assert early.json()["match"]["position"]["phase"] == "question"
    assert expired.status_code == 409 and expired.json()["match"]["position"]["phase"] == "reveal"


@pytest.mark.parametrize("action", [
    {"type": "answer", "option": "a", "correct": True}, {"type": "answer", "option": "e"},
    {"type": "answer", "option": "Mars"}, {"type": "next", "question": 4}, {"type": "answer"},
    {"type": "score", "points": 500}])
def test_clients_send_only_a_letter_or_next(local_client, action):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        refused = act(client, match, action)
        after = read(client, match)
    assert refused.status_code == 422 and after["version"] == match["version"]


def test_moves_from_other_games_are_refused(local_client):
    with local_client() as client:
        match = create(client)
        refused = act(client, match, {"type": "roll"})
    assert refused.status_code == 422 and refused.json()["code"] == "invalid_move"


def test_a_stale_version_is_refused(local_client):
    with local_client() as client:
        match = create(client)
        next_question(client, match)
        stale = next_question(client, match)
    assert stale.status_code == 409 and stale.json()["code"] == "version_conflict"


def test_a_two_choice_question_accepts_only_two_letters(local_client):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        match = arrange(client, match, lambda state: state["questions"][0].update(
            options=[{"id": "a", "text": "True"}, {"id": "b", "text": "False"}], answer="a"))
        refused = answer(client, match, "c")
    assert refused.status_code == 409 and refused.json()["code"] == "invalid_option"


# --- Pausing, restarts and table talk ---------------------------------------------------------

def test_pausing_waits_until_the_question_closes(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        refused = client.post(f"/games/matches/{match['id']}/pause")
        clock.advance(match["position"]["deadline_in_ms"] + 1000)
        match = advance(client, match).json()
        paused = client.post(f"/games/matches/{match['id']}/pause").json()
        blocked = next_question(client, paused)
        resumed = client.post(f"/games/matches/{match['id']}/resume").json()
        going = next_question(client, resumed)
    assert refused.status_code == 409 and refused.json()["code"] == "question_open"
    assert paused["status"] == "paused" and blocked.json()["code"] == "match_paused"
    assert going.status_code == 200 and going.json()["position"]["number"] == 2


def test_a_quiz_survives_a_backend_restart(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client)).json()
    clock.advance(5000)
    with local_client() as client:
        again = read(client, match)
    assert again["position"]["question"] == match["position"]["question"]
    assert again["position"]["deadline_in_ms"] == match["position"]["deadline_in_ms"] - 5000


def test_table_talk_waits_for_the_question_to_close(local_client, clock, fake_models):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        path = f"/games/matches/{match['id']}/chat"
        refused = client.post(path, json={"message": "Is it B?", "turn_id": "quiz-chat-1"})
        calls = fake_models["chat"].invoke.call_count
        clock.advance(match["position"]["deadline_in_ms"] + 1000)
        match = advance(client, match).json()
        allowed = client.post(path, json={"message": "Which was right?", "turn_id": "quiz-chat-2"})
        prompt = str(fake_models["chat"].invoke.call_args)
        after = read(client, match)
    assert refused.status_code == 409 and refused.json()["code"] == "question_open" and calls == 0
    assert allowed.status_code == 200
    reveal = match["position"]["reveal"]
    answer_text = next(option["text"] for option in match["position"]["question"]["options"]
                       if option["id"] == reveal["answer"])
    right = "you" if reveal["answers"][1]["correct"] else "nobody"    # the user ran out of time
    assert "Game: Quiz Battle with the user. You are Aarav." in prompt
    assert f'The answer was "{answer_text}". Right: {right}.' in prompt
    assert after["chat"]["remaining"] == match["chat"]["remaining"] - 1


def test_the_chat_context_never_names_the_open_questions_answer(local_client, clock):
    with local_client() as client:
        match = play_question(client, clock, create(client, length=5))
        match = next_question(client, match).json()
        state = saved(client, match)
        record = client.portal.call(lambda: _load(match))
    context = service.game_context(record, service.CHARACTERS["aarav"])

    def answer_text(item):
        return next(option["text"] for option in item["options"] if option["id"] == item["answer"])

    previous, current = state["questions"][0], state["questions"][state["index"]]
    assert "Question 2 is open" in context and current["text"] not in context
    assert f'The answer was "{answer_text(previous)}"' in context, "the closed question can be talked about"
    assert answer_text(current) == answer_text(previous) or f'"{answer_text(current)}"' not in context


async def _load(match):
    async with session.SessionLocal() as db:
        return await service.load(db, "integration-user", match["id"])


def test_gameplay_makes_no_model_calls(local_client, clock, fake_models):
    with local_client() as client:
        finish(client, clock, create(client, "aarav", "maa", length=5))
    assert fake_models["chat"].invoke.call_count == 0 and fake_models["guard"].invoke.call_count == 0


# --- Results ------------------------------------------------------------------------------------

def test_a_whole_quiz_finishes_with_a_result_a_review_and_statistics(local_client, clock):
    with local_client() as client:
        match = finish(client, clock, create(client, "aarav", "maa", "papa", length=5), correct=True)
        stats = client.get("/games/stats?game=quiz-battle").json()
        recent = client.get("/games/matches?view=recent").json()
    position = match["position"]
    assert match["status"] == "completed" and position["phase"] == "over"
    assert position["seats"][0]["points"] == 500 and position["seats"][0]["right"] == 5
    assert match["outcome"] in ("win", "draw") and match["reaction"]["event"] in ("human_won", "draw")
    assert [row["number"] for row in position["review"]] == [1, 2, 3, 4, 5]
    assert all(row["answers"][0]["correct"] for row in position["review"])
    assert (stats["completed"], stats["wins"] + stats["draws"]) == (1, 1)
    assert recent["items"][0]["position"]["points"][0] == 500


def test_two_companions_sharing_first_place_beat_the_user(local_client, clock):
    with local_client() as client:
        match = create(client, "aarav", "maa", length=5)
        match = arrange(client, match, lambda state: state.update(index=3, phase="reveal", scores=[
            {**score, "points": points, "right": points // 100}
            for score, points in zip(state["scores"], (0, 200, 200))]))
        match = next_question(client, match).json()
        state = saved(client, match)
        wrong = next(option["id"] for option in state["questions"][4]["options"]
                     if option["id"] != state["questions"][4]["answer"])
        match = arrange(client, match, lambda state: state["questions"][4].update(plans=[
            None, {"option": wrong, "at": START + 2000}, {"option": wrong, "at": START + 2500}]))
        clock.advance(3000)
        match = answer(client, match, wrong).json()
    assert match["status"] == "completed" and match["outcome"] == "loss" and match["winner"] is None
    assert [seat["rank"] for seat in match["position"]["seats"]] == [3, 1, 1]
    assert match["reaction"]["event"] == "companion_won"


def test_abandoning_is_not_a_loss(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client)).json()
        ended = client.post(f"/games/matches/{match['id']}/abandon").json()
        stats = client.get("/games/stats?game=quiz-battle").json()
    assert ended["status"] == "abandoned" and (stats["abandoned"], stats["losses"]) == (1, 0)
    assert ended["position"]["deadline_in_ms"] is None


# --- Question history across matches ------------------------------------------------------------

@pytest.fixture
def tiny_bank(tmp_path, monkeypatch):
    """Six questions in each category, so running out is quick to reach."""
    for category in CATEGORIES:
        rows = [{"question": f"Tiny {category} question {number}?", "category": category,
                 "answer": f"{category} {number}", "choices": [f"{category} {number}", "one", "two", "three"]}
                for number in range(6)]
        (tmp_path / f"{category}.json").write_text(json.dumps(rows), encoding="utf-8")
    bank = load(tmp_path, tmp_path / "review.json")
    monkeypatch.setattr(quiz_engine, "default_bank", lambda: bank)
    return bank


def test_the_next_quiz_avoids_questions_already_shown(local_client, clock):
    with local_client() as client:
        first = finish(client, clock, create(client, category="movie", length=10))
        second = create(client, category="movie", length=10)
        shown, picked = asked(client, first, shown_only=True), asked(client, second)
    assert len(shown) == 10 and not set(shown) & set(picked)


def test_history_follows_the_account_to_another_device(local_client, clock):
    with local_client() as phone:
        first = finish(phone, clock, create(phone, category="nostalgia", length=10))
        shown = asked(phone, first, shown_only=True)
    with local_client() as laptop:
        picked = asked(laptop, create(laptop, category="nostalgia", length=20))
    assert not set(shown) & set(picked)


def test_a_saved_quiz_holds_its_questions_until_it_ends(local_client, clock, tiny_bank):
    with local_client() as client:
        saved_match = create(client, category="movie", length=5)
        refused = create(client, category="movie", length=5, expect=409)
        client.post(f"/games/matches/{saved_match['id']}/abandon")
        freed = create(client, category="movie", length=5)
        held, picked = asked(client, saved_match), asked(client, freed)
    assert refused["code"] == "not_enough_questions" and "Only 1" in refused["detail"]
    assert len(set(held) & set(picked)) >= 4


def test_questions_shown_before_abandoning_count_as_seen(local_client, clock, tiny_bank):
    with local_client() as client:
        match = play_question(client, clock, create(client, category="movie", length=5))
        match = play_question(client, clock, match)
        client.post(f"/games/matches/{match['id']}/abandon")
        shown = asked(client, match, shown_only=True)
        later = asked(client, create(client, category="movie", length=5))
    unseen = {question.id for question in tiny_bank.questions if question.category == "movie"} - set(shown)
    assert len(shown) == 2 and unseen <= set(later) and len(set(later) & set(shown)) == 1


def test_another_accounts_history_is_its_own(local_client, clock, tiny_bank):
    with local_client("first-account") as client:
        mine = asked(client, create(client, category="movie", length=5))
    with local_client("second-account") as client:
        theirs = asked(client, create(client, category="movie", length=5))
    assert len(set(mine) & set(theirs)) >= 4, "the first account's saved quiz holds nothing for anyone else"


def test_play_again_keeps_the_setup_and_frees_the_unshown_questions(local_client, clock, tiny_bank):
    with local_client() as client:
        match = play_question(client, clock, create(client, "aarav", "maa", category="nostalgia", length=5))
        again = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex})
        old = read(client, match)
        shown, picked = asked(client, match, shown_only=True), asked(client, again.json())
    fresh = again.json()
    assert again.status_code == 201 and old["status"] == "abandoned"
    assert (fresh["position"]["category"], fresh["position"]["length"]) == ("nostalgia", 5)
    assert [item["companion"] for item in fresh["participants"][1:]] == ["aarav", "maa"]
    assert fresh["reaction"]["event"] == "rematch" and not set(shown) & set(picked)


@pytest.fixture
def slow_history(monkeypatch):
    """Hold every setup after it reads the account's quizzes, so two setups would overlap."""
    original = repository.game_states

    async def slow(db, user_id, game):
        rows = await original(db, user_id, game)
        await asyncio.sleep(0.2)
        return rows

    monkeypatch.setattr(repository, "game_states", slow)


def test_two_tabs_starting_quizzes_at_once_get_different_questions(local_client, slow_history):
    with local_client() as client:
        with ThreadPoolExecutor(2) as pool:
            matches = list(pool.map(lambda _: create(client, category="object-guess", length=20), range(2)))
        first, second = (asked(client, match) for match in matches)
    assert matches[0]["id"] != matches[1]["id"] and not set(first) & set(second)


def test_two_tabs_answering_at_once_lock_one_answer(local_client, clock):
    with local_client() as client:
        match = next_question(client, create(client, "aarav", "maa")).json()
        clock.advance(2000)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda option: answer(client, match, option), ("a", "b")))
        latest = read(client, match)
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result for result in results if result.status_code == 200).json()
    assert latest["position"]["my_answer"] == winner["position"]["my_answer"]


def test_repeating_a_create_request_returns_the_same_quiz(local_client):
    with local_client() as client:
        body = {"game": "quiz-battle", "companion": "aarav", "difficulty": "standard", "request_id": "same-quiz-1"}
        first = client.post("/games/matches", json=body)
        again = client.post("/games/matches", json=body)
    assert first.json()["id"] == again.json()["id"] and again.json()["replayed"]


# --- Privacy ----------------------------------------------------------------------------------

def test_other_accounts_cannot_see_or_play_a_quiz(local_client):
    with local_client("owner") as client:
        match = next_question(client, create(client)).json()
    with local_client("intruder") as client:
        assert client.get(f"/games/matches/{match['id']}").status_code == 404
        assert answer(client, match, "a").status_code == 404
        assert advance(client, match).status_code == 404
        assert client.post(f"/games/matches/{match['id']}/chat", json={"message": "hi"}).status_code == 404
    with local_client(user_id=None) as client:
        assert client.get(f"/games/matches/{match['id']}").status_code == 401
    with local_client("owner") as client:
        assert read(client, match)["version"] == match["version"]
