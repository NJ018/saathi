"""Game engines JoySide AI can run. Add a new game by implementing app.games.base.GameEngine
and registering it here; the match service, API and statistics work with any engine."""
from app.games.base import GameEngine
from app.games.chess import Chess
from app.games.love_talk import LoveTalk
from app.games.ludo import Ludo
from app.games.quiz import QuizBattle
from app.games.tictactoe import TicTacToe
from app.games.truth_or_dare import TruthOrDare
from app.games.twenty_questions import TwentyQuestions
from app.games.would_you_rather import WouldYouRather

GAMES: dict[str, GameEngine] = {engine.key: engine for engine in (TicTacToe(), Ludo(), Chess(), QuizBattle(),
                                                                  TruthOrDare(), WouldYouRather(), TwentyQuestions(),
                                                                  LoveTalk())}


def get_engine(key: str) -> GameEngine:
    return GAMES[key]
