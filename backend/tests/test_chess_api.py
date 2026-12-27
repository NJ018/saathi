"""Chess through the API: setup, turns, the engine's part in them, integrity, recovery, results and chat.

The engine is scripted here, so these tests need no Stockfish. tests/test_stockfish.py
covers the real adapter and tests/smoke_chess.py the real engine.
"""
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from random import Random
from uuid import uuid4

import chess
import pytest
from sqlalchemy import select

from app.db import session
from app.db.models import GameMatch, GameMove
from app.games.chess import rules
from app.games.chess.strategies import LEVELS, MATE, Candidate
from app.repositories import games as repository
from app.services import games as service
from app.services import stockfish

ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
MINOR = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}


class ScriptedEngine:
    """Plays the queued moves, then the first legal one by name. Can be made to fail, wait or score."""

    def __init__(self):
        self.queue, self.searches, self.error, self.score = [], [], None, 0
        self.started, self.release = threading.Event(), None

    async def search(self, wanted):
        self.searches.append(wanted)
        if self.release:
            self.started.set()
            assert await asyncio.to_thread(self.release.wait, 10)
        if self.error:
            raise self.error
        board = chess.Board(wanted.initial_fen)
        for uci in wanted.moves:
            board.push_uci(uci)
        return [Candidate(self.queue.pop(0) if self.queue else min(move.uci() for move in board.legal_moves),
                          self.score)]

    def hold(self):
        """Make the next searches wait until release() is called."""
        self.release = threading.Event()


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    scripted = ScriptedEngine()
    monkeypatch.setattr(stockfish.pool, "search", scripted.search)
    monkeypatch.setattr(stockfish, "find_binary", lambda: "/a/chess/engine")
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    return scripted


def create(client, companion="aarav", difficulty="medium", first="human", request_id=None, expect=201):
    response = client.post("/games/matches", json={"game": "chess", "companion": companion, "difficulty": difficulty,
                                                   "first": first, "request_id": request_id or uuid4().hex})
    assert response.status_code == expect, response.text
    return response.json()


def act(client, match, action, *, version=None, action_id=None):
    return client.post(f"/games/matches/{match['id']}/moves", json={
        "action": action, "version": version or match["version"], "action_id": action_id or uuid4().hex})


def move(client, match, uci, **options):
    return act(client, match, {"uci": uci}, **options)


def reply(client, match, version=None):
    return client.post(f"/games/matches/{match['id']}/companion-move", json={"version": version or match["version"]})


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def read(client, match):
    return ok(client.get(f"/games/matches/{match['id']}"))


def play(client, engine, match, *moves):
    """Alternate moves for the user and the companion, starting with whoever's turn it is."""
    for uci in moves:
        if match["turn"] == "human":
            match = ok(move(client, match, uci))
        else:
            engine.queue.append(uci)
            match = ok(reply(client, match))
    return match


def arrange(client, match, fen, **changes):
    """Put the saved match in a position directly, then read it back."""
    async def save():
        async with session.SessionLocal() as db:
            row = await db.get(GameMatch, match["id"])
            row.state = {**rules.new_state(row.state["first"], fen), **changes}
            await db.commit()

    client.portal.call(save)
    return read(client, match)


def saved(client, match):
    """The stored state and every stored move as (seq, seat, action)."""
    async def rows():
        async with session.SessionLocal() as db:
            row = await db.get(GameMatch, match["id"])
            found = await db.scalars(select(GameMove).where(GameMove.match_id == match["id"]).order_by(GameMove.seq))
            return row.state, [(item.seq, item.seat, item.action) for item in found]

    return client.portal.call(rows)


# --- Catalogue and setup ----------------------------------------------------------

def test_the_catalogue_describes_chess(local_client):
    with local_client() as client:
        game = ok(client.get("/games/chess"))
        listed = ok(client.get("/games"))
    assert next(item for item in listed if item["key"] == "chess") == game
    assert (game["key"], game["name"], game["player_counts"], game["default_level"]) == ("chess", "Chess", [2], "medium")
    assert [level["key"] for level in game["levels"]] == ["easy", "medium", "hard", "expert"]
    assert game["colours"] == []


def test_a_new_match_starts_from_the_usual_position(local_client):
    with local_client() as client:
        match = create(client, "meera", "expert", request_id="request-0001")
        again = create(client, "meera", "expert", request_id="request-0001")
        state, rows = saved(client, match)
    assert (match["status"], match["version"], match["turn"], match["difficulty"]) == ("active", 1, "human", "expert")
    assert match["companion_style"] == "creative"
    assert [(seat["kind"], seat["marker"]) for seat in match["participants"]] == [("human", "white"),
                                                                                  ("companion", "black")]
    assert match["position"]["fen"] == chess.STARTING_FEN and len(match["legal_moves"]) == 20
    assert {"uci": "e2e4", "san": "e4", "from": "e2", "to": "e4", "piece": "pawn"} in match["legal_moves"]
    assert match["reaction"]["event"] == "match_started" and match["moves"] == []
    assert again["id"] == match["id"] and again["replayed"] is True
    # Everything needed to rebuild the game, not only where the pieces are.
    assert {"schema", "rules", "first", "initial_fen", "fen", "moves", "result"} <= set(state) and rows == []


def test_the_companion_opens_when_the_user_has_black(local_client, engine):
    with local_client() as client:
        match = create(client, first="companion")
        early = move(client, match, "e7e5")
        opened = play(client, engine, match, "e2e4")
        answered = ok(move(client, opened, "e7e5"))
    assert (match["turn"], match["legal_moves"]) == ("companion", [])
    assert [seat["marker"] for seat in match["participants"]] == ["black", "white"]
    assert early.status_code == 409 and early.json()["code"] == "not_your_turn"
    assert opened["turn"] == "human" and opened["moves"][0]["actor"] == "companion"
    assert answered["position"]["san"] == ["e4", "e5"]


def test_a_random_colour_is_one_or_the_other(local_client, monkeypatch):
    with local_client() as client:
        seen = set()
        for seed in range(6):
            monkeypatch.setattr(service, "new_rng", lambda: Random(seed))
            seen.add(create(client, first="random")["participants"][0]["marker"])
    assert seen == {"white", "black"}


@pytest.mark.parametrize("body, status, code", [
    ({"companion": "nobody"}, 404, "not_found"),
    ({"difficulty": "beginner"}, 422, "invalid_difficulty"),
    ({"colour": "white"}, 422, "invalid_colour"),
    ({"fen": "8/8/8/8/8/8/8/8 w - - 0 1"}, 422, "validation_error"),
    ({"companion": None, "opponents": [{"companion": "aarav"}, {"companion": "maa"}]}, 422, "invalid_players"),
])
def test_invalid_matches_are_refused(local_client, body, status, code):
    with local_client() as client:
        response = client.post("/games/matches", json={"game": "chess", "companion": "aarav", "difficulty": "easy",
                                                       "request_id": uuid4().hex, **body})
    assert (response.status_code, response.json()["code"]) == (status, code)


def test_partner_companions_follow_the_adult_rule(local_client, engine):
    with local_client() as client:
        assert create(client, "kiara", expect=403)["code"] == "forbidden"
        client.put("/profile", json=MINOR)
        assert create(client, "aditya", expect=403)["code"] == "forbidden"
        client.put("/profile", json=ADULT)
        match = ok(move(client, create(client, "kiara"), "e2e4"))
        client.put("/profile", json=MINOR)
        assert reply(client, match).status_code == 403 and engine.searches == []
        assert move(client, match, "d2d4").status_code == 403


def test_a_match_is_not_started_without_an_engine(local_client, monkeypatch):
    with local_client() as client:
        match = create(client)
        monkeypatch.setattr(stockfish, "find_binary", lambda: None)
        response = client.post("/games/matches", json={"game": "chess", "companion": "maa", "difficulty": "easy",
                                                       "request_id": uuid4().hex})
        restart = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex})
        matches = ok(client.get("/games/matches?view=saved"))["items"]
        other = client.post("/games/matches", json={"game": "tic-tac-toe", "companion": "maa", "difficulty": "easy",
                                                    "request_id": uuid4().hex})
    for refused in (response, restart):
        assert refused.status_code == 503 and refused.json()["code"] == "chess_engine_missing"
    assert [item["id"] for item in matches] == [match["id"]] and other.status_code == 201


# --- Turns ------------------------------------------------------------------------

def test_a_turn_is_the_users_move_then_the_companions(local_client, engine):
    with local_client() as client:
        match = create(client)
        mine = ok(move(client, match, "e2e4"))
        theirs = play(client, engine, mine, "d7d5")
        taken = ok(move(client, theirs, "e4d5"))
        state, rows = saved(client, match)
    assert (mine["version"], mine["turn"], mine["legal_moves"]) == (2, "companion", [])
    assert (theirs["version"], theirs["turn"]) == (3, "human") and theirs["legal_moves"]
    assert taken["position"]["captured"] == {"white": ["pawn"], "black": []}
    assert state["moves"] == ["e2e4", "d7d5", "e4d5"] and state["san"] == ["e4", "d5", "exd5"]
    assert [(seq, seat, action["uci"]) for seq, seat, action in rows] == [(1, 0, "e2e4"), (2, 1, "d7d5"),
                                                                          (3, 0, "e4d5")]
    assert rows[2][2]["captured"] == {"piece": "pawn", "square": "d5"}
    assert rows[1][2]["pace"] == "simple" and "pace" not in rows[0][2]
    # The engine was asked about the game so far, at the level chosen.
    assert engine.searches[0].moves == ("e2e4",) and engine.searches[0].lines == LEVELS["medium"].lines


def without_ids_and_times(value):
    """A view without its uuids and timestamps, which are random and can hold any run of digits."""
    if isinstance(value, dict):
        return {key: without_ids_and_times(item) for key, item in value.items()
                if key not in ("id", "previous_match_id", "created_at", "updated_at", "completed_at")}
    if isinstance(value, list):
        return [without_ids_and_times(item) for item in value]
    return value


def test_the_engines_opinion_stays_on_the_server(local_client, engine):
    engine.score = -4321
    with local_client() as client:
        match = play(client, engine, create(client), "e2e4", "e7e5")
        state, _ = saved(client, match)
    assert state["analysis"] == {"ply": 1, "score": -2000, "agrees": True}
    # A time such as 15:53:24.854321 would otherwise fail this about once in 500 runs.
    shown = str(without_ids_and_times(match))
    assert "analysis" not in str(match) and "2000" not in shown and "4321" not in shown


def test_the_companion_cannot_move_on_the_users_turn(local_client, engine):
    with local_client() as client:
        match = create(client)
        response = reply(client, match)
    assert response.status_code == 409 and response.json()["code"] == "not_companion_turn"
    assert response.json()["match"]["version"] == 1 and engine.searches == []


def test_a_forced_reply_skips_the_engine(local_client, engine):
    with local_client() as client:
        match = arrange(client, create(client), "k7/8/8/8/8/8/1R6/6KR w - - 0 1")
        match = ok(reply(client, ok(move(client, match, "h1h8"))))
    assert match["moves"][-1]["action"]["uci"] == "a8a7" and match["moves"][-1]["action"]["pace"] == "forced"
    assert engine.searches == []


# --- Moves that aren't allowed ----------------------------------------------------

@pytest.mark.parametrize("uci, code", [
    ("e2e5", "illegal_move"), ("e7e5", "illegal_move"), ("e4e5", "illegal_move"), ("e2e4q", "illegal_move"),
])
def test_illegal_moves_leave_the_match_alone(local_client, uci, code):
    with local_client() as client:
        match = create(client)
        response = move(client, match, uci)
        after = read(client, match)
    assert response.status_code == 409 and response.json()["code"] == code
    assert response.json()["match"]["version"] == 1 and after["version"] == 1 and after["moves"] == []


def test_a_king_may_not_be_left_in_check(local_client, engine):
    with local_client() as client:
        match = play(client, engine, create(client), "e2e4", "e7e5", "f2f3", "d8h4")
        assert match["position"]["check"] is True
        response = move(client, match, "a2a3")
        blocked = ok(move(client, match, "g2g3"))
    assert response.json()["code"] == "illegal_move" and blocked["position"]["check"] is False


def test_promotion_asks_which_piece(local_client):
    with local_client() as client:
        match = arrange(client, create(client), "7k/P7/8/8/8/8/7p/K7 w - - 0 1")
        unclear = move(client, match, "a7a8")
        bad = move(client, match, "a7a8k")
        promoted = ok(move(client, match, "a7a8n"))
    assert unclear.status_code == 409 and unclear.json()["code"] == "promotion_needed"
    assert bad.status_code == 422
    assert promoted["position"]["fen"].startswith("N6k") and promoted["moves"][-1]["action"]["promotion"] == "knight"


@pytest.mark.parametrize("action", [
    {"uci": "e2e4", "fen": chess.STARTING_FEN}, {"uci": "e2e4", "winner": "human"}, {"uci": "e2"}, {"uci": "0000"},
    {"uci": "e2e4\nquit"}, {"uci": "position startpos"}, {"uci": ["e2e4"]}, {"type": "move", "uci": "e2e4", "seat": 1},
    {"type": "resign", "seat": 1}, {"type": "resign", "winner": "human"}, {"type": "claim_draw", "reason": "stalemate"},
    {"type": "claim_draw", "uci": "quit"}, {"type": "offer_draw", "accepted": True}, {"type": "roll"}, {"cell": 4},
    {"type": "move", "token": 0},
])
def test_only_the_intended_move_is_accepted(local_client, engine, action):
    with local_client() as client:
        match = create(client)
        response = act(client, match, action)
        after = read(client, match)
    assert response.status_code == 422, response.text
    assert after["version"] == 1 and after["position"]["fen"] == chess.STARTING_FEN and engine.searches == []


def test_chess_actions_mean_nothing_in_other_games(local_client):
    with local_client() as client:
        for game in ("tic-tac-toe", "ludo"):
            match = client.post("/games/matches", json={"game": game, "companion": "aarav", "difficulty": "easy",
                                                        "request_id": uuid4().hex}).json()
            for action in ({"uci": "e2e4"}, {"type": "resign"}, {"type": "offer_draw"}):
                assert act(client, match, action).status_code == 422
            assert read(client, match)["version"] == 1


def test_a_retried_move_is_made_once(local_client, engine):
    with local_client() as client:
        match = create(client)
        first = ok(move(client, match, "e2e4", action_id="double-tap"))
        second = ok(move(client, match, "e2e4", action_id="double-tap"))
        after = play(client, engine, first, "e7e5")
        late = ok(move(client, match, "e2e4", action_id="double-tap"))
    assert (first["replayed"], second["replayed"], late["replayed"]) == (False, True, True)
    assert second["version"] == 2 and late["version"] == after["version"] == 3


def test_a_stale_version_returns_the_latest_match(local_client, engine):
    with local_client() as client:
        match = create(client)
        latest = play(client, engine, match, "e2e4", "e7e5")
        response = move(client, match, "d2d4")
        resign = act(client, match, {"type": "resign"})
    assert response.status_code == resign.status_code == 409
    assert response.json()["code"] == "version_conflict" and response.json()["match"]["version"] == latest["version"]


@pytest.fixture
def slow_loads(monkeypatch):
    """Hold every request after it reads the match, so concurrent requests overlap."""
    original = repository.latest_moves

    async def slow(db, match_id, limit):
        rows = await original(db, match_id, limit)
        await asyncio.sleep(0.2)
        return rows

    monkeypatch.setattr(repository, "latest_moves", slow)


def test_moves_from_two_tabs_at_once_apply_only_one(local_client, slow_loads):
    with local_client() as client:
        match = create(client)
        with ThreadPoolExecutor(2) as threads:
            results = list(threads.map(lambda uci: move(client, match, uci), ("e2e4", "d2d4")))
        latest = read(client, match)
    assert sorted(result.status_code for result in results) == [200, 409]
    assert latest["version"] == 2 and len(latest["position"]["san"]) == 1


# --- The engine's answer ----------------------------------------------------------

def test_two_requests_for_one_reply_share_a_search(local_client, engine):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        engine.queue, engine.score = ["e7e5", "c7c5"], 10
        engine.hold()
        with ThreadPoolExecutor(2) as threads:
            waiting = [threads.submit(reply, client, match) for _ in range(2)]
            assert engine.started.wait(5)
            time.sleep(0.3)          # long enough for the second request to arrive
            engine.release.set()
            results = [ok(item.result()) for item in waiting]
        latest = read(client, match)
    assert latest["position"]["san"] == ["e4", "e5"] and latest["version"] == 3
    assert [result["version"] for result in results] == [3, 3] and len(engine.searches) == 1


def test_an_answered_turn_is_not_played_again(local_client, engine):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        first = ok(reply(client, match))
        repeat = ok(reply(client, match))
    assert repeat["replayed"] is True and repeat["version"] == first["version"] and len(engine.searches) == 1


@pytest.mark.parametrize("interrupt, status", [("pause", "paused"), ("abandon", "abandoned"), ("resign", "completed")])
def test_a_match_changed_while_the_engine_thinks_ignores_its_move(local_client, engine, interrupt, status):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        engine.hold()
        with ThreadPoolExecutor(1) as threads:
            waiting = threads.submit(reply, client, match)
            assert engine.started.wait(5)
            # The database is free for this: no transaction is open while the engine thinks.
            changed = ok(act(client, match, {"type": "resign"}) if interrupt == "resign"
                         else client.post(f"/games/matches/{match['id']}/{interrupt}"))
            engine.release.set()
            late = ok(waiting.result())
        latest = read(client, match)
    assert changed["status"] == late["status"] == latest["status"] == status
    assert late["replayed"] is True and latest["version"] == changed["version"]
    assert latest["position"]["san"] == ["e4"]


def test_a_match_deleted_while_the_engine_thinks_is_gone(local_client, engine):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        engine.hold()
        with ThreadPoolExecutor(1) as threads:
            waiting = threads.submit(reply, client, match)
            assert engine.started.wait(5)
            ok(client.delete(f"/games/matches/{match['id']}"))
            engine.release.set()
            assert waiting.result().status_code == 404


def test_a_restart_while_the_engine_thinks_leaves_the_new_match_alone(local_client, engine):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        engine.hold()
        with ThreadPoolExecutor(1) as threads:
            waiting = threads.submit(reply, client, match)
            assert engine.started.wait(5)
            fresh = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex,
                                                                               "first": "human"}).json()
            engine.release.set()
            assert ok(waiting.result())["status"] == "abandoned"
        latest = read(client, fresh)
    assert latest["version"] == 1 and latest["position"]["san"] == []


@pytest.mark.parametrize("error", [stockfish.EngineUnavailable, stockfish.EngineBusy])
def test_an_engine_failure_is_reported_and_can_be_retried(local_client, engine, error):
    with local_client() as client:
        match = ok(move(client, create(client, difficulty="expert"), "e2e4"))
        engine.error = error()
        failed = reply(client, match)
        after = read(client, match)
        engine.error = None
        retried = ok(reply(client, match))
    # Nothing is played in the engine's place.
    assert failed.status_code == 503 and failed.json()["code"] == error.code
    assert after["version"] == match["version"] and after["turn"] == "companion"
    assert retried["version"] == 3 and retried["turn"] == "human"


def test_a_move_the_engine_made_up_is_not_played(local_client, engine):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        engine.queue = ["e8e1"]
        failed = reply(client, match)
        after = read(client, match)
    assert failed.status_code == 503 and after["version"] == match["version"]


def test_trying_again_gives_the_same_move(local_client, engine, monkeypatch):
    """A crash between choosing and saving must not let the companion change its mind."""
    tried = []
    original = service.save_moves

    async def choose_from_many(wanted):
        return [Candidate(uci, 0) for uci in ("a7a6", "b7b6", "c7c6", "d7d6", "e7e6", "f7f6", "g7g6", "h7h6")]

    async def crash_twice(db, record, played, *args, **options):
        tried.append(played[0][0].event["uci"])
        if len(tried) < 3:
            raise stockfish.EngineUnavailable
        return await original(db, record, played, *args, **options)

    with local_client() as client:
        match = ok(move(client, create(client, "meera"), "e2e4"))
        monkeypatch.setattr(stockfish.pool, "search", choose_from_many)
        monkeypatch.setattr(service, "save_moves", crash_twice)
        for _ in range(3):
            reply(client, match)
    assert len(tried) == 3 and len(set(tried)) == 1


# --- Lifecycle --------------------------------------------------------------------

def test_pausing_and_resuming(local_client, engine):
    with local_client() as client:
        match = ok(move(client, create(client), "e2e4"))
        paused = ok(client.post(f"/games/matches/{match['id']}/pause"))
        blocked = [reply(client, paused), move(client, paused, "d2d4"), act(client, paused, {"type": "resign"})]
        resumed = ok(client.post(f"/games/matches/{match['id']}/resume"))
        played = ok(reply(client, resumed))
    assert all(item.status_code == 409 and item.json()["code"] == "match_paused" for item in blocked)
    assert paused["legal_moves"] == [] and len(engine.searches) == 1
    assert played["turn"] == "human" and len(played["position"]["san"]) == 2


def test_a_match_waiting_for_the_companion_survives_a_restart(local_client, engine):
    with local_client() as client:
        match = play(client, engine, create(client, "papa", "hard"), "e2e4", "e7e5", "g1f3")
    with local_client() as client:
        restored = read(client, match)
        continued = play(client, engine, restored, "b8c6")
    assert (restored["turn"], restored["position"]) == ("companion", match["position"])
    assert continued["position"]["san"] == ["e4", "e5", "Nf3", "Nc6"]


def test_a_rematch_swaps_colours_and_keeps_the_rest(local_client):
    with local_client() as client:
        match = ok(move(client, create(client, "papa", "hard"), "e2e4"))
        rematch = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": "rematch-0001"}).json()
        repeat = client.post(f"/games/matches/{match['id']}/restart", json={"request_id": "rematch-0001"}).json()
        third = client.post(f"/games/matches/{rematch['id']}/restart",
                            json={"request_id": "rematch-0002", "first": "companion"}).json()
        old = read(client, match)
    assert [seat["marker"] for seat in rematch["participants"]] == ["black", "white"]
    assert (rematch["companion"], rematch["difficulty"], rematch["turn"]) == ("papa", "hard", "companion")
    assert rematch["previous_match_id"] == match["id"] and repeat["id"] == rematch["id"]
    assert [seat["marker"] for seat in third["participants"]] == ["black", "white"]
    assert old["status"] == "abandoned" and old["outcome"] is None and old["position"]["san"] == ["e4"]


def test_lists_show_the_board_without_the_whole_game(local_client, engine):
    with local_client() as client:
        match = play(client, engine, create(client), "e2e4", "e7e5")
        listed = ok(client.get("/games/matches?view=saved&game=chess"))["items"]
    assert listed[0]["id"] == match["id"] and listed[0]["position"] == {"fen": match["position"]["fen"]}


def test_other_accounts_cannot_reach_a_match(local_client, engine):
    with local_client("owner") as client:
        match = ok(move(client, create(client), "e2e4"))
    with local_client("intruder") as client:
        attempts = [client.get(f"/games/matches/{match['id']}"), move(client, match, "d2d4"), reply(client, match),
                    act(client, match, {"type": "resign"}), client.get(f"/games/matches/{match['id']}/pgn"),
                    client.post(f"/games/matches/{match['id']}/pause"),
                    client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}),
                    client.post(f"/games/matches/{match['id']}/chat", json={"message": "hi"}),
                    client.delete(f"/games/matches/{match['id']}")]
        lists = [ok(client.get(f"/games/matches?view={view}"))["items"] for view in ("saved", "recent")]
    assert all(response.status_code == 404 for response in attempts) and lists == [[], []]
    assert engine.searches == []


# --- Endings ----------------------------------------------------------------------

SCHOLARS_MATE = ("e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f7")


def test_the_user_wins_by_checkmate(local_client, engine):
    with local_client() as client:
        match = play(client, engine, create(client, "maa"), *SCHOLARS_MATE)
        later = [move(client, match, "a2a3"), reply(client, match), act(client, match, {"type": "resign"}),
                 act(client, match, {"type": "offer_draw"})]
        recent = ok(client.get("/games/matches?view=recent"))["items"]
    assert (match["status"], match["outcome"], match["winner"]) == ("completed", "win", "human")
    assert match["position"]["result"] == "checkmate" and match["turn"] is None and match["legal_moves"] == []
    assert match["reaction"]["event"] == "chess_checkmated" and match["completed_at"]
    assert all(item.status_code == 409 and item.json()["code"] == "match_finished" for item in later)
    assert recent[0]["outcome"] == "win"


def test_the_companion_wins_by_checkmate(local_client, engine):
    with local_client() as client:
        match = play(client, engine, create(client), "f2f3", "e7e5", "g2g4", "d8h4")
    assert (match["outcome"], match["winner"], match["reaction"]["event"]) == ("loss", "companion", "chess_checkmate")


@pytest.mark.parametrize("fen, uci, reason", [
    ("7k/8/4Q3/8/8/8/8/K7 w - - 0 1", "e6f7", "stalemate"),
    ("7k/8/8/8/8/8/1p6/K7 w - - 0 1", "a1b2", "insufficient_material"),
    ("7k/8/8/8/8/8/8/R3K3 w - - 149 120", "e1d1", "seventyfive_moves"),
])
def test_drawn_positions_end_the_match(local_client, fen, uci, reason):
    with local_client() as client:
        match = ok(move(client, arrange(client, create(client), fen), uci))
    assert (match["status"], match["outcome"], match["winner"]) == ("completed", "draw", None)
    assert match["position"]["result"] == reason and match["reaction"]["event"] == "chess_draw"


def test_resigning_counts_as_a_loss_and_ending_early_does_not(local_client):
    with local_client() as client:
        resigned = ok(act(client, create(client, "aarav", "easy"), {"type": "resign"}, action_id="resign-0001"))
        again = ok(act(client, resigned, {"type": "resign"}, action_id="resign-0001"))
        waiting = ok(act(client, ok(move(client, create(client), "e2e4")), {"type": "resign"}))
        ok(client.post(f"/games/matches/{create(client)['id']}/abandon"))
        stats = ok(client.get("/games/stats?game=chess"))
    assert (resigned["status"], resigned["outcome"], resigned["winner"]) == ("completed", "loss", "companion")
    assert resigned["position"]["result"] == "resignation" and resigned["reaction"]["event"] == "chess_resigned"
    assert again["replayed"] is True and waiting["outcome"] == "loss"
    assert (stats["completed"], stats["losses"], stats["wins"], stats["draws"], stats["abandoned"]) == (2, 2, 0, 0, 1)
    assert [item["difficulty"] for item in stats["by_difficulty"]] == ["easy", "medium"]


def test_a_draw_by_agreement(local_client, engine):
    with local_client() as client:
        match = create(client, "maa")
        moves = [uci for pair in zip(("a2a3", "b2b3", "c2c3", "d2d3", "e2e3", "f2f3", "g2g3", "h2h3", "a3a4", "b3b4"),
                                     ("a7a6", "b7b6", "c7c6", "d7d6", "e7e6", "f7f6", "g7g6", "h7h6", "a6a5", "b6b5"))
                 for uci in pair]
        early = play(client, engine, match, *moves[:4])
        refused = ok(act(client, early, {"type": "offer_draw"}))
        insisted = act(client, refused, {"type": "offer_draw"})
        later = play(client, engine, refused, *moves[4:])
        agreed = ok(act(client, later, {"type": "offer_draw"}))
    assert refused["status"] == "active" and refused["turn"] == "human" and refused["position"]["draw_offer"] is False
    assert refused["reaction"]["event"] == "chess_draw_declined"
    assert insisted.status_code == 409 and insisted.json()["code"] == "draw_offer_too_soon"
    assert (agreed["outcome"], agreed["position"]["result"]) == ("draw", "draw_agreement")


def test_a_companion_who_is_winning_does_not_agree_to_a_draw(local_client, engine):
    engine.score = 500
    with local_client() as client:
        match = arrange(client, create(client), chess.STARTING_FEN)
        for mine, theirs in (("g1f3", "g8f6"), ("f3g1", "f6g8"), ("b1c3", "b8c6"), ("c3b1", "c6b8"), ("e2e4", "e7e5"),
                             ("g1f3", "g8f6"), ("f3g1", "f6g8"), ("b1c3", "b8c6"), ("c3b1", "c6b8"), ("d2d3", "d7d6")):
            match = play(client, engine, match, mine, theirs)
        offered = ok(act(client, match, {"type": "offer_draw"}))
    assert len(match["position"]["san"]) == 20 and offered["status"] == "active"


def test_claiming_a_draw(local_client, engine):
    with local_client() as client:
        match = create(client)
        none = act(client, match, {"type": "claim_draw"})
        shuffle = ("g1f3", "g8f6", "f3g1", "f6g8")
        match = play(client, engine, match, *shuffle, *shuffle)
        claimed = ok(act(client, match, {"type": "claim_draw"}))
    assert none.status_code == 409 and none.json()["code"] == "no_draw_to_claim"
    assert match["position"]["claim"] == "threefold_repetition"
    assert (claimed["outcome"], claimed["position"]["result"]) == ("draw", "threefold_repetition")
    assert claimed["moves"][-1]["action"] == {"type": "claim_draw", "reason": "threefold_repetition"}


# --- PGN --------------------------------------------------------------------------

def test_a_match_can_be_saved_as_pgn(local_client, engine):
    with local_client() as client:
        client.put("/profile", json=ADULT)
        match = play(client, engine, create(client, "papa"), *SCHOLARS_MATE)
        file = ok(client.get(f"/games/matches/{match['id']}/pgn"))
        other = client.post("/games/matches", json={"game": "ludo", "companion": "aarav", "difficulty": "easy",
                                                    "request_id": uuid4().hex}).json()
        none = client.get(f"/games/matches/{other['id']}/pgn")
    assert file["filename"].startswith("joyside-ai-chess-") and file["filename"].endswith(".pgn")
    assert '[White "Asha"]' in file["pgn"] and '[Black "Papa"]' in file["pgn"]
    assert "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0" in file["pgn"]
    assert none.status_code == 404


# --- Reactions, model use and table talk ------------------------------------------

def test_a_whole_game_makes_no_model_calls(local_client, engine, fake_models):
    with local_client() as client:
        play(client, engine, create(client), *SCHOLARS_MATE)
        play(client, engine, create(client), "f2f3", "e7e5", "g2g4", "d8h4")
        ok(act(client, create(client), {"type": "resign"}))
    assert fake_models["chat"].invoke.call_count == 0


def test_losing_a_queen_is_noticed_in_the_users_language(local_client, engine):
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "hindi"})
        match = play(client, engine, create(client, "maa"), "e2e4", "e7e5", "d1h5", "a7a6", "h5h7", "h8h7")
    assert match["reaction"]["event"] == "chess_took_queen" and match["reaction"]["language"] == "hindi"
    assert match["reaction"]["companion"] == "maa" and match["reaction"]["seq"] == match["moves"][-1]["seq"]


def test_table_talk_knows_the_game(local_client, engine, fake_models):
    with local_client() as client:
        match = play(client, engine, create(client, "aarav"), "e2e4", "d7d5", "e4d5")
        answer = ok(client.post(f"/games/matches/{match['id']}/chat", json={
            "message": "Who is ahead?", "turn_id": "chat-turn-01",
            "history": [{"role": "assistant", "text": "Alright, game face on."}]}))
        after = read(client, match)
    prompt = str(fake_models["chat"].invoke.call_args)
    assert answer["reply"] and answer["remaining"] == 49 and len(answer["replies"]) == 1
    assert "Game: Chess against the user, difficulty Medium." in prompt
    assert "You are Aarav and play black; the user plays white." in prompt
    assert "Black has king e8; queen d8; rook a8 h8;" in prompt and "your turn" in prompt
    assert "the user played exd5 (taking a pawn)" in prompt and "you played d5" in prompt
    assert fake_models["chat"].invoke.call_count == 1
    assert after["version"] == match["version"] and after["position"] == match["position"]


def test_table_talk_only_carries_this_match(local_client, engine, fake_models):
    with local_client() as client:
        first, second = create(client, "aarav"), create(client, "aarav")
        ok(client.post(f"/games/matches/{first['id']}/chat", json={"message": "my secret is purple"}))
        ok(client.post("/chat", json={"persona": "friend", "message": "my other secret is orange"}))
        ok(client.post(f"/games/matches/{second['id']}/chat", json={"message": "hello"}))
        prompt = str(fake_models["chat"].invoke.call_args)
        wrong = client.post(f"/games/matches/{first['id']}/chat", json={"message": "hi", "companion": "maa"})
    assert "purple" not in prompt and "orange" not in prompt and "Read-only game state" in prompt
    assert wrong.status_code == 422 and wrong.json()["code"] == "not_at_table"


def test_a_mate_score_is_kept_small_when_saved(local_client, engine):
    engine.score = MATE - 3
    with local_client() as client:
        match = play(client, engine, create(client), "e2e4", "e7e5")
        state, _ = saved(client, match)
    assert state["analysis"]["score"] == 2000 and state["analysis"]["agrees"] is False
