"""The contract every game engine implements.

Engines are plain Python: no FastAPI, database, model provider or persona code.
They take and return JSON-serializable state dictionaries and never mutate the
state they are given, so the service layer can persist, version and replay them.
Seats are numbered from 0. Which seat is the human and which is a companion is
decided by the service layer, not by the engine.
"""
from collections.abc import Callable
from dataclasses import dataclass
from random import Random
from typing import Any, Protocol


class IllegalMove(Exception):
    """A move or state the rules reject. `code` is stable and safe to show."""

    def __init__(self, code: str, detail: str):
        self.code = code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True)
class Level:
    """A difficulty level. Engines interpret their own parameters."""

    key: str
    label: str
    description: str


@dataclass(frozen=True)
class Outcome:
    finished: bool
    winner: int | None = None              # seat, or None for a draw or an unfinished game
    line: tuple[int, ...] | None = None    # winning cells, where the game has them
    ranking: tuple[int, ...] = ()          # seats in finishing order, where the game ranks everyone


@dataclass(frozen=True)
class Played:
    """The state after one move and the facts the rules can prove about that move.

    Facts drive companion reactions, so a reaction can only mention something
    that actually happened. Engines document the facts they emit.
    """

    state: dict
    move: Any
    seat: int
    facts: frozenset[str]
    # The stored, client-facing record of the move, for games where the move alone
    # doesn't say what happened (dice, captures). None means engine.action_for(move).
    event: dict | None = None


class GameEngine(Protocol):
    key: str
    name: str
    player_counts: tuple[int, ...]
    levels: dict[str, Level]

    def new_state(self, first_seat: int) -> dict:
        """A fresh position. States record the starting seat as state["first"]."""

    def marker(self, state: dict, seat: int) -> str:
        """The seat's piece or colour, such as "X"."""

    def validate_state(self, state: dict) -> dict:
        """Return the state if it is a reachable position, else raise IllegalMove."""

    def seat_to_move(self, state: dict) -> int | None: ...

    def legal_moves(self, state: dict) -> list: ...

    def parse_move(self, action: dict) -> Any:
        """Turn a client action into a move, or raise IllegalMove("invalid_move")."""

    def play(self, state: dict, seat: int, move: Any) -> Played: ...

    def outcome(self, state: dict) -> Outcome: ...

    def choose_move(self, state: dict, seat: int, level: str, style: str, rng: Random) -> Any:
        """The computer's move for `seat`. Must always be legal."""

    def action_for(self, move: Any) -> dict:
        """The stored, client-facing form of a move (the inverse of parse_move)."""

    def view(self, state: dict) -> dict:
        """The public, client-facing description of the position."""

    def describe(self, state: dict) -> str:
        """A short plain-text position for optional companion chat."""

    def describe_move(self, move: Any) -> str:
        """A few words naming a move, such as "the centre"."""


class TableEngine(GameEngine, Protocol):
    """Optional extras for dice games with two to four seats, such as Ludo.

    The service uses these only when `stepwise` is true: a turn is then several
    stored steps (roll, then move) and companions play through POST
    /companion-move instead of inside the user's own move. Two-player engines
    such as Tic-Tac-Toe don't implement any of this.
    """

    stepwise: bool
    colours: tuple[str, ...]
    event_window: int       # how many of the latest moves a response carries

    def start(self, first_seat: int, *, colour: str, levels: tuple[str | None, ...]) -> dict:
        """A fresh position. Seat 0 plays `colour`; `levels` has one entry per seat (None for the user)."""

    def level_for(self, state: dict, seat: int) -> str | None:
        """The difficulty of the companion in `seat`."""

    def with_chance(self, state: dict, seat: int, move: Any, roll_die: Callable[[], int]) -> Any:
        """Roll for a move that needs a die, if `seat` may roll now. Other moves are returned unchanged."""

    def describe_event(self, event: dict) -> str:
        """A few words for a stored step, such as "rolled a 4"."""

    def reaction(self, steps: list[Played], companions: dict[int, str], outcome: Outcome, commentary: dict,
                 version: int, rng: Random) -> tuple[str | None, str | None, int | None]:
        """(character, event, index in `steps`) for the one moment worth a line, or (None, None, None)."""


class ThinkingEngine(GameEngine, Protocol):
    """Optional extras for games where choosing the companion's move takes real time, such as Chess.

    The service uses these only when `thinks` is true. The user's move is then saved by itself and
    the companion plays through POST /companion-move: the service asks `search_for` what to look
    into, has that done while no database transaction is open, and gives the answer to `choose`.
    """

    thinks: bool
    event_window: int

    def search_for(self, state: dict, seat: int, level: str) -> Any | None:
        """What to look into before `seat` moves, or None when there is nothing to decide."""

    def choose(self, state: dict, seat: int, level: str, style: str, candidates: list, rng: Random) -> Any: ...

    def preview(self, state: dict) -> dict:
        """The position as a list of matches shows it."""

    def describe_event(self, event: dict) -> str: ...

    def reaction(self, steps: list[Played], companions: dict[int, str], outcome: Outcome, commentary: dict,
                 version: int, rng: Random) -> tuple[str | None, str | None, int | None]: ...


def is_stepwise(engine: GameEngine) -> bool:
    return getattr(engine, "stepwise", False)


def is_thinking(engine: GameEngine) -> bool:
    return getattr(engine, "thinks", False)
