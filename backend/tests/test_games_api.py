"""Play Together API: matches, moves, integrity, lifecycle, history, statistics and table chat."""
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from random import Random
from uuid import uuid4

import httpx
import pytest
from groq import APIStatusError
from sqlalchemy import func, select

from app.db import session
from app.db.models import GameMatch, GameMove, GameParticipant
from app.games.tictactoe import best_moves
from app.repositories import games as repository
from app.services import games as service

ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
MINOR = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}


class FirstChoice(Random):
    """Takes the first option every time and never rolls a deliberate mistake."""

    def choice(self, seq):
        return seq[0]

    def choices(self, population, weights=None, *, cum_weights=None, k=1):
        return [population[0]] * k

    def random(self):
        return 0.0


@pytest.fixture(autouse=True)
def predictable(monkeypatch):
    monkeypatch.setattr(service, "new_rng", FirstChoice)


def create(client, companion="aarav", difficulty="beginner", first="human", request_id=None, expect=201):
    response = client.post("/games/matches", json={"game": "tic-tac-toe", "companion": companion,
                                                   "difficulty": difficulty, "first": first,
                                                   "request_id": request_id or uuid4().hex})
    assert response.status_code == expect, response.text
    return response.json()


def move(client, match, cell, *, version=None, action_id=None):
    return client.post(f"/games/matches/{match['id']}/moves", json={
        "action": {"cell": cell}, "version": version or match["version"], "action_id": action_id or uuid4().hex})


def play(client, match, cells):
    for cell in cells:
        response = move(client, match, cell)
        assert response.status_code == 200, response.text
        match = response.json()
    return match


def board(match):
    return "".join(mark or "." for mark in match["position"]["board"])


def win(client, companion="aarav"):
    # Beginner with FirstChoice takes the lowest open square: 0, then 1. X completes 2-4-6.
    return play(client, create(client, companion, "beginner"), [4, 2, 6])


def loss(client, companion="aarav"):
    # Hard answers 0 with 4, blocks 2, then completes 2-4-6.
    return play(client, create(client, companion, "hard"), [0, 1, 3])


def draw(client, companion="aarav"):
    match = create(client, companion, "hard")
    while match["status"] == "active":
        match = play(client, match, [best_moves(board(match), "X")[1][0]])
    return match


# --- Catalogue and access ---------------------------------------------------------

def test_catalogue_describes_tic_tac_toe(local_client):
    with local_client() as client:
        catalogue = client.get("/games")
        single = client.get("/games/tic-tac-toe")
        missing = client.get("/games/carrom")
    assert catalogue.status_code == 200 and single.status_code == 200
    game = catalogue.json()[0]
    assert game == single.json()
    assert (game["key"], game["name"], game["player_counts"], game["default_level"]) == (
        "tic-tac-toe", "Tic-Tac-Toe", [2], "medium")
    assert [level["key"] for level in game["levels"]] == ["beginner", "easy", "medium", "hard"]
    assert game["first_player"] == ["human", "companion", "random"]
    assert missing.status_code == 404 and missing.json()["code"] == "not_found"


def test_signed_out_requests_are_rejected(local_client):
    with local_client(user_id=None) as client:
        for response in (client.get("/games"), client.get("/games/matches"), client.get("/games/stats"),
                         client.post("/games/matches", json={})):
            assert response.status_code == 401
            assert response.json()["code"] == "unauthenticated"
        assert client.get("/games").headers["cache-control"] == "no-store"


def test_creating_a_match_and_repeating_the_request(local_client):
    with local_client() as client:
        match = create(client, "friend", "medium", request_id="request-0001")
        again = create(client, "aarav", "medium", request_id="request-0001")
        listed = client.get("/games/matches?view=saved").json()["items"]
    assert match["companion"] == "aarav" and match["companion_style"] == "attacking"
    assert (match["status"], match["version"], match["turn"], match["difficulty"]) == ("active", 1, "human", "medium")
    assert match["legal_moves"] == list(range(9)) and match["position"]["board"] == [None] * 9
    assert match["participants"] == [{"seat": 0, "kind": "human", "companion": None, "marker": "X"},
                                     {"seat": 1, "kind": "companion", "companion": "aarav", "marker": "O"}]
    assert match["reaction"]["event"] == "match_started" and match["reaction"]["version"] == 1
    assert match["chat"] == {"enabled": True, "remaining": 50}
    assert match["moves"] == [] and match["outcome"] is None and match["replayed"] is False
    assert again["id"] == match["id"] and again["replayed"] is True
    assert [item["id"] for item in listed] == [match["id"]]


@pytest.mark.parametrize("body, status, code", [
    ({"companion": "nobody"}, 404, "not_found"),
    ({"game": "carrom"}, 404, "not_found"),
    ({"difficulty": "impossible"}, 422, "invalid_difficulty"),
    ({"request_id": "short"}, 422, "validation_error"),
    ({"first": "both"}, 422, "validation_error"),
])
def test_invalid_match_requests(local_client, body, status, code):
    payload = {"game": "tic-tac-toe", "companion": "aarav", "difficulty": "easy", "request_id": uuid4().hex, **body}
    with local_client() as client:
        response = client.post("/games/matches", json=payload)
    assert response.status_code == status and response.json()["code"] == code


# --- Playing --------------------------------------------------------------------

def test_a_full_match_the_user_wins(local_client):
    with local_client() as client:
        match = create(client)
        first = move(client, match, 4).json()
        assert first["version"] == 2 and board(first) == "O...X...."
        assert [(item["actor"], item["action"]) for item in first["moves"]] == [
            ("human", {"cell": 4}), ("companion", {"cell": 0})]
        final = play(client, first, [2, 6])
        after = move(client, final, 8)
    assert (final["status"], final["outcome"], final["winner"], final["turn"]) == ("completed", "win", "human", None)
    assert final["winning_cells"] == [2, 4, 6] and final["legal_moves"] == []
    assert final["completed_at"] is not None and final["reaction"]["event"] == "human_won"
    assert after.status_code == 409 and after.json()["code"] == "match_finished"


def test_the_companion_can_open_and_win(local_client):
    with local_client() as client:
        match = create(client, "kabir", "hard", first="companion")
        assert match["turn"] == "companion" and match["legal_moves"] == []
        assert [seat["marker"] for seat in match["participants"]] == ["O", "X"]
        early = move(client, match, 4)
        opened = client.post(f"/games/matches/{match['id']}/companion-move", json={"version": 1})
        repeat = client.post(f"/games/matches/{match['id']}/companion-move", json={"version": 1})
        mine = client.post(f"/games/matches/{match['id']}/companion-move", json={"version": 2})
        lost = loss(client, "kabir")
    assert early.status_code == 409 and early.json()["code"] == "not_your_turn"
    assert opened.status_code == 200 and opened.json()["turn"] == "human" and opened.json()["version"] == 2
    assert [item["actor"] for item in opened.json()["moves"]] == ["companion"]
    assert repeat.json()["replayed"] is True and len(repeat.json()["moves"]) == 1
    assert mine.status_code == 409 and mine.json()["code"] == "not_companion_turn"
    assert (lost["outcome"], lost["winner"], lost["winning_cells"]) == ("loss", "companion", [2, 4, 6])
    assert lost["reaction"]["event"] == "companion_won"


def test_a_drawn_match_against_hard(local_client):
    with local_client() as client:
        match = draw(client)
    assert (match["status"], match["outcome"], match["winner"]) == ("completed", "draw", None)
    assert "." not in board(match) and match["reaction"]["event"] == "draw"


def test_illegal_moves_leave_the_match_unchanged(local_client):
    with local_client() as client:
        match = move(client, create(client), 4).json()
        taken = move(client, match, 4)
        outside = move(client, match, 9)
        text = client.post(f"/games/matches/{match['id']}/moves",
                           json={"action": {"cell": "2"}, "version": match["version"], "action_id": uuid4().hex})
        missing = client.post(f"/games/matches/{match['id']}/moves", json={"version": match["version"]})
        latest = client.get(f"/games/matches/{match['id']}").json()
    assert taken.status_code == 409 and taken.json()["code"] == "cell_taken"
    assert taken.json()["match"]["version"] == match["version"]
    assert {outside.status_code, text.status_code, missing.status_code} == {422}
    assert latest["version"] == match["version"] and board(latest) == board(match)


def test_a_retried_move_is_applied_once(local_client):
    with local_client() as client:
        match = create(client)
        first = move(client, match, 4, action_id="action-0001")
        retry = move(client, match, 4, action_id="action-0001")
        other_cell = move(client, match, 8, action_id="action-0001")
    assert first.status_code == retry.status_code == other_cell.status_code == 200
    assert retry.json()["replayed"] is True and retry.json()["version"] == first.json()["version"] == 2
    assert len(retry.json()["moves"]) == 2 and board(retry.json()) == board(first.json())
    assert board(other_cell.json()) == board(first.json())


def test_client_boards_winners_and_scores_are_refused(local_client):
    with local_client() as client:
        match = create(client)
        forged = [
            client.post(f"/games/matches/{match['id']}/moves", json={
                "action": {"cell": 4}, "version": 1, "action_id": uuid4().hex, **extra})
            for extra in ({"board": ["X"] * 9}, {"winner": "human"}, {"outcome": "win"})
        ]
        nested = client.post(f"/games/matches/{match['id']}/moves", json={
            "action": {"cell": 4, "mark": "X"}, "version": 1, "action_id": uuid4().hex})
        created = client.post("/games/matches", json={
            "game": "tic-tac-toe", "companion": "aarav", "difficulty": "easy", "request_id": uuid4().hex, "wins": 9})
        after = client.get(f"/games/matches/{match['id']}").json()
        stats = client.get("/games/stats").json()
    for response in (*forged, nested, created):
        assert response.status_code == 422 and response.json()["code"] == "validation_error"
    assert after["version"] == 1 and after["moves"] == [] and stats["completed"] == stats["wins"] == 0


def test_a_stale_version_returns_the_latest_match(local_client):
    with local_client() as client:
        match = create(client)
        move(client, match, 4)
        stale = move(client, match, 8, version=1)
    body = stale.json()
    assert stale.status_code == 409 and body["code"] == "version_conflict"
    assert body["match"]["version"] == 2 and body["match"]["position"]["board"][4] == "X"
    assert {"detail", "code", "request_id", "match"} <= set(body)


@pytest.fixture
def slow_loads(monkeypatch):
    """Hold every request after it reads the match, so concurrent requests overlap."""
    original = repository.moves

    async def slow(db, match_id):
        rows = await original(db, match_id)
        await asyncio.sleep(0.2)
        return rows

    monkeypatch.setattr(repository, "moves", slow)


def test_concurrent_moves_from_two_tabs_apply_only_one(local_client, slow_loads):
    with local_client() as client:
        match = create(client)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda cell: move(client, match, cell), (4, 8)))
        latest = client.get(f"/games/matches/{match['id']}").json()
    statuses = sorted(result.status_code for result in results)
    assert statuses == [200, 409]
    assert next(r for r in results if r.status_code == 409).json()["code"] == "version_conflict"
    assert latest["version"] == 2 and len(latest["moves"]) == 2
    assert board(latest).count("X") == 1 and board(latest).count("O") == 1


def test_concurrent_duplicates_of_one_move_apply_it_once(local_client, slow_loads):
    with local_client() as client:
        match = create(client)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: move(client, match, 4, action_id="double-click"), range(2)))
        latest = client.get(f"/games/matches/{match['id']}").json()
    assert [result.status_code for result in results] == [200, 200]
    assert sorted(result.json()["replayed"] for result in results) == [False, True]
    assert latest["version"] == 2 and len(latest["moves"]) == 2


# --- Lifecycle ------------------------------------------------------------------

def test_pause_and_resume(local_client):
    with local_client() as client:
        match = move(client, create(client), 4).json()
        paused = client.post(f"/games/matches/{match['id']}/pause").json()
        again = client.post(f"/games/matches/{match['id']}/pause").json()
        blocked = move(client, paused, 8)
        resumed = client.post(f"/games/matches/{match['id']}/resume").json()
        moved = move(client, resumed, 8)
    assert (paused["status"], paused["version"], paused["legal_moves"]) == ("paused", 3, [])
    assert again["replayed"] is True and again["version"] == 3
    assert blocked.status_code == 409 and blocked.json()["code"] == "match_paused"
    assert (resumed["status"], resumed["version"]) == ("active", 4) and resumed["legal_moves"]
    assert moved.status_code == 200 and moved.json()["version"] == 5


def test_abandoning_ends_the_match_without_a_result(local_client):
    with local_client() as client:
        match = move(client, create(client, "meera"), 4).json()
        ended = client.post(f"/games/matches/{match['id']}/abandon").json()
        later = move(client, ended, 8)
        resume = client.post(f"/games/matches/{match['id']}/resume")
        finished = win(client)
        abandon_finished = client.post(f"/games/matches/{finished['id']}/abandon")
        stats = client.get("/games/stats").json()
    assert (ended["status"], ended["outcome"], ended["turn"]) == ("abandoned", None, None)
    assert ended["reaction"]["event"] == "abandoned"
    assert later.json()["code"] == resume.json()["code"] == abandon_finished.json()["code"] == "match_finished"
    assert (stats["completed"], stats["wins"], stats["abandoned"]) == (1, 1, 1)


def test_restart_creates_a_fresh_match_and_keeps_history(local_client):
    with local_client() as client:
        match = move(client, create(client, "papa", "easy"), 4).json()
        restarted = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": "restart-0001"})
        repeat = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": "restart-0001"})
        old = client.get(f"/games/matches/{match['id']}").json()
        finished = win(client, "papa")
        rematch = client.post(f"/games/matches/{finished['id']}/restart",
                              json={"request_id": "restart-0002", "first": "human", "difficulty": "hard"}).json()
        kept = client.get(f"/games/matches/{finished['id']}").json()
    fresh = restarted.json()
    assert restarted.status_code == 201 and fresh["id"] != match["id"]
    assert (fresh["previous_match_id"], fresh["difficulty"], fresh["version"]) == (match["id"], "easy", 1)
    assert fresh["turn"] == "companion" and fresh["reaction"]["event"] == "rematch"
    assert repeat.json()["id"] == fresh["id"] and repeat.json()["replayed"] is True
    assert old["status"] == "abandoned" and len(old["moves"]) == 2
    assert (rematch["turn"], rematch["difficulty"]) == ("human", "hard")
    assert (kept["status"], kept["outcome"]) == ("completed", "win")


def test_matches_survive_a_backend_restart(local_client):
    with local_client() as client:
        match = move(client, create(client, "ananya"), 4).json()
    with local_client() as client:
        restored = client.get(f"/games/matches/{match['id']}").json()
        saved = client.get("/games/matches?view=saved").json()["items"]
        continued = move(client, restored, 8)
    assert (restored["version"], board(restored), restored["turn"]) == (2, board(match), "human")
    assert saved[0]["id"] == match["id"] and saved[0]["position"]["board"] == match["position"]["board"]
    assert continued.status_code == 200 and continued.json()["version"] == 3


# --- Ownership and eligibility ----------------------------------------------------

def test_other_accounts_cannot_see_or_change_a_match(local_client):
    with local_client("owner") as client:
        match = move(client, create(client), 4).json()
    with local_client("intruder") as client:
        attempts = [client.get(f"/games/matches/{match['id']}"), move(client, match, 8),
                    client.post(f"/games/matches/{match['id']}/pause"),
                    client.post(f"/games/matches/{match['id']}/abandon"),
                    client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}),
                    client.post(f"/games/matches/{match['id']}/companion-move", json={"version": 2}),
                    client.post(f"/games/matches/{match['id']}/chat", json={"message": "hi"})]
        lists = [client.get(f"/games/matches?view={view}").json()["items"] for view in ("saved", "recent")]
        stats = client.get("/games/stats").json()
    assert all(response.status_code == 404 for response in attempts)
    assert lists == [[], []] and (stats["completed"], stats["in_progress"]) == (0, 0)
    with local_client("owner") as client:
        assert client.get(f"/games/matches/{match['id']}").json()["version"] == 2


def test_partner_games_follow_the_adult_rule(local_client):
    with local_client() as client:
        assert create(client, "kiara", expect=403)["code"] == "forbidden"
        assert client.put("/profile", json=MINOR).status_code == 200
        assert create(client, "aditya", expect=403)["code"] == "forbidden"
        assert client.put("/profile", json=ADULT).status_code == 200
        match = create(client, "kiara")
        assert client.put("/profile", json=MINOR).status_code == 200
        blocked = move(client, match, 4)
        chat = client.post(f"/games/matches/{match['id']}/chat", json={"message": "hi"})
        viewed = client.get(f"/games/matches/{match['id']}")
        ended = client.post(f"/games/matches/{match['id']}/abandon")
    assert blocked.status_code == chat.status_code == 403
    assert viewed.status_code == 200 and ended.status_code == 200


# --- History and statistics -------------------------------------------------------

def test_saved_and_recent_lists_are_separate_and_paginated(local_client):
    with local_client() as client:
        unfinished = [create(client) for _ in range(3)]
        finished = win(client)
        first = client.get("/games/matches?view=saved&limit=2").json()
        second = client.get(f"/games/matches?view=saved&limit=2&cursor={first['next_cursor']}").json()
        recent = client.get("/games/matches?view=recent&game=tic-tac-toe").json()
        unknown = client.get("/games/matches?game=carrom")
    saved_ids = [item["id"] for item in first["items"] + second["items"]]
    assert sorted(saved_ids) == sorted(match["id"] for match in unfinished) and second["next_cursor"] is None
    assert [item["id"] for item in recent["items"]] == [finished["id"]]
    assert recent["items"][0]["outcome"] == "win" and recent["items"][0]["companion"] == "aarav"
    assert unknown.status_code == 404


def test_statistics_come_from_completed_matches(local_client):
    with local_client() as client:
        empty = client.get("/games/stats").json()
        win(client, "aarav")
        draw(client, "aarav")
        loss(client, "maa")
        abandoned = move(client, create(client, "aarav", "easy"), 4).json()
        client.post(f"/games/matches/{abandoned['id']}/abandon")
        create(client, "maa", "medium")
        stats = client.get("/games/stats?game=tic-tac-toe").json()
        unknown = client.get("/games/stats?game=carrom")
    assert empty == {"game": "tic-tac-toe", "completed": 0, "wins": 0, "losses": 0, "draws": 0, "win_rate": None,
                     "abandoned": 0, "in_progress": 0, "by_companion": [], "by_difficulty": [],
                     "favourite_companion": None}
    assert (stats["completed"], stats["wins"], stats["losses"], stats["draws"]) == (3, 1, 1, 1)
    assert (stats["win_rate"], stats["abandoned"], stats["in_progress"]) == (0.3333, 1, 1)
    assert stats["by_companion"] == [
        {"companion": "aarav", "played": 2, "wins": 1, "losses": 0, "draws": 1},
        {"companion": "maa", "played": 1, "wins": 0, "losses": 1, "draws": 0}]
    assert stats["by_difficulty"] == [
        {"difficulty": "beginner", "played": 1, "wins": 1, "losses": 0, "draws": 0},
        {"difficulty": "hard", "played": 2, "wins": 0, "losses": 1, "draws": 1}]
    assert stats["favourite_companion"] == "aarav"
    assert unknown.status_code == 404


# --- Deleting matches --------------------------------------------------------------

def stored_rows(client, match_id):
    """(matches, seats, moves) in the database for a match."""
    async def count():
        async with session.SessionLocal() as db:
            return [await db.scalar(select(func.count()).select_from(table).where(column == match_id))
                    for table, column in ((GameMatch, GameMatch.id), (GameParticipant, GameParticipant.match_id),
                                          (GameMove, GameMove.match_id))]
    return client.portal.call(count)


def test_deleting_a_match_removes_it_from_history_and_the_record(local_client):
    with local_client() as client:
        gone, kept = win(client), loss(client, "maa")
        before = stored_rows(client, gone["id"])
        deleted = client.delete(f"/games/matches/{gone['id']}")
        again = client.delete(f"/games/matches/{gone['id']}")
        read = client.get(f"/games/matches/{gone['id']}")
        recent = client.get("/games/matches?view=recent").json()["items"]
        stats = client.get("/games/stats").json()
        after, others = stored_rows(client, gone["id"]), stored_rows(client, kept["id"])
    assert before == [1, 2, 5] and after == [0, 0, 0]
    assert (deleted.status_code, deleted.json()) == (200, {"ok": True})
    assert again.status_code == read.status_code == 404
    assert [item["id"] for item in recent] == [kept["id"]] and others[0] == 1 and others[1] == 2
    assert (stats["completed"], stats["wins"], stats["losses"], stats["favourite_companion"]) == (1, 0, 1, "maa")


@pytest.mark.parametrize("status", ["active", "pause", "abandon"])
def test_unfinished_and_abandoned_matches_can_be_deleted(local_client, status):
    with local_client() as client:
        match = create(client)
        if status != "active":
            client.post(f"/games/matches/{match['id']}/{status}")
        assert client.delete(f"/games/matches/{match['id']}").status_code == 200
        lists = [client.get(f"/games/matches?view={view}").json()["items"] for view in ("saved", "recent")]
        stats = client.get("/games/stats").json()
        blocked = move(client, match, 4)
    assert lists == [[], []] and (stats["in_progress"], stats["abandoned"]) == (0, 0)
    assert blocked.status_code == 404


def test_only_the_owner_can_delete_a_match(local_client):
    with local_client("owner") as client:
        match = create(client)
        foreign = client.delete(f"/games/matches/{match['id']}", headers={"Origin": "https://elsewhere.example"})
    with local_client("intruder") as client:
        intruder = client.delete(f"/games/matches/{match['id']}")
    with local_client(user_id=None) as client:
        signed_out = client.delete(f"/games/matches/{match['id']}")
    with local_client("owner") as client:
        assert stored_rows(client, match["id"]) == [1, 2, 0]
    assert (foreign.status_code, intruder.status_code, signed_out.status_code) == (403, 404, 401)


def test_a_move_saved_during_a_delete_leaves_nothing_behind(local_client, monkeypatch):
    loaded, removed = threading.Event(), threading.Event()
    original = repository.moves

    async def hold(db, match_id):
        rows = await original(db, match_id)
        loaded.set()
        await asyncio.to_thread(removed.wait, 5)
        return rows

    with local_client() as client, ThreadPoolExecutor(1) as pool:
        match = create(client)
        monkeypatch.setattr(repository, "moves", hold)
        late = pool.submit(move, client, match, 4)
        assert loaded.wait(5)
        deleted = client.delete(f"/games/matches/{match['id']}")
        removed.set()
        assert (deleted.status_code, late.result().status_code) == (200, 404)
        assert stored_rows(client, match["id"]) == [0, 0, 0]


def test_paging_continues_after_a_listed_match_is_deleted(local_client):
    with local_client() as client:
        ids = [create(client)["id"] for _ in range(5)][::-1]
        first = client.get("/games/matches?view=saved&limit=2").json()
        assert [item["id"] for item in first["items"]] == ids[:2]
        # The last match on the page is the one the cursor points at.
        assert client.delete(f"/games/matches/{ids[1]}").status_code == 200
        second = client.get(f"/games/matches?view=saved&limit=2&cursor={first['next_cursor']}").json()
        third = client.get(f"/games/matches?view=saved&limit=2&cursor={second['next_cursor']}").json()
    assert [item["id"] for item in second["items"] + third["items"]] == ids[2:] and third["next_cursor"] is None


# --- Reactions and model use --------------------------------------------------------

def test_gameplay_makes_no_model_calls(local_client, fake_models):
    with local_client() as client:
        win(client)
        loss(client, "papa")
        draw(client, "kabir")
        client.get("/games/stats")
    assert fake_models["chat"].invoke.call_count == 0


def test_reactions_use_the_profile_language(local_client):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "hindi"})
        match = create(client, "maa")
        won = win(client, "maa")
    assert match["reaction"]["language"] == "hindi" and any("ऀ" <= ch <= "ॿ" for ch in match["reaction"]["text"])
    assert won["reaction"]["event"] == "human_won" and won["reaction"]["language"] == "hindi"


def test_a_companion_block_is_announced_only_when_it_happens(local_client):
    with local_client() as client:
        match = create(client, "ananya", "hard")
        start = move(client, match, 0).json()      # hard answers the corner with the centre
        threat = move(client, start, 1).json()     # X threatens 0-1-2; hard blocks at 2
    assert board(threat) == "XXO.O...."
    assert threat["reaction"]["event"] == "companion_block"


# --- Optional table chat --------------------------------------------------------

def test_table_chat_uses_read_only_game_context(local_client, fake_models):
    with local_client() as client:
        match = move(client, create(client, "aarav"), 4).json()
        reply = client.post(f"/games/matches/{match['id']}/chat", json={
            "message": "Nice move, right?", "turn_id": "chat-turn-01",
            "history": [{"role": "assistant", "text": "Alright, game face on."}]})
        after = client.get(f"/games/matches/{match['id']}").json()
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["reply"] and body["remaining"] == 49 and body["ai_notice"]
    prompt = str(fake_models["chat"].invoke.call_args)
    assert "Read-only game state" in prompt and "Board rows, top to bottom: O · · / · X · / · · ·" in prompt
    assert "the user took the centre" in prompt and "Alright, game face on." in prompt
    assert after["version"] == match["version"] and after["chat"]["remaining"] == 49


def test_table_chat_limits_failures_and_switch(local_client, fake_models, monkeypatch):
    with local_client() as client:
        match = create(client)
        monkeypatch.setattr(service.settings, "games_chat_per_match", 1)
        request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
        fake_models["chat"].invoke.side_effect = APIStatusError(
            "provider down", response=httpx.Response(500, request=request), body={})
        failed = client.post(f"/games/matches/{match['id']}/chat", json={"message": "hello"})
        after_failure = client.get(f"/games/matches/{match['id']}").json()
        fake_models["chat"].invoke.side_effect = None
        first = client.post(f"/games/matches/{match['id']}/chat", json={"message": "hello"})
        spent = client.post(f"/games/matches/{match['id']}/chat", json={"message": "again"})
        still_playable = move(client, after_failure, 4)
        monkeypatch.setattr(service.settings, "games_chat_enabled", False)
        disabled = client.post(f"/games/matches/{match['id']}/chat", json={"message": "hi"})
        blank = client.post(f"/games/matches/{match['id']}/chat", json={"message": "  "})
    assert failed.status_code == 502 and after_failure["chat"]["remaining"] == 1
    assert after_failure["version"] == match["version"]
    assert first.status_code == 200 and first.json()["remaining"] == 0
    assert spent.status_code == 429 and spent.json()["code"] == "game_chat_limit"
    assert "limit" not in spent.json()["detail"], "the app shows this text to the user"
    assert still_playable.status_code == 200
    assert disabled.status_code == 403 and disabled.json()["code"] == "game_chat_disabled"
    assert blank.status_code in (403, 422)
