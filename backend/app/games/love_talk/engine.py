"""Love Talk as a TalkingEngine: the rules in rules.py behind the shared engine contract, with Would You
Rather's hidden-choice steps, for the user and their partner companion."""
from random import Random
from typing import Any

from app.games.base import IllegalMove, Level, Outcome, Played
from app.games.love_talk import rules


class LoveTalk:
    key = "love-talk"
    name = "Love Talk"
    player_counts = (2,)
    # No difficulty: one level, never shown.
    levels = {"standard": Level("standard", "Standard", "No scores and no right answers.")}
    modes = rules.MODES
    talks = True
    event_window = 60

    # --- The shared contract -------------------------------------------------------------

    def new_state(self, first_seat: int) -> dict:
        raise IllegalMove("invalid_setup", "Love Talk is set up with your partner and a mode.")

    def begin(self, companions: list[str], language: str, now: int, options: dict | None = None) -> dict:
        return rules.new_state(companions, language, (options or {}).get("mode"), now)

    def options_of(self, state: dict) -> dict:
        return {"mode": state["mode"]}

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
        raise IllegalMove("invalid_move", "Love Talk moves need the match's context.")

    def outcome(self, state: dict) -> Outcome:
        # Nobody wins Love Talk.
        return Outcome(finished=bool(state.get("ended")))

    def choose_move(self, state, seat, level, style, rng):
        raise IllegalMove("invalid_move", "Your partner chooses through the conversation in Love Talk.")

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
        return f"Love Talk, round {turn['number'] if turn else 0}"

    def describe_move(self, move: Any) -> str:
        return rules.stored(move, None)["type"]

    # --- Talking ---------------------------------------------------------------------------

    def act(self, state: dict, move: Any, context: rules.Context) -> Played:
        """The user's move. The partner's choice and lines it sets off wait for the service."""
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
                      {"type": "said", "role": pending["role"], "round": state["turn"]["number"], "chars": len(text)})

    def drop(self, state: dict) -> Played:
        pending = rules.step(state)
        after = rules.drop(state)
        return Played(after, None, pending["speaker"], frozenset(),
                      {"type": "dropped", "role": pending["role"], "round": state["turn"]["number"]})

    def erase(self, state: dict) -> dict:
        return rules.erase(state)

    # --- Choosing --------------------------------------------------------------------------

    def due(self, state: dict) -> list[int]:
        return rules.due(state)

    def reserve_vote(self, state: dict, seat: int) -> dict:
        return rules.reserve_vote(state, seat)

    def owes(self, state: dict, round_id: str, seat: int, tries: int) -> bool:
        return rules.owes(state, round_id, seat, tries)

    def voted(self, state: dict, seat: int, option: str | None, text: str, *, crisis: bool, rng: Random) -> Played:
        """The stored record keeps that the partner chose, never what or why."""
        after = rules.voted(state, seat, option, text, crisis=crisis)
        return Played(after, None, seat, frozenset({"crisis"} if crisis else ()),
                      {"type": "chose", "round": state["turn"]["number"], "chars": len(text)})

    def vote_failed(self, state: dict, seat: int) -> Played:
        return Played(rules.vote_failed(state, seat), None, seat, frozenset(),
                      {"type": "choice_failed", "round": state["turn"]["number"]})
