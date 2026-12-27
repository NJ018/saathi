"""Ludo's saved position. Plain JSON, so matches store it in game_matches.state.

    schema   version of this layout (1)
    rules    version of the JoySide AI Ludo rules (1), see app.games.ludo.rules
    first    the seat that started
    colours  one colour per seat, in clockwise turn order; seat 0 is the user
    levels   one difficulty per seat (null for the user)
    tokens   progress of each seat's four tokens (app.games.ludo.board)
    turn     the seat to act, or null when the game is over
    phase    "roll", "move" (a die is waiting for a token) or "over"
    dice     the committed die while phase is "move", else null
    sixes    sixes rolled in a row this turn
    ranking  seats in finishing order
    stats    per seat: rolls, sixes, captures made and tokens lost
"""
from app.games.base import IllegalMove
from app.games.ludo.board import COLOURS, HOME, TOKENS, YARD, seat_colours

SCHEMA = RULES = 1
ROLL, MOVE, OVER = "roll", "move", "over"
STATS = ("rolls", "sixes", "captures", "lost")


def new_state(first: int, colour: str, levels: tuple[str | None, ...]) -> dict:
    seats = len(levels)
    if seats not in (2, 3, 4) or colour not in COLOURS or first not in range(seats):
        raise IllegalMove("invalid_state", "Ludo needs two to four seats.")
    return {"schema": SCHEMA, "rules": RULES, "first": first, "colours": list(seat_colours(colour, seats)),
            "levels": list(levels), "tokens": [[YARD] * TOKENS for _ in range(seats)], "turn": first, "phase": ROLL,
            "dice": None, "sixes": 0, "ranking": [], "stats": [dict.fromkeys(STATS, 0) for _ in range(seats)]}


def copy(state: dict) -> dict:
    """A copy that can be changed without touching the original's tokens, ranking or stats."""
    return {**state, "tokens": [list(row) for row in state["tokens"]], "ranking": list(state["ranking"]),
            "stats": [dict(row) for row in state["stats"]]}


def _whole(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _seat_list(value, seats: int) -> bool:
    return (isinstance(value, list) and all(_whole(seat, 0, seats - 1) for seat in value)
            and len(set(value)) == len(value))


def validate(state: dict) -> dict:
    """The state if it is well formed, else IllegalMove("invalid_state")."""
    try:
        seats = len(state["tokens"])
        ranking, turn, phase, dice = state["ranking"], state["turn"], state["phase"], state["dice"]
        done = {seat for seat in range(seats) if all(step == HOME for step in state["tokens"][seat])}
        ok = (state["schema"] == SCHEMA and state["rules"] == RULES and seats in (2, 3, 4)
              and _whole(state["first"], 0, seats - 1)
              and len(state["colours"]) == len(set(state["colours"])) == seats and set(state["colours"]) <= set(COLOURS)
              and len(state["levels"]) == seats and len(state["stats"]) == seats
              and all(len(row) == TOKENS and all(_whole(step, YARD, HOME) for step in row) for row in state["tokens"])
              and _seat_list(ranking, seats) and _whole(state["sixes"], 0, 2) and phase in (ROLL, MOVE, OVER))
        if ok and phase == OVER:
            ok = turn is None and dice is None and len(ranking) == seats and done >= set(ranking[:-1])
        elif ok:
            ok = (_whole(turn, 0, seats - 1) and turn not in ranking and set(ranking) == done
                  and (_whole(dice, 1, 6) if phase == MOVE else dice is None))
    except (KeyError, TypeError):
        ok = False
    if not ok:
        raise IllegalMove("invalid_state", "This saved board can't be read.")
    return state
