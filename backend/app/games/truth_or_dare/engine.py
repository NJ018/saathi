"""Truth or Dare as a TalkingEngine: the rules in rules.py behind the shared engine contract."""
from typing import Any

from app.games.base import IllegalMove, Level, Outcome, Played
from app.games.truth_or_dare import rules


class TruthOrDare:
    key = "truth-or-dare"
    name = "Truth or Dare"
    player_counts = (2, 3, 4)
    # No difficulty: one level, never shown.
    levels = {"standard": Level("standard", "Standard", "Everyone plays the same game.")}
    talks = True
    event_window = 60

    # --- The shared contract -------------------------------------------------------------

    def new_state(self, first_seat: int) -> dict:
        raise IllegalMove("invalid_setup", "Truth or Dare is set up with its companions.")

    def begin(self, companions: list[str], language: str, now: int, options: dict | None = None) -> dict:
        return rules.new_state(companions, language, now)

    def options_of(self, state: dict) -> dict:
        return {}

    def marker(self, state: dict, seat: int) -> str:
        return ""

    def validate_state(self, state: dict) -> dict:
        return rules.validate(state)

    def seat_to_move(self, state: dict) -> int | None:
        return rules.seat_to_move(state)

    def legal_moves(self, state: dict) -> list:
        return rules.moves_open(state)

    def parse_move(self, action: dict) -> Any:
        return rules.parse(action)

    def play(self, state: dict, seat: int, move: Any) -> Played:
        raise IllegalMove("invalid_move", "Truth or Dare moves need the match's context.")

    def outcome(self, state: dict) -> Outcome:
        # Nobody wins Truth or Dare.
        return Outcome(finished=bool(state.get("ended")))

    def choose_move(self, state, seat, level, style, rng):
        raise IllegalMove("invalid_move", "Companions don't make moves in Truth or Dare.")

    def action_for(self, move: Any) -> dict:
        return rules.stored(move, None)

    def view(self, state: dict) -> dict:
        return rules.view(state)

    def view_at(self, state: dict, now: int) -> dict:
        return rules.view(state, now)

    def preview(self, state: dict) -> dict:
        return rules.preview(state)

    def describe(self, state: dict) -> str:
        turn = state.get("turn")
        return f"Truth or Dare, turn {turn['number'] if turn else 0}"

    def describe_move(self, move: Any) -> str:
        return rules.stored(move, None)["type"]

    # --- Talking ---------------------------------------------------------------------------

    def act(self, state: dict, move: Any, context: rules.Context) -> Played:
        """The user's move. Model replies it sets up wait in `pending`."""
        after = rules.play(state, move, context)
        turn = after.get("turn")
        return Played(after, move, rules.USER, frozenset(), rules.stored(move, turn["number"] if turn else None))

    def pending(self, state: dict) -> dict | None:
        return rules.step(state)

    def reserve(self, state: dict) -> dict:
        return rules.reserve(state)

    def said(self, state: dict, text: str, *, crisis: bool = False, named: tuple[int, ...] = ()) -> Played:
        pending = rules.step(state)
        after = rules.said(state, text, crisis=crisis, named=named)
        return Played(after, None, pending["speaker"], frozenset({"crisis"} if crisis else ()),
                      {"type": "said", "role": pending["role"], "turn": state["turn"]["number"], "chars": len(text)})

    def drop(self, state: dict) -> Played:
        pending = rules.step(state)
        after = rules.drop(state)
        return Played(after, None, pending["speaker"], frozenset(),
                      {"type": "dropped", "role": pending["role"], "turn": state["turn"]["number"]})

    def erase(self, state: dict) -> dict:
        return rules.erase(state)
