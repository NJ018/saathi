"""The Stockfish processes behind Chess companions, spoken to over UCI.

Processes start on first use, are shared by every match and are limited to
CHESS_ENGINE_PROCESSES, so a busy server queues searches and doesn't start more. A
search is given a position and a budget. Nothing a client types reaches the engine,
which runs without the server's environment and so never sees its secrets.

An engine that crashes is replaced once per search. One that stops answering is
killed. When neither helps the caller gets EngineUnavailable (503), never a move from
somewhere else. See docs/CHESS.md for installing the engine.
"""
import asyncio
import logging
import os
import shutil
import time
from pathlib import Path

import chess
import chess.engine

from app.config import settings
from app.core.errors import AppError
from app.core.logging import log_event
from app.games.chess.strategies import MATE, Candidate, Search

logger = logging.getLogger(__name__)

INSTALLED = Path(__file__).resolve().parents[2] / ".engines"
GRACE = 3       # seconds past its time limit before a silent engine counts as stuck


class EngineUnavailable(AppError):
    status_code = 503
    code = "chess_engine_unavailable"
    detail = "Your companion can't think of a move right now. Your game is saved, so try again in a moment."


class EngineMissing(EngineUnavailable):
    code = "chess_engine_missing"
    detail = "Chess isn't set up on this server yet."


class EngineBusy(EngineUnavailable):
    code = "chess_engine_busy"
    detail = "A lot of games are being played right now. Try again in a moment."


def find_binary() -> str | None:
    """CHESS_ENGINE_PATH if it is set, else the copy in backend/.engines, else one on PATH."""
    if settings.chess_engine_path:
        path = Path(settings.chess_engine_path).expanduser()
        return str(path) if path.is_file() and os.access(path, os.X_OK) else None
    here = sorted(path for path in INSTALLED.glob("stockfish*/stockfish") if os.access(path, os.X_OK))
    return str(here[-1]) if here else shutil.which("stockfish")


def ensure_installed() -> str:
    path = find_binary()
    if path is None:
        raise EngineMissing
    return path


def check_installed() -> None:
    """Say at startup if Chess can't be played. The rest of JoySide AI runs without it."""
    if find_binary() is None:
        logger.warning("chess_engine_missing: set CHESS_ENGINE_PATH or see docs/CHESS.md")


class Pool:
    def __init__(self):
        self._loop: asyncio.AbstractEventLoop | None = None
        self._idle: list[chess.engine.UciProtocol] = []
        self._free: asyncio.Semaphore | None = None

    def _slots(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._loop is not loop:
            # Processes belong to the event loop that started them.
            self._loop, self._idle = loop, []
            self._free = asyncio.Semaphore(settings.chess_engine_processes)
        return self._free

    async def search(self, wanted: Search) -> list[Candidate]:
        """The engine's best moves, strongest first."""
        path, slots, began = ensure_installed(), self._slots(), time.monotonic()
        try:
            async with asyncio.timeout(settings.chess_engine_wait_seconds):
                await slots.acquire()
        except TimeoutError:
            raise EngineBusy from None
        try:
            found = await self._search(path, wanted)
        finally:
            slots.release()
        log_event(logger, "chess_search", ms=round((time.monotonic() - began) * 1000), lines=len(found))
        return found

    async def _search(self, path: str, wanted: Search) -> list[Candidate]:
        for last_try in (False, True):
            engine = None
            try:
                engine = self._idle.pop() if self._idle and not last_try else await self._start(path)
                async with asyncio.timeout(settings.chess_engine_move_seconds + GRACE):
                    found = await self._analyse(engine, wanted)
            except TimeoutError:
                stop(engine)
                logger.error("chess_engine_stuck")
                raise EngineUnavailable from None
            except (chess.engine.EngineError, OSError) as error:
                stop(engine)
                logger.warning("chess_engine_failed: %s", type(error).__name__)
                if last_try:
                    raise EngineUnavailable from None
            except BaseException:
                # Cancelled, or a bug: either way the engine may still be busy with this search.
                stop(engine)
                raise
            else:
                self._idle.append(engine)
                return found

    async def _start(self, path: str) -> chess.engine.UciProtocol:
        async with asyncio.timeout(settings.chess_engine_start_seconds):
            _, engine = await chess.engine.popen_uci(path, env={})
            options = {"Threads": settings.chess_engine_threads, "Hash": settings.chess_engine_hash_mb}
            await engine.configure({name: fitted(engine, name, value) for name, value in options.items()
                                    if name in engine.options})
        log_event(logger, "chess_engine_started", engine=engine.id.get("name", "unknown"))
        return engine

    async def _analyse(self, engine: chess.engine.UciProtocol, wanted: Search) -> list[Candidate]:
        board = chess.Board(wanted.initial_fen)
        for uci in wanted.moves:
            board.push_uci(uci)
        limit = chess.engine.Limit(nodes=min(wanted.nodes, settings.chess_engine_max_nodes), depth=wanted.depth,
                                   time=settings.chess_engine_move_seconds)
        lines = wanted.lines if "MultiPV" in engine.options else None
        options = {}
        if wanted.elo and {"UCI_LimitStrength", "UCI_Elo"} <= set(engine.options):
            options = {"UCI_LimitStrength": True, "UCI_Elo": fitted(engine, "UCI_Elo", wanted.elo)}
        # A new game each time, so the answer doesn't depend on what was searched before.
        with await engine.analysis(board, limit, multipv=lines, game=object(), options=options,
                                   info=chess.engine.INFO_SCORE | chess.engine.INFO_PV) as analysis:
            best = await analysis.wait()
        found = {line["pv"][0].uci(): Candidate(line["pv"][0].uci(), line["score"].pov(board.turn).score(mate_score=MATE))
                 for line in reversed(analysis.multipv) if line.get("pv") and "score" in line}
        if options and best.move:
            # Holding back only changes the move it would play, not the scores.
            return [found.get(best.move.uci(), Candidate(best.move.uci(), 0))]
        if not found:
            raise chess.engine.EngineError("no scored moves")
        return sorted(found.values(), key=lambda candidate: -candidate.score)

    async def close(self) -> None:
        """Stop the idle engines, when the server shuts down."""
        engines, self._idle, self._loop = self._idle, [], None
        for engine in engines:
            try:
                async with asyncio.timeout(2):
                    await engine.quit()
            except (TimeoutError, chess.engine.EngineError, OSError):
                pass
            stop(engine)


def stop(engine: chess.engine.UciProtocol | None) -> None:
    if engine is not None and engine.transport is not None:
        engine.transport.close()     # also kills the process


def fitted(engine: chess.engine.UciProtocol, name: str, value: int) -> int:
    """The value, kept within what this engine accepts."""
    option = engine.options[name]
    low, high = option.min if option.min is not None else value, option.max if option.max is not None else value
    return max(low, min(high, value))


pool = Pool()
