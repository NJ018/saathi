"""Tic-Tac-Toe rules and computer opponents, written from scratch.

The board is a 9-character string read row by row: "X", "O" or "." for an empty
square. Cells are numbered 0-8:

    0 | 1 | 2
    3 | 4 | 5
    6 | 7 | 8

X always moves first, so the seat that starts plays X. State is
{"schema": 1, "board": ".........", "first": <seat>} for seats 0 and 1.

Facts emitted by `play` (used for companion reactions):
  opening     the move was the first of the game
  first_move  the mover's first mark of the game
  blocked     the mover took a square where the opponent would have completed a line
  threat      after the move, the mover can complete a line next turn
  fork        after the move, the mover can complete a line in two different squares
  win / draw  the move ended the game
"""
from dataclasses import dataclass
from functools import lru_cache
from random import Random

from app.games.base import IllegalMove, Level, Outcome, Played

SIZE = 9
EMPTY = "."
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
CENTRE, CORNERS, EDGES = 4, (0, 2, 6, 8), (1, 3, 5, 7)
CELL_NAMES = ("the top left", "the top middle", "the top right", "the middle left", "the centre",
              "the middle right", "the bottom left", "the bottom middle", "the bottom right")
# A win scores WIN minus the number of filled squares when it happens, a loss the
# negative of that, so faster wins and slower losses score higher. Every result
# depends only on the board, which lets the search memoize positions.
WIN = 10


@dataclass(frozen=True)
class TicTacToeLevel(Level):
    random_only: bool = False      # any open square, no lookahead
    search: bool = False           # plan with Minimax
    win_chance: float = 0.0        # heuristic levels: chance to take an immediate win
    block_chance: float = 0.0      # heuristic levels: chance to block an immediate loss
    mistake_chance: float = 0.0    # search levels: chance to play a worse move on purpose


LEVELS: dict[str, TicTacToeLevel] = {level.key: level for level in (
    TicTacToeLevel("beginner", "Beginner", "Plays any open square, with no planning.", random_only=True),
    TicTacToeLevel("easy", "Easy", "Takes a winning square, sometimes blocks yours, and likes good squares.",
                   win_chance=1.0, block_chance=0.5),
    TicTacToeLevel("medium", "Medium", "Plans ahead, but slips up now and then.", search=True, mistake_chance=0.25),
    TicTacToeLevel("hard", "Hard", "Plays perfectly. The best you can get is a draw.", search=True),
)}

# How much each square appeals before any style: centre, then corners, then edges.
POSITION = tuple(3 if cell == CENTRE else 2 if cell in CORNERS else 1 for cell in range(SIZE))
# Playing styles only weight a choice between moves a level already allows. On
# Hard they choose among equally optimal moves, so they never weaken play.
STYLES: dict[str, tuple[tuple[float, ...], float]] = {
    # style: (weight per square, bonus per line the move sets up)
    "balanced": ((1,) * SIZE, 0),
    "corners": (tuple(3 if cell in CORNERS else 1 for cell in range(SIZE)), 0),
    "centre": (tuple(4 if cell == CENTRE else 1 for cell in range(SIZE)), 0),
    "edges": (tuple(3 if cell in EDGES else 1 for cell in range(SIZE)), 0),
    "attacking": ((1,) * SIZE, 2),
}


def other(marker: str) -> str:
    return "O" if marker == "X" else "X"


def to_move(board: str) -> str:
    return "X" if board.count("X") == board.count("O") else "O"


def empty_cells(board: str) -> list[int]:
    return [cell for cell in range(SIZE) if board[cell] == EMPTY]


def place(board: str, cell: int, marker: str) -> str:
    return board[:cell] + marker + board[cell + 1:]


def completed_lines(board: str) -> list[tuple[int, ...]]:
    return [line for line in LINES if board[line[0]] != EMPTY and board[line[0]] == board[line[1]] == board[line[2]]]


def line_winner(board: str) -> tuple[str, tuple[int, ...]] | None:
    """The winning marker and every square in its completed lines, or None."""
    lines = completed_lines(board)
    if not lines:
        return None
    return board[lines[0][0]], tuple(sorted({cell for line in lines for cell in line}))


def winning_cells(board: str, marker: str) -> list[int]:
    """Open squares where `marker` would complete a line right away."""
    return [cell for cell in empty_cells(board) if line_winner(place(board, cell, marker))]


@lru_cache(maxsize=None)
def minimax(board: str, me: str) -> int:
    """Value of `board` for `me`, assuming both players play perfectly from here.

    Recursively tries every open square for whoever is to move: `me` takes the
    highest-scoring reply and the opponent the lowest. Strings are immutable, so
    the search never changes the caller's board.
    """
    won = line_winner(board)
    filled = SIZE - board.count(EMPTY)
    if won:
        return WIN - filled if won[0] == me else filled - WIN
    if filled == SIZE:
        return 0
    turn = to_move(board)
    scores = [minimax(place(board, cell, turn), me) for cell in empty_cells(board)]
    return max(scores) if turn == me else min(scores)


def scored_moves(board: str, me: str) -> dict[int, int]:
    return {cell: minimax(place(board, cell, me), me) for cell in empty_cells(board)}


def best_moves(board: str, me: str) -> tuple[int, list[int]]:
    """The best achievable score for `me` (to move) and every square that achieves it."""
    scores = scored_moves(board, me)
    best = max(scores.values())
    return best, [cell for cell, score in scores.items() if score == best]


def style_weight(board: str, cell: int, me: str, style: str) -> float:
    weights, bonus = STYLES.get(style, STYLES["balanced"])
    weight = POSITION[cell] * weights[cell]
    if bonus:
        weight *= 1 + bonus * len(winning_cells(place(board, cell, me), me))
    return weight


def styled_choice(board: str, me: str, cells: list[int], style: str, rng: Random) -> int:
    """A weighted random pick that favours the style's squares. Always one of `cells`."""
    if len(cells) == 1:
        return cells[0]
    return rng.choices(cells, weights=[style_weight(board, cell, me, style) for cell in cells])[0]


def pick_move(board: str, me: str, level: TicTacToeLevel, style: str, rng: Random) -> int:
    moves = empty_cells(board)
    if level.random_only:
        return rng.choice(moves)
    if level.search:
        scores = scored_moves(board, me)
        best = max(scores.values())
        if level.mistake_chance and rng.random() < level.mistake_chance:
            worse = [cell for cell in moves if scores[cell] < best]
            if worse:
                return rng.choice(worse)
        return styled_choice(board, me, [cell for cell in moves if scores[cell] == best], style, rng)
    wins = winning_cells(board, me)
    if wins and rng.random() < level.win_chance:
        return styled_choice(board, me, wins, style, rng)
    blocks = winning_cells(board, other(me))
    if blocks and rng.random() < level.block_chance:
        return styled_choice(board, me, blocks, style, rng)
    return styled_choice(board, me, moves, style, rng)


class TicTacToe:
    key = "tic-tac-toe"
    name = "Tic-Tac-Toe"
    player_counts = (2,)
    levels = LEVELS

    def new_state(self, first_seat: int) -> dict:
        if first_seat not in (0, 1):
            raise IllegalMove("invalid_state", "Tic-Tac-Toe has two seats.")
        return {"schema": 1, "board": EMPTY * SIZE, "first": first_seat}

    def validate_state(self, state: dict) -> dict:
        if not isinstance(state, dict):
            raise IllegalMove("invalid_state", "This saved board can't be read.")
        board, first = state.get("board"), state.get("first")
        if (state.get("schema") != 1 or not isinstance(board, str) or len(board) != SIZE
                or set(board) - {"X", "O", EMPTY} or first not in (0, 1) or isinstance(first, bool)):
            raise IllegalMove("invalid_state", "This saved board can't be read.")
        crosses, noughts = board.count("X"), board.count("O")
        if crosses - noughts not in (0, 1):
            raise IllegalMove("invalid_state", "This board has the wrong number of marks.")
        winners = {board[line[0]] for line in completed_lines(board)}
        if len(winners) > 1 or ("X" in winners and crosses == noughts) or ("O" in winners and crosses != noughts):
            raise IllegalMove("invalid_state", "This board can't be reached in a real game.")
        return state

    def marker(self, state: dict, seat: int) -> str:
        return "X" if seat == state["first"] else "O"

    def seat_to_move(self, state: dict) -> int | None:
        if self.outcome(state).finished:
            return None
        return state["first"] if to_move(state["board"]) == "X" else 1 - state["first"]

    def legal_moves(self, state: dict) -> list[int]:
        return [] if self.outcome(state).finished else empty_cells(state["board"])

    def parse_move(self, action: dict) -> int:
        cell = action.get("cell") if isinstance(action, dict) else None
        if not isinstance(cell, int) or isinstance(cell, bool) or not 0 <= cell < SIZE:
            raise IllegalMove("invalid_move", "Choose a square from 0 to 8.")
        return cell

    def play(self, state: dict, seat: int, move: int) -> Played:
        state = self.validate_state(state)
        cell = self.parse_move({"cell": move})
        if self.outcome(state).finished:
            raise IllegalMove("game_over", "This game has already finished.")
        if seat != self.seat_to_move(state):
            raise IllegalMove("not_your_turn", "It isn't this player's turn.")
        board = state["board"]
        if board[cell] != EMPTY:
            raise IllegalMove("cell_taken", "That square is already taken.")
        me = self.marker(state, seat)
        facts = set()
        if board == EMPTY * SIZE:
            facts.add("opening")
        if me not in board:
            facts.add("first_move")
        if cell in winning_cells(board, other(me)):
            facts.add("blocked")
        after = place(board, cell, me)
        if line_winner(after):
            facts.add("win")
        elif EMPTY not in after:
            facts.add("draw")
        else:
            threats = winning_cells(after, me)
            if threats:
                facts.add("threat")
            if len(threats) > 1:
                facts.add("fork")
        return Played({**state, "board": after}, cell, seat, frozenset(facts))

    def outcome(self, state: dict) -> Outcome:
        board = state["board"]
        won = line_winner(board)
        if won:
            marker, cells = won
            return Outcome(True, state["first"] if marker == "X" else 1 - state["first"], cells)
        return Outcome(EMPTY not in board)

    def choose_move(self, state: dict, seat: int, level: str, style: str, rng: Random) -> int:
        state = self.validate_state(state)
        if seat != self.seat_to_move(state):
            raise IllegalMove("not_your_turn", "It isn't this player's turn.")
        try:
            settings = LEVELS[level]
        except KeyError:
            raise IllegalMove("invalid_level", "Unknown difficulty.") from None
        return pick_move(state["board"], self.marker(state, seat), settings, style, rng)

    def action_for(self, move: int) -> dict:
        return {"cell": move}

    def view(self, state: dict) -> dict:
        return {"board": [None if mark == EMPTY else mark for mark in state["board"]]}

    def describe(self, state: dict) -> str:
        board = state["board"].replace(EMPTY, "·")
        return "Board rows, top to bottom: " + " / ".join(" ".join(board[row:row + 3]) for row in (0, 3, 6))

    def describe_move(self, move: int) -> str:
        return CELL_NAMES[move]
