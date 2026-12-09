"""The contract every game engine implements.

Engines are plain Python: no FastAPI, database, model provider or persona code.
They take and return JSON-serializable state dictionaries and never mutate the
state they are given, so the service layer can persist, version and replay them.
Seats are numbered from 0. Which seat is the human and which is a companion is
decided by the service layer, not by the engine.
"""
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
