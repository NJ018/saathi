"""How companions choose a chess move: how strong (level) and what kind (style).

Stockfish scores the moves; this module picks one. A level says how hard the engine
looks, how far from the best move the companion may stray, and how often it misses
something. A style then tilts the choice among the moves that are left. Every choice
is a legal move the engine has scored, so a style never invents one, and on Expert
the margin is too thin for it to cost anything worth noticing.

Strength is set here and not with Stockfish's own Skill Level or UCI_Elo: those only
change the one move it would play itself, and say nothing about the alternatives a
style needs.
"""
from dataclasses import dataclass, field
from math import exp
from random import Random

import chess

from app.games.base import Level
from app.games.chess.rules import COLOURS, PIECE_VALUES

MATE = 100_000          # the score of a checkmate; a mate in n moves scores n less
DECIDED = 2_000         # beyond this, a score only says who is winning
CLEAR = 800             # beyond this, one side is simply winning and a slip changes little
SWING = 200             # centipawns: how far one move must shift the game to be worth a remark
OPENING_PLIES = 8
BOOK = 0.25             # how far anyone strays in the opening, next to later on. Even beginners know how to start
CENTRE = chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])
WIDE_CENTRE = chess.SquareSet(chess.BB_RANK_3 | chess.BB_RANK_4 | chess.BB_RANK_5 | chess.BB_RANK_6) & (
    chess.BB_FILE_C | chess.BB_FILE_D | chess.BB_FILE_E | chess.BB_FILE_F)


@dataclass(frozen=True)
class ChessLevel(Level):
    nodes: int = 0             # positions the engine may look at
    depth: int | None = None   # and how far ahead, where that is limited too
    lines: int = 1             # moves to compare
    window: int = 0            # centipawns a chosen move may fall short of the best
    heat: float = 1.0          # how readily the companion settles for less, in centipawns
    style: float = 0.0         # how much personality counts
    misses: float = 0.0        # chance of playing on without noticing a forced win or a threat of mate


LEVELS: dict[str, ChessLevel] = {level.key: level for level in (
    ChessLevel("easy", "Easy", "Still learning: misses things and gives pieces away.", nodes=8_000, depth=5,
               lines=40, window=900, heat=240, style=0.8, misses=0.6),
    ChessLevel("medium", "Medium", "Plays sensible moves, with a mistake now and then.", nodes=20_000, depth=7,
               lines=24, window=370, heat=130, style=0.8, misses=0.35),
    ChessLevel("hard", "Hard", "Plays well and seldom slips.", nodes=50_000, depth=10,
               lines=14, window=220, heat=80, style=0.7),
    ChessLevel("expert", "Expert", "JoySide AI's strongest play.", nodes=900_000, lines=4, window=12, heat=5,
               style=0.4),
)}


@dataclass(frozen=True)
class Style:
    """What a companion leans towards. Each weight applies to one of `features`."""

    likes: dict[str, float] = field(default_factory=dict)
    whim: float = 0.0          # a random taste for any move, fresh each time
    draw_margin: int = 20      # centipawns ahead at which the companion would still take a draw


STYLES: dict[str, Style] = {
    "attacker": Style({"attack": 1.0, "check": 0.4, "space": 0.5, "capture": 0.3, "trade": -0.2}, draw_margin=-60),
    "creative": Style({"activity": 0.6, "offer": 0.5, "centre": 0.3, "capture": 0.1}, whim=0.5, draw_margin=10),
    "tactician": Style({"attack": 0.8, "capture": 0.5, "check": 0.4, "offer": 0.4, "activity": 0.3}, draw_margin=-40),
    "strategist": Style({"centre": 0.6, "pawns": 0.8, "develop": 0.5, "shelter": 0.4, "offer": -0.4}, draw_margin=20),
    "classical": Style({"develop": 0.9, "centre": 0.7, "castle": 0.8, "king": 0.7, "trade": 0.3, "offer": -0.3},
                       draw_margin=30),
    "guardian": Style({"shelter": 1.0, "castle": 1.0, "trade": 0.4, "space": -0.3, "offer": -0.7}, draw_margin=60),
    "composed": Style({"activity": 0.4, "pawns": 0.4, "shelter": 0.4, "trade": 0.3, "centre": 0.3}, draw_margin=30),
    "challenger": Style({"attack": 0.7, "space": 0.6, "offer": 0.4, "capture": 0.3, "trade": -0.4}, draw_margin=-80),
    "wildcard": Style({"offer": 0.6, "check": 0.3, "space": 0.3, "activity": 0.2}, whim=0.9, draw_margin=20),
}


@dataclass(frozen=True)
class Search:
    """What to ask the engine. `elo` makes it hold back, for measuring levels against a known strength."""

    initial_fen: str
    moves: tuple[str, ...]
    nodes: int
    lines: int = 1
    depth: int | None = None
    elo: int | None = None


@dataclass(frozen=True)
class Candidate:
    """A move the engine looked at, scored in centipawns for the player making it."""

    uci: str
    score: int

    @property
    def mates(self) -> bool:
        return self.score > MATE - 1_000

    @property
    def is_mated(self) -> bool:
        return self.score < 1_000 - MATE


@dataclass(frozen=True)
class Choice:
    uci: str
    score: int
    best: int


def search_for(state: dict, level: ChessLevel) -> Search:
    return Search(state["initial_fen"], tuple(state["moves"]), level.nodes, level.lines, level.depth)


def features(board: chess.Board, move: chess.Move) -> dict[str, float]:
    """What a move is like, each roughly from -1 to 1. Only true things about the board: none of it is a judgement."""
    me, them = board.turn, not board.turn
    piece = board.piece_at(move.from_square)
    value = PIECE_VALUES[chess.piece_name(piece.piece_type)]
    taken = board.piece_at(move.to_square)
    enemy_king, own_king = board.king(them), board.king(me)
    endgame = sum(PIECE_VALUES[chess.piece_name(kind)] * len(board.pieces(kind, colour))
                  for colour in chess.COLORS for kind in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)) <= 20
    found = {"check": float(board.gives_check(move)), "castle": float(board.is_castling(move)),
             "centre": 1.0 if move.to_square in CENTRE else 0.4 if move.to_square in WIDE_CENTRE else 0.0}
    if taken:
        gained = PIECE_VALUES[chess.piece_name(taken.piece_type)]
        found["capture"] = gained / 9
        found["trade"] = float(gained == value or {gained, value} == {3})
    rank = chess.square_rank(move.to_square) if me == chess.WHITE else 7 - chess.square_rank(move.to_square)
    found["space"] = max(0, rank - 3) / 4 if piece.piece_type != chess.KING else 0.0
    home = 0 if me == chess.WHITE else 7
    if piece.piece_type in (chess.KNIGHT, chess.BISHOP) and len(board.move_stack) < 24:
        found["develop"] = float(chess.square_rank(move.from_square) == home != chess.square_rank(move.to_square))
    if piece.piece_type == chess.KING:
        if endgame:
            found["king"] = 1 - chess.square_distance(move.to_square, chess.E4 if me else chess.E5) / 5
        elif not board.is_castling(move):
            found["shelter"] = -1.0
    elif piece.piece_type == chess.PAWN:
        # Pawns in front of the king are its shelter.
        if not endgame and chess.square_distance(move.from_square, own_king) == 1:
            found["shelter"] = -0.6
        found["pawns"] = pawn_shape(board, move)
    cheapest = min((PIECE_VALUES[chess.piece_name(board.piece_type_at(square))]
                    for square in board.attackers(them, move.to_square)), default=None)
    if cheapest is not None and value - (PIECE_VALUES[chess.piece_name(taken.piece_type)] if taken else 0) > max(1, cheapest):
        found["offer"] = 1.0       # can be taken by something worth less
    before = board.attacks(move.from_square)
    board.push(move)
    after = board.attacks(move.to_square)
    board.pop()
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[enemy_king] | chess.BB_SQUARES[enemy_king])
    found["attack"] = max(-1.0, min(1.0, (len(after & zone) - len(before & zone)) / 3))
    found["activity"] = max(-1.0, min(1.0, (len(after) - len(before)) / 6))
    if board.is_castling(move):
        found["shelter"] = 1.0
    return found


def pawn_shape(board: chess.Board, move: chess.Move) -> float:
    """Whether a pawn move leaves healthier pawns: a passed pawn going forward, or doubled pawns behind it."""
    me = board.turn
    own = board.pieces(chess.PAWN, me)
    file = chess.square_file(move.to_square)
    ahead = range(chess.square_rank(move.to_square) + 1, 8) if me else range(chess.square_rank(move.to_square))
    blockers = board.pieces(chess.PAWN, not me)
    if not any(chess.square(near, rank) in blockers for rank in ahead for near in range(max(0, file - 1), min(7, file + 1) + 1)):
        return 1.0
    doubled = any(chess.square_file(square) == file and square != move.from_square for square in own)
    return -0.8 if doubled else 0.2


def taste(board: chess.Board, move: chess.Move, style: Style, rng: Random) -> float:
    found = features(board, move)
    return sum(weight * found.get(name, 0.0) for name, weight in style.likes.items()) + style.whim * rng.random()


def pick(board: chess.Board, candidates: list[Candidate], level: ChessLevel, style: str, rng: Random) -> Choice:
    """One of the candidates. Forced wins are taken and forced losses avoided, unless the level misses things."""
    best = max(candidate.score for candidate in candidates)
    top = next(candidate for candidate in candidates if candidate.score == best)
    missed = level.misses and rng.random() < level.misses
    if (top.mates and not missed) or (top.is_mated and not level.misses):
        return Choice(top.uci, top.score, best)
    room = BOOK if len(board.move_stack) < OPENING_PLIES else 1
    window, heat = level.window * room, level.heat * room
    pool = []
    for candidate in candidates:
        loss = best - candidate.score
        if candidate.is_mated and not top.is_mated:
            if not missed:
                continue
            loss = window             # walks into it, if nothing better tempts
        elif top.mates:
            loss = 0 if candidate.mates else min(window, max(0, DECIDED - candidate.score) / 10)
        if loss <= window:
            pool.append((candidate, loss))
    if len(pool) == 1:
        return Choice(pool[0][0].uci, pool[0][0].score, best)
    leaning = STYLES.get(style, STYLES["composed"])
    weights = [exp(-loss / heat + level.style * taste(board, chess.Move.from_uci(candidate.uci), leaning, rng))
               for candidate, loss in pool]
    chosen = rng.choices([candidate for candidate, _ in pool], weights=weights)[0]
    return Choice(chosen.uci, chosen.score, best)


def settled(score: int) -> int:
    return max(-DECIDED, min(DECIDED, score))


def would_draw(score: int, style: str) -> bool:
    """Whether the companion, standing this well, would agree to a draw."""
    return score <= STYLES.get(style, STYLES["composed"]).draw_margin


def pace(board: chess.Board, candidates: list[Candidate]) -> str:
    """How much thought a move looks like it took, for the length of the pause before it: forced, simple,
    normal or complex."""
    legal = board.legal_moves.count()
    if legal == 1:
        return "forced"
    if len(board.move_stack) < OPENING_PLIES or (board.is_check() and legal <= 3):
        return "simple"
    scores = sorted((settled(candidate.score) for candidate in candidates), reverse=True)
    if len(scores) > 1 and scores[0] - scores[1] >= 150:
        return "simple"             # one move stands out, such as taking a piece back
    if legal >= 25 and len(board.move_stack) >= 16 and len(scores) > 1 and scores[0] - scores[1] <= 25:
        return "complex"
    return "normal"


def balance(score: int, colour: chess.Color) -> str:
    """A score for the player of `colour`, in words for companion chat."""
    side, other = COLOURS[colour].capitalize(), COLOURS[not colour].capitalize()
    if abs(score) < 60:
        return "The game is about even"
    ahead = side if score > 0 else other
    return f"{ahead} is {'slightly better' if abs(score) < 150 else 'clearly better' if abs(score) < 400 else 'winning'}"
