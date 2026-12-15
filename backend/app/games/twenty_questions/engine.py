"""20 Questions as a TalkingEngine: the rules in rules.py behind the shared engine contract, plus the
requests only this game has: a guesser's question or guess, and a companion host's answer."""
from typing import Any

from app.games.base import IllegalMove, Level, Outcome, Played
from app.games.twenty_questions import bank, rules


class TwentyQuestions:
    key = "20-questions"
    name = "20 Questions"
    player_counts = (2, 3, 4)
    # No difficulty: one level, never shown.
    levels = {"standard": Level("standard", "Standard", "Everyone shares the same twenty attempts.")}
    categories = (bank.ANY, *bank.CATEGORIES)
    talks = True
    event_window = 60

    # --- The shared contract -------------------------------------------------------------

    def new_state(self, first_seat: int) -> dict:
        raise IllegalMove("invalid_setup", "20 Questions is set up with its companions.")

    def begin(self, companions: list[str], language: str, now: int, options: dict | None = None) -> dict:
        return rules.new_state(companions, language, now, options or {})

    def options_of(self, state: dict) -> dict:
        """A rematch keeps the mode, who hosts (drawn again if it was a surprise) and the category. A secret of
        the user's own is never repeated: they choose a new one."""
        setup = state["setup"]
        return {"mode": state["mode"], "host": setup["host"], "category": setup["category"],
                "from_bank": setup["from_bank"]}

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
        raise IllegalMove("invalid_move", "20 Questions moves need the match's context.")

    def outcome(self, state: dict) -> Outcome:
        # The team solves the mystery together or not at all: nobody wins against anyone.
        return Outcome(finished=bool(state.get("ended")))

    def choose_move(self, state, seat, level, style, rng):
        raise IllegalMove("invalid_move", "Companions play through the conversation in 20 Questions.")

    def action_for(self, move: Any) -> dict:
        return rules.stored(move, None)

    def view(self, state: dict) -> dict:
        return rules.view(state)

    def view_at(self, state: dict, now: int) -> dict:
        return rules.view(state, now)

    def preview(self, state: dict) -> dict:
        return rules.preview(state)

    def describe(self, state: dict) -> str:
        return f"20 Questions, {state['attempts']} of {state['max_attempts']} attempts used"

    def describe_move(self, move: Any) -> str:
        return rules.stored(move, None)["type"]

    # --- Talking ---------------------------------------------------------------------------

    def act(self, state: dict, move: Any, context: rules.Context) -> Played:
        """The user's move. Requests it sets off wait for the service."""
        after = rules.play(state, move, context)
        turn = state.get("turn")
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

    # --- A guesser's turn and a companion host's answer ----------------------------------------

    def owed(self, state: dict) -> dict | None:
        return rules.owed(state)

    def reserve_request(self, state: dict, kind: str) -> dict:
        return rules.reserve_request(state, kind)

    def owes(self, state: dict, turn_id: str, kind: str, tries: int) -> bool:
        return rules.owes(state, turn_id, kind, tries)

    def acted(self, state: dict, fields: dict, text: str, *, crisis: bool, context: rules.Context) -> Played:
        """The stored record keeps what kind of action it was, never its words."""
        turn = state["turn"]
        after = rules.acted(state, fields, text, crisis=crisis, context=context)
        return Played(after, None, turn["seat"], frozenset({"crisis"} if crisis else ()),
                      {"type": "acted", "kind": None if crisis else fields.get("action_type"),
                       "turn": turn["number"], "chars": len(text)})

    def host_said(self, state: dict, answer: str, text: str, *, crisis: bool, context: rules.Context) -> Played:
        turn = state["turn"]
        after = rules.host_said(state, answer, text, crisis=crisis, context=context)
        return Played(after, None, state["host"], frozenset({"crisis"} if crisis else ()),
                      {"type": "host_answered", "answer": None if crisis else answer, "turn": turn["number"]})

    def request_failed(self, state: dict, kind: str) -> Played:
        turn = state["turn"]
        seat = state["host"] if kind == "answer" else turn["seat"]
        return Played(rules.request_failed(state), None, seat, frozenset(),
                      {"type": "request_failed", "kind": kind, "turn": turn["number"]})
