"""Ludo as a JoySide AI game engine: the rules, levels and reactions behind one interface."""
from collections.abc import Callable
from dataclasses import dataclass
from random import Random

from app.games.base import IllegalMove, Outcome, Played
from app.games.ludo import commentary, rules, strategies
from app.games.ludo import state as position
from app.games.ludo.board import COLOURS, HOME, LAST_ON_TRACK, YARD


@dataclass(frozen=True)
class Roll:
    """Roll the die. The client asks for a roll; only the server fills in `die`."""

    die: int | None = None


@dataclass(frozen=True)
class MoveToken:
    token: int


class Ludo:
    key = "ludo"
    name = "Ludo"
    player_counts = (2, 3, 4)
    levels = strategies.LEVELS
    colours = COLOURS
    stepwise = True
    event_window = 40

    def new_state(self, first_seat: int) -> dict:
        return self.start(first_seat, colour=COLOURS[0], levels=(None, "medium"))

    def start(self, first_seat: int, *, colour: str, levels: tuple[str | None, ...]) -> dict:
        return position.new_state(first_seat, colour, levels)

    def validate_state(self, state: dict) -> dict:
        return position.validate(state)

    def marker(self, state: dict, seat: int) -> str:
        return state["colours"][seat]

    def level_for(self, state: dict, seat: int) -> str | None:
        return state["levels"][seat]

    def seat_to_move(self, state: dict) -> int | None:
        return state["turn"]

    def legal_moves(self, state: dict) -> list[dict]:
        if state["phase"] == position.ROLL:
            return [{"type": "roll"}]
        return [{"type": "move", "token": token} for token in rules.legal_tokens(state)]

    def parse_move(self, action: dict) -> Roll | MoveToken:
        kind = action.get("type") if isinstance(action, dict) else None
        if kind == "roll":
            return Roll()
        token = action.get("token") if kind == "move" else None
        if isinstance(token, bool) or token not in (0, 1, 2, 3):
            raise IllegalMove("invalid_move", "Roll the dice or choose a token from 0 to 3.")
        return MoveToken(token)

    def with_chance(self, state: dict, seat: int, move: Roll | MoveToken,
                    roll_die: Callable[[], int]) -> Roll | MoveToken:
        may_roll = isinstance(move, Roll) and state["phase"] == position.ROLL and state["turn"] == seat
        return Roll(roll_die()) if may_roll else move

    def play(self, state: dict, seat: int, move: Roll | MoveToken) -> Played:
        if isinstance(move, Roll):
            return rules.roll(state, seat, move.die, move)
        return rules.move(state, seat, move.token, move)

    def outcome(self, state: dict) -> Outcome:
        ranking = tuple(state["ranking"])
        if state["phase"] == position.OVER:
            return Outcome(True, ranking[0], ranking=ranking)
        return Outcome(False, ranking=ranking)

    def choose_move(self, state: dict, seat: int, level: str, style: str, rng: Random) -> Roll | MoveToken:
        """A companion's next step: a roll, or the token it picks for the die already rolled."""
        state = position.validate(state)
        if seat != state["turn"]:
            raise IllegalMove("not_your_turn", "It isn't this player's turn.")
        if level not in self.levels:
            raise IllegalMove("invalid_level", "Unknown difficulty.")
        if state["phase"] == position.ROLL:
            return Roll()
        return MoveToken(strategies.choose(state, seat, self.levels[level], style, rng))

    def action_for(self, move: Roll | MoveToken) -> dict:
        return {"type": "roll"} if isinstance(move, Roll) else {"type": "move", "token": move.token}

    def view(self, state: dict) -> dict:
        return {key: state[key] for key in ("rules", "colours", "levels", "tokens", "turn", "phase", "dice", "sixes",
                                            "ranking", "stats")} | {"legal_tokens": rules.legal_tokens(state)}

    def describe(self, state: dict) -> str:
        return "Board: " + "; ".join(
            f"{colour} has {row.count(HOME)} home, {sum(step > LAST_ON_TRACK for step in row) - row.count(HOME)} in its "
            f"home lane, {sum(0 <= step <= LAST_ON_TRACK for step in row)} on the track and {row.count(YARD)} in the yard"
            for colour, row in zip(state["colours"], state["tokens"], strict=True))

    def describe_move(self, move: Roll | MoveToken) -> str:
        return "a roll" if isinstance(move, Roll) else f"token {move.token + 1}"

    def describe_event(self, event: dict) -> str:
        if event["type"] == "roll":
            return f"rolled a {event['value']}" + {"no_move": " and couldn't move",
                                                   "third_six": ", a third six, and lost the turn"}.get(event["result"], "")
        did = "brought a token out" if event["from"] == YARD else "moved a token"
        if event.get("captured"):
            did += " and captured one"
        return did + (" home" if event.get("home") else "")

    def reaction(self, steps: list[Played], companions: dict[int, str], outcome: Outcome, record: dict, version: int,
                 rng: Random) -> tuple[str | None, str | None, int | None]:
        return commentary.choose(steps, companions, outcome, record, version, rng)
