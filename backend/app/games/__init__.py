"""Game engines Saathi can run. Add a new game by implementing app.games.base.GameEngine
and registering it here; the match service, API and statistics work with any engine."""
from app.games.base import GameEngine
from app.games.tictactoe import TicTacToe

GAMES: dict[str, GameEngine] = {engine.key: engine for engine in (TicTacToe(),)}


def get_engine(key: str) -> GameEngine:
    return GAMES[key]
