"""The Stockfish adapter, against a small stand-in that speaks UCI. No real engine is needed."""
import asyncio
import stat
import sys

import chess
import pytest

from app.games.chess.strategies import MATE, Search
from app.services import stockfish
from app.services.stockfish import EngineBusy, EngineMissing, EngineUnavailable

ENGINE = r'''
import os, sys, time
mode, log, count = {mode!r}, {log!r}, {count!r}
with open(count, "a") as file:
    file.write("start\n")
starts = len(open(count).readlines())
def say(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()
if mode == "never starts":
    time.sleep(30)
for line in sys.stdin:
    line = line.strip()
    with open(log, "a") as file:
        file.write(line + "\n")
    if line == "uci":
        say("id name Pretendfish")
        if mode != "old":
            say("option name MultiPV type spin default 1 min 1 max 8")
        say("option name Threads type spin default 1 min 1 max 4")
        say("option name Hash type spin default 16 min 1 max 64")
        say("option name UCI_LimitStrength type check default false")
        say("option name UCI_Elo type spin default 1320 min 1320 max 3190")
        say("uciok")
    elif line == "isready":
        say("readyok")
    elif line.startswith("go"):
        if mode == "crashes" or (mode == "crashes once" and starts == 1):
            sys.exit(3)
        if mode == "hangs":
            time.sleep(30)
        if mode != "silent":
            say("info depth 3 multipv 1 score cp 20 nodes 900 pv e2e4 e7e5")
            say("info depth 4 multipv 1 score cp 35 nodes 1000 pv d2d4 d7d5")
            if mode != "old":
                say("info depth 4 multipv 2 score mate 3 nodes 1000 pv e2e4 e7e5")
                say("info depth 4 multipv 3 score mate -2 nodes 1000 pv f2f3 e7e5")
        say("environment" if os.environ.get("GROQ_API_KEY") else "info string ok")
        say("bestmove g1f3")
    elif line == "quit":
        break
'''
WANTED = Search(chess.STARTING_FEN, (), nodes=1_000, lines=3)


class Stand:
    """A stand-in engine, installed where the adapter will find it."""

    def __init__(self, folder):
        self.folder, self.path = folder, folder / "engine"
        self.log, self.count = folder / "log", folder / "count"

    def behaves(self, mode="well"):
        code = ENGINE
        for name, value in (("mode", mode), ("log", str(self.log)), ("count", str(self.count))):
            code = code.replace("{%s!r}" % name, repr(value))
        script = self.folder / "engine.py"
        script.write_text(code)
        self.path.write_text(f'#!/bin/sh\nexec "{sys.executable}" -I "{script}"\n')
        self.path.chmod(self.path.stat().st_mode | stat.S_IXUSR)
        return self

    @property
    def heard(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    @property
    def starts(self):
        return len(self.count.read_text().splitlines()) if self.count.exists() else 0


@pytest.fixture
def engine(tmp_path, monkeypatch):
    stand = Stand(tmp_path).behaves()
    monkeypatch.setattr(stockfish.settings, "chess_engine_path", str(stand.path))
    monkeypatch.setattr(stockfish.settings, "chess_engine_move_seconds", 2)
    monkeypatch.setattr(stockfish, "GRACE", 1)
    return stand


def run(*calls, pool=None):
    """Run calls on a fresh pool, one after another, and shut it down. Errors come back as results."""
    async def all_of_them():
        target = pool or stockfish.Pool()
        results = []
        try:
            for call in calls:
                try:
                    results.append(await call(target))
                except stockfish.AppError as error:
                    results.append(error)
        finally:
            await target.close()
            await asyncio.sleep(0.05)      # lets killed processes be collected
        return results if len(calls) > 1 else results[0]

    return asyncio.run(all_of_them())


def search(wanted=WANTED):
    return lambda pool: pool.search(wanted)


# --- Finding the engine -----------------------------------------------------------

def test_the_configured_path_is_used(engine):
    assert stockfish.find_binary() == str(engine.path) == stockfish.ensure_installed()


def test_a_wrong_path_is_not_quietly_replaced(engine, monkeypatch, tmp_path):
    monkeypatch.setattr(stockfish.settings, "chess_engine_path", str(tmp_path / "nothing"))
    monkeypatch.setattr(stockfish.shutil, "which", lambda name: "/usr/bin/stockfish")
    assert stockfish.find_binary() is None
    with pytest.raises(EngineMissing) as error:
        stockfish.ensure_installed()
    assert error.value.status_code == 503
    assert run(search()).code == "chess_engine_missing"


def test_a_file_that_cannot_run_is_not_an_engine(engine):
    engine.path.chmod(0o644)
    assert stockfish.find_binary() is None


def test_without_a_path_it_looks_in_the_project_then_on_path(engine, monkeypatch, tmp_path):
    monkeypatch.setattr(stockfish.settings, "chess_engine_path", "")
    monkeypatch.setattr(stockfish, "INSTALLED", tmp_path / ".engines")
    monkeypatch.setattr(stockfish.shutil, "which", lambda name: "/usr/bin/stockfish")
    assert stockfish.find_binary() == "/usr/bin/stockfish"
    for version in ("stockfish-18", "stockfish-19"):
        folder = tmp_path / ".engines" / version
        folder.mkdir(parents=True)
        (folder / "stockfish").write_text("")
        (folder / "stockfish").chmod(0o755)
    assert stockfish.find_binary().endswith("stockfish-19/stockfish")


def test_a_missing_engine_is_mentioned_at_startup(monkeypatch, caplog):
    stockfish.check_installed()
    assert "chess_engine_missing" in caplog.text
    caplog.clear()
    monkeypatch.setattr(stockfish, "find_binary", lambda: "/an/engine")
    stockfish.check_installed()
    assert caplog.text == ""


# --- Searching --------------------------------------------------------------------

def test_a_search_returns_scored_moves_best_first(engine):
    found = run(search())
    assert [(move.uci, move.score) for move in found] == [("e2e4", MATE - 3), ("d2d4", 35), ("f2f3", 2 - MATE)]
    assert found[0].mates and found[2].is_mated and not found[1].mates


def test_the_engine_is_given_the_game_and_a_budget(engine):
    run(search(Search(chess.STARTING_FEN, ("e2e4", "e7e5"), nodes=5_000, lines=3, depth=6)))
    assert "position startpos moves e2e4 e7e5" in engine.heard
    go = next(line for line in engine.heard if line.startswith("go"))
    assert "nodes 5000" in go and "depth 6" in go and "movetime 2000" in go
    assert "setoption name MultiPV value 3" in engine.heard
    assert engine.heard.index("ucinewgame") < engine.heard.index(go)


def test_no_search_may_pass_the_server_limit(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_max_nodes", 2_000)
    run(search(Search(chess.STARTING_FEN, (), nodes=10_000_000)))
    assert any("nodes 2000" in line for line in engine.heard)


def test_options_stay_within_what_the_engine_allows(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_threads", 2)
    monkeypatch.setattr(stockfish.settings, "chess_engine_hash_mb", 1024)
    run(search(Search(chess.STARTING_FEN, (), nodes=1_000, lines=3, elo=9000)))
    assert "setoption name Threads value 2" in engine.heard
    assert "setoption name Hash value 64" in engine.heard          # its maximum
    assert "setoption name UCI_Elo value 3190" in engine.heard     # so is this


def test_holding_back_uses_the_move_the_engine_would_play(engine):
    limited, full = run(search(Search(chess.STARTING_FEN, (), nodes=1_000, lines=3, elo=1500)), search())
    assert [move.uci for move in limited] == ["g1f3"] and full[0].uci == "e2e4"
    # And it goes back to full strength afterwards.
    strength = [line for line in engine.heard if "UCI_LimitStrength" in line]
    assert strength == ["setoption name UCI_LimitStrength value true", "setoption name UCI_LimitStrength value false"]


def test_an_engine_that_compares_nothing_still_gives_a_move(engine):
    engine.behaves("old")
    assert [move.uci for move in run(search())] == ["d2d4"]
    assert not any("MultiPV" in line for line in engine.heard)


def test_one_engine_serves_many_searches(engine):
    results = run(search(), search(), search())
    assert engine.starts == 1 and all(len(found) == 3 for found in results)
    assert engine.heard.count("ucinewgame") == 3 and engine.heard[-1] == "quit"


def test_the_engine_sees_none_of_the_servers_environment(engine, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "a-secret")
    run(search())
    assert engine.starts == 1
    env = engine.folder / "env"
    engine.path.write_text(f'#!/bin/sh\n/usr/bin/env > "{env}"\nexec "{sys.executable}" -I "{engine.folder}/engine.py"\n')
    run(search())
    assert "a-secret" not in env.read_text()


# --- When things go wrong ---------------------------------------------------------

def test_a_crash_is_retried_with_a_new_engine(engine):
    engine.behaves("crashes once")
    assert len(run(search())) == 3 and engine.starts == 2


def test_an_engine_that_keeps_crashing_is_reported(engine):
    engine.behaves("crashes")
    error = run(search())
    assert isinstance(error, EngineUnavailable) and error.status_code == 503 and engine.starts == 2


def test_an_engine_that_hangs_is_killed_and_reported(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_move_seconds", 0.1)
    monkeypatch.setattr(stockfish, "GRACE", 0.2)
    engine.behaves("hangs")
    first, then = run(search(), search())
    assert isinstance(first, EngineUnavailable) and isinstance(then, EngineUnavailable)
    assert engine.starts == 2         # the stuck one isn't used again


def test_an_engine_that_never_starts_is_reported(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_start_seconds", 0.3)
    engine.behaves("never starts")
    assert isinstance(run(search()), EngineUnavailable)


def test_something_that_is_not_an_engine_is_reported(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_start_seconds", 1)
    engine.path.write_text("#!/bin/sh\nexit 0\n")
    assert isinstance(run(search()), EngineUnavailable)
    engine.path.write_text("not a program")
    assert isinstance(run(search()), EngineUnavailable)


def test_an_engine_with_nothing_to_say_is_reported(engine):
    engine.behaves("silent")
    assert isinstance(run(search()), EngineUnavailable)


def test_it_recovers_after_a_failure(engine):
    def mend(_pool):
        engine.behaves("well")
        return search()(_pool)

    engine.behaves("crashes")
    failed, mended = run(search(), mend)
    assert isinstance(failed, EngineUnavailable) and len(mended) == 3


def test_searches_wait_their_turn(engine):
    async def three(pool):
        return await asyncio.gather(*(pool.search(WANTED) for _ in range(3)))

    assert all(len(found) == 3 for found in run(three)) and engine.starts == 1


def test_more_processes_when_the_server_allows_them(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_processes", 2)

    async def three(pool):
        return await asyncio.gather(*(pool.search(WANTED) for _ in range(3)))

    run(three)
    assert engine.starts == 2


def test_a_full_queue_is_reported(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_wait_seconds", 0.1)
    monkeypatch.setattr(stockfish.settings, "chess_engine_move_seconds", 0.5)
    monkeypatch.setattr(stockfish, "GRACE", 0.3)
    engine.behaves("hangs")

    async def two(pool):
        return await asyncio.gather(pool.search(WANTED), pool.search(WANTED), return_exceptions=True)

    first, second = run(two)
    assert isinstance(first, EngineUnavailable) and isinstance(second, EngineBusy)


def test_a_cancelled_search_frees_its_place(engine):
    engine.behaves("hangs")

    async def cancel_then_search(pool):
        task = asyncio.create_task(pool.search(WANTED))
        while not any(line.startswith("go") for line in engine.heard):
            await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        engine.behaves("well")
        return await pool.search(WANTED)

    assert len(run(cancel_then_search)) == 3 and engine.starts == 2


def test_the_server_stays_responsive_while_the_engine_thinks(engine, monkeypatch):
    monkeypatch.setattr(stockfish.settings, "chess_engine_move_seconds", 0.3)
    monkeypatch.setattr(stockfish, "GRACE", 0.2)
    engine.behaves("hangs")

    async def count_ticks(pool):
        task, ticks = asyncio.create_task(pool.search(WANTED)), 0
        while not task.done():
            await asyncio.sleep(0.01)
            ticks += 1
        with pytest.raises(EngineUnavailable):
            task.result()
        return ticks

    assert run(count_ticks) > 20


def test_a_pool_can_be_used_again_after_closing(engine):
    pool = stockfish.Pool()
    assert len(run(search(), pool=pool)) == 3 and len(run(search(), pool=pool)) == 3
    assert engine.starts == 2
