"""Chess with the real Stockfish, through the real API. Not part of the normal test run, which needs no engine:

    bash scripts/install_stockfish.sh
    python -m pytest tests/smoke_chess.py

It uses the engine in backend/.engines, or a `stockfish` on PATH.
"""
import asyncio
import io
import time
from random import Random
from uuid import uuid4

import chess
import chess.pgn
import pytest

from app.config import settings
from app.games import GAMES
from app.games.chess import rules
from app.games.chess.strategies import LEVELS, STYLES, Search
from app.services import games as service
from app.services import stockfish

game = GAMES["chess"]


@pytest.fixture(autouse=True)
def real_engine(monkeypatch):
    monkeypatch.setattr(settings, "chess_engine_path", "")
    monkeypatch.setattr(settings, "rate_limits_enabled", False)
    assert stockfish.find_binary(), "Stockfish isn't installed: run scripts/install_stockfish.sh"


def on_a_pool(work):
    """Run `work(pool)` on a pool of its own, and stop its engines afterwards."""
    async def run():
        pool = stockfish.Pool()
        try:
            return await work(pool)
        finally:
            await pool.close()
    return asyncio.run(run())


def search(fen=chess.STARTING_FEN, nodes=20_000, lines=3, **options):
    return Search(fen, (), nodes, lines, **options)


def test_the_engine_is_stockfish_and_takes_our_settings():
    async def identify(pool):
        await pool.search(search())
        return pool._idle[0]
    engine = on_a_pool(identify)
    assert engine.id["name"].startswith("Stockfish")
    assert {"Threads", "Hash", "MultiPV", "UCI_LimitStrength", "UCI_Elo"} <= set(engine.options)


@pytest.mark.parametrize("level", list(LEVELS))
def test_each_level_answers_in_time_with_legal_moves(level):
    middlegame = "r1bq1rk1/pp2bppp/2n1pn2/3p4/2PP4/2N1PN2/PP3PPP/R1BQKB1R w KQ - 0 8"
    async def think(pool):
        await pool.search(search())          # starting up isn't part of a turn
        began = time.monotonic()
        wanted = game.search_for(rules.new_state(0, middlegame), 0, level)
        return await pool.search(wanted), time.monotonic() - began
    candidates, took = on_a_pool(think)
    legal = {move.uci() for move in chess.Board(middlegame).legal_moves}
    assert 1 < len(candidates) <= LEVELS[level].lines and {candidate.uci for candidate in candidates} <= legal
    assert [candidate.score for candidate in candidates] == sorted((candidate.score for candidate in candidates), reverse=True)
    assert took < settings.chess_engine_move_seconds + stockfish.GRACE
    print(f"{level}: {took * 1000:.0f} ms, {len(candidates)} moves")


@pytest.mark.parametrize("style", list(STYLES))
def test_a_mate_in_one_is_played(style):
    state = rules.new_state(1, "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")

    async def find(pool):
        return await pool.search(game.search_for(state, 1, "expert"))
    candidates = on_a_pool(find)
    assert game.choose(state, 1, "expert", style, candidates, Random(1)).uci == "d1d8"


def test_searches_can_run_at_once_and_share_the_engine():
    async def many(pool):
        found = await asyncio.gather(*(pool.search(search(nodes=50_000)) for _ in range(6)))
        return found, len(pool._idle)
    found, engines = on_a_pool(many)
    assert all(found) and engines == settings.chess_engine_processes


def test_a_killed_engine_is_replaced():
    async def crash(pool):
        await pool.search(search())
        pool._idle[0].transport.kill()
        await asyncio.sleep(0.2)
        return await pool.search(search())
    assert on_a_pool(crash)


def test_no_engine_is_left_running():
    async def use(pool):
        await pool.search(search())
        return pool._idle[0].transport
    assert on_a_pool(use).get_returncode() is not None


@pytest.mark.parametrize("first", ["human", "companion"])
def test_a_whole_game_through_the_api(local_client, monkeypatch, first):
    """A beginner (moves at random) against a Hard companion, to whatever end it comes to."""
    monkeypatch.setattr(service, "new_rng", lambda: Random(3))
    rng = Random(11)
    with local_client() as client:
        client.put("/profile", json={"preferred_name": "Asha", "age": 30, "preferred_language": "english"})
        response = client.post("/games/matches", json={"game": "chess", "companion": "papa", "difficulty": "hard",
                                                       "first": first, "request_id": uuid4().hex})
        match = response.json()
        assert response.status_code == 201, response.text
        path = f"/games/matches/{match['id']}"
        for _ in range(300):
            if match["status"] != "active":
                break
            if match["turn"] == "human":
                uci = rng.choice(match["legal_moves"])["uci"]
                response = client.post(f"{path}/moves", json={"action": {"uci": uci}, "version": match["version"],
                                                              "action_id": uuid4().hex})
            else:
                response = client.post(f"{path}/companion-move", json={"version": match["version"]})
            assert response.status_code == 200, response.text
            match = response.json()
        assert (match["status"], match["outcome"], match["position"]["result"]) == ("completed", "loss", "checkmate")
        assert client.get("/games/stats?game=chess").json()["losses"] == 1
        pgn = client.get(f"{path}/pgn").json()["pgn"]
    recorded = chess.pgn.read_game(io.StringIO(pgn))
    assert recorded.end().board().fen() == match["position"]["fen"] and not recorded.errors
