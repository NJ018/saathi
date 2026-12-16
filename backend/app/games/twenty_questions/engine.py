"""20 Questions as a TalkingEngine: the rules in rules.py behind the shared engine contract, plus the
requests only this game has: the companion's question or guess, and its answer about its own secret.

A match saved under the old one-host rules (legacy.py) is only shown, listed and ended."""
from typing import Any

from app.games.base import IllegalMove, Level, Outcome, Played
from app.games.twenty_questions import legacy, rules

OLD_RULES = "This game was saved under the old 20 Questions rules and can't be continued. End it and start a new one."


class TwentyQuestions:
    key = "20-questions"
    name = "20 Questions"
    player_counts = (2,)
    # No difficulty: one level, never shown.
    levels = {"standard": Level("standard", "Standard", "You and your companion each have twenty attempts.")}
    categories = (rules.SURPRISE, *rules.CATEGORIES)
    talks = True
    event_window = 60

    # --- The shared contract -------------------------------------------------------------

    def new_state(self, first_seat: int) -> dict:
        raise IllegalMove("invalid_setup", "20 Questions is set up with its companion.")

    def begin(self, companions: list[str], language: str, now: int, options: dict | None = None) -> dict:
        return rules.new_state(companions, language, now, options or {})

    def options_of(self, state: dict) -> dict:
        """A rematch keeps the category choice (drawn again if it was a surprise). Both secrets are new: the
        user chooses theirs again."""
        if legacy.is_legacy(state):
            category = (state.get("setup") or {}).get("category")
            return {"category": category if category in rules.CATEGORIES else rules.SURPRISE}
        return {"category": state["setup"]["category"]}

    def marker(self, state: dict, seat: int) -> str:
        return ""

    def validate_state(self, state: dict) -> dict:
        return state if legacy.is_legacy(state) else rules.validate(state)

    def seat_to_move(self, state: dict) -> int | None:
        if legacy.is_legacy(state):
            return None if state.get("ended") else rules.USER
        return rules.seat_to_move(state)

    def legal_moves(self, state: dict) -> list:
        return legacy.moves(state) if legacy.is_legacy(state) else rules.moves_open(state)

    def parse_move(self, action: dict) -> Any:
        return rules.parse(action)

    def play(self, state: dict, seat: int, move: Any) -> Played:
        raise IllegalMove("invalid_move", "20 Questions moves need the match's context.")

    def outcome(self, state: dict) -> Outcome:
        winner = None if legacy.is_legacy(state) else state.get("winner")
        return Outcome(finished=bool(state.get("ended")), winner=winner)

    def result(self, state: dict) -> str | None:
        """The match's outcome for the user: "win", "loss" or "draw", or None for a game stopped early or one
        played under the old rules, where nobody won."""
        found = None if legacy.is_legacy(state) else state.get("result")
        return found if found in (rules.WIN, rules.LOSS, rules.DRAW) else None

    def choose_move(self, state, seat, level, style, rng):
        raise IllegalMove("invalid_move", "The companion plays through the conversation in 20 Questions.")

    def action_for(self, move: Any) -> dict:
        return rules.stored(move, None)

    def view(self, state: dict) -> dict:
        return legacy.view(state) if legacy.is_legacy(state) else rules.view(state)

    def view_at(self, state: dict, now: int) -> dict:
        return legacy.view(state, now) if legacy.is_legacy(state) else rules.view(state, now)

    def preview(self, state: dict) -> dict:
        return legacy.preview(state) if legacy.is_legacy(state) else rules.preview(state)

    def describe(self, state: dict) -> str:
        if legacy.is_legacy(state):
            return "20 Questions under the old rules"
        return (f"20 Questions, the user {state['attempts'][rules.USER]} and the companion "
                f"{state['attempts'][rules.COMPANION]} of {state['max_attempts']} attempts used")

    def describe_move(self, move: Any) -> str:
        return rules.stored(move, None)["type"]

    # --- Talking ---------------------------------------------------------------------------

    def act(self, state: dict, move: Any, context: rules.Context) -> Played:
        """The user's move. Requests it sets off wait for the service."""
        if legacy.is_legacy(state):
            if not isinstance(move, rules.End) or state.get("ended"):
                raise IllegalMove("old_rules", OLD_RULES)
            return Played(legacy.end(state, context.now), move, rules.USER, frozenset(), {"type": "end"})
        after = rules.play(state, move, context)
        turn = state.get("turn")
        return Played(after, move, rules.USER, frozenset(), rules.stored(move, turn["number"] if turn else None))

    def pending(self, state: dict) -> dict | None:
        return None if legacy.is_legacy(state) else rules.step(state)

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
        return legacy.erase(state) if legacy.is_legacy(state) else rules.erase(state)

    # --- The companion's turn and its answers ------------------------------------------------

    def owed(self, state: dict) -> dict | None:
        return None if legacy.is_legacy(state) else rules.owed(state)

    def reserve_request(self, state: dict, kind: str) -> dict:
        return rules.reserve_request(state, kind)

    def owes(self, state: dict, turn_id: str, kind: str, tries: int) -> bool:
        return not legacy.is_legacy(state) and rules.owes(state, turn_id, kind, tries)

    def acted(self, state: dict, fields: dict, text: str, *, crisis: bool, context: rules.Context) -> Played:
        """The stored record keeps what kind of action it was, never its words."""
        turn = state["turn"]
        after = rules.acted(state, fields, text, crisis=crisis, context=context)
        return Played(after, None, rules.COMPANION, frozenset({"crisis"} if crisis else ()),
                      {"type": "acted", "kind": None if crisis else fields.get("action_type"),
                       "turn": turn["number"], "chars": len(text)})

    def host_said(self, state: dict, answer: str, text: str, *, crisis: bool, context: rules.Context) -> Played:
        turn = state["turn"]
        after = rules.host_said(state, answer, text, crisis=crisis, context=context)
        return Played(after, None, rules.COMPANION, frozenset({"crisis"} if crisis else ()),
                      {"type": "host_answered", "answer": None if crisis else answer, "turn": turn["number"]})

    def request_failed(self, state: dict, kind: str) -> Played:
        turn = state["turn"]
        return Played(rules.request_failed(state), None, rules.COMPANION, frozenset(),
                      {"type": "request_failed", "kind": kind, "turn": turn["number"]})
