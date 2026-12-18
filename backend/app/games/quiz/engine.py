"""Quiz Battle as a game engine: everyone answers the same multiple-choice questions at once.

This is a timed engine (app.games.base.TimedEngine). Moves depend on the server's clock, so the
service passes the time in; the engine never reads a clock or the database itself. The user's
"next" opens a question and "answer" locks in a choice. A question closes when its time runs
out or everyone has answered, and closing it stores each companion's answer as that seat's
move. Companions never move on their own between requests: their answers were planned when the
question opened (app.games.quiz.players) and are applied at the close.
"""
from dataclasses import dataclass
from random import Random

from app.games.base import IllegalMove, Level, Outcome, Played
from app.games.quiz import commentary, rules, selection
from app.games.quiz.bank import default_bank


@dataclass(frozen=True)
class Step(Played):
    """A stored step. The one that closes a question carries what the rules recorded, for reactions."""

    details: dict | None = None


class QuizBattle:
    key = "quiz-battle"
    name = "Quiz Battle"
    player_counts = (2, 3, 4)
    # No difficulty: everyone gets the same questions and time. The one level keeps the shared
    # match, statistics and restart code working unchanged.
    levels = {"standard": Level("standard", "Standard", "The same questions and time for everyone.")}
    timed = True
    event_window = 12
    tones = ("lilac", "peach", "sage", "honey")
    categories = tuple(rules.CATEGORY_NAMES)
    lengths = rules.LENGTHS

    # Setting up. Questions depend on the account's earlier matches, so the service reads those first.

    def setup(self, matches: list[tuple[str, dict]], options: dict, companions: list[str], rng: Random,
              language: str | None = None) -> dict:
        """A fresh match. `matches` are the account's earlier (status, state) pairs for this game, and
        `language` the account's saved preference, which sets the language questions are shown in."""
        category, length = options.get("category", selection.MIXED), options.get("length", 10)
        if category not in self.categories or length not in self.lengths:
            raise IllegalMove("invalid_setup", "Choose one of the listed categories and lengths.")
        bank = default_bank()
        seen, held = selection.history(matches)
        try:
            chosen = selection.pick(bank, category, length, seen, held, rng)
        except selection.NotEnoughQuestions as error:
            raise IllegalMove("not_enough_questions",
                              f"Only {error.available} questions in this category are free right now. "
                              "Finish or end a saved quiz, or choose a shorter one.") from None
        return rules.new_state(chosen, category, companions, bank.version, rng, language)

    def options_of(self, state: dict) -> dict:
        """The setup a rematch repeats."""
        return {"category": state["category"], "length": state["length"]}

    def new_state(self, first_seat: int) -> dict:
        raise IllegalMove("setup_required", "A quiz needs its questions chosen first.")

    # The shared engine contract.

    def marker(self, state: dict, seat: int) -> str:
        return self.tones[seat]

    def validate_state(self, state: dict) -> dict:
        return rules.validate(state)

    def seat_to_move(self, state: dict) -> int | None:
        """The user, when there's something for them to do; otherwise the first companion while
        companions are still answering; None once it's over."""
        phase = state["phase"]
        if phase == rules.OVER:
            return None
        if phase == rules.QUESTION and rules.current(state)["answers"][0] is not None:
            return 1
        return 0

    def legal_moves(self, state: dict) -> list:
        if state["phase"] in (rules.READY, rules.REVEAL):
            return [{"type": "next"}]
        item = rules.current(state)
        if state["phase"] == rules.QUESTION and item["answers"][0] is None:
            return [{"type": "answer", "option": option["id"]} for option in item["options"]]
        return []

    def parse_move(self, action: dict) -> dict:
        kind = action.get("type")
        if kind == "next" and set(action) == {"type"}:
            return {"type": "next"}
        if kind == "answer" and set(action) == {"type", "option"} and action["option"] in rules.LETTERS:
            return {"type": "answer", "option": action["option"]}
        raise IllegalMove("invalid_move", "That isn't a quiz move.")

    def play(self, state: dict, seat: int, move: dict) -> Played:
        raise IllegalMove("timed_game", "Quiz moves need the server's clock.")

    def outcome(self, state: dict) -> Outcome:
        return rules.outcome(state)

    def result(self, state: dict, seat: int = 0) -> str:
        return rules.result(state, seat)

    def choose_move(self, state: dict, seat: int, level: str, style: str, rng: Random) -> dict:
        raise IllegalMove("timed_game", "Companions answer when a question closes.")

    def action_for(self, move: dict) -> dict:
        return dict(move)

    def view(self, state: dict) -> dict:
        return rules.view(state, None)

    def preview(self, state: dict) -> dict:
        return rules.preview(state)

    def describe_move(self, move: dict) -> str:
        return self.describe_event(move)

    def describe_event(self, event: dict) -> str:
        number = event.get("question", 0) + 1
        if event.get("type") == "next":
            return f"opened question {number}"
        return f"answered question {number}" if event.get("option") else f"didn't answer question {number}"

    def describe(self, state: dict) -> str:
        return self.describe_for(state, {0: "the user", **{seat: f"seat {seat}" for seat in range(1, len(state["players"]))}})

    # Timed play. `now` is the server's clock in epoch milliseconds.

    def play_at(self, state: dict, move: dict, now: int, rng: Random) -> list[Step]:
        """The user's move and, if it leaves the question due, its close."""
        if move["type"] == "next":
            opened = rules.show_next(state, now, rng)
            return [Step(opened, move, 0, frozenset(), {"type": "next", "question": opened["index"]})]
        answered = rules.answer(state, 0, move["option"], now, rng)
        step = Step(answered, move, 0, frozenset(),
                    {"type": "answer", "question": answered["index"], "option": move["option"]})
        return [step, *self.settle(answered, now)]

    def settle(self, state: dict, now: int) -> list[Step]:
        """Close the open question if it's due: one step per companion, in the order they locked
        in, with the rules' record on the last. Nothing if no question is due."""
        if not rules.due(state, now):
            return []
        closed, facts = rules.close(state, now)
        item = closed["questions"][closed["index"]]
        order = sorted(range(1, len(state["players"])),
                       key=lambda seat: (item["answers"][seat] is None, (item["answers"][seat] or {}).get("at", 0), seat))
        steps = [Step(closed, None, seat, frozenset(), {"type": "answer", "question": closed["index"],
                                                         "option": (item["answers"][seat] or {}).get("option")})
                 for seat in order]
        last = steps[-1]
        steps[-1] = Step(last.state, last.move, last.seat, frozenset({"closed"}), last.event, facts)
        return steps

    def view_at(self, state: dict, now: int) -> dict:
        return rules.view(state, now)

    def can_pause(self, state: dict) -> bool:
        return state["phase"] != rules.QUESTION

    def talk_open(self, state: dict) -> bool:
        """Table talk waits while a question is open, so nobody can hint at an answer."""
        return state["phase"] != rules.QUESTION

    def reaction(self, steps: list[Played], companions: dict[int, str], outcome: Outcome, record: dict,
                 version: int, rng: Random) -> tuple[str | None, str | None, int | None]:
        return commentary.choose(steps, companions, outcome, record, version, rng)

    def describe_for(self, state: dict, names: dict[int, str]) -> str:
        """The match for optional companion chat. Only closed questions are described in full;
        while one is open it's mentioned by number, never its answer."""
        scores = ", ".join(f"{names[seat]} {tally['points']}" for seat, tally in enumerate(state["scores"]))
        parts = [f"{rules.CATEGORY_NAMES[state['category']]} quiz, {state['length']} questions, 100 points for each "
                 f"right answer. Scores: {scores}"]
        item = rules.current(state)
        if state["phase"] == rules.QUESTION:
            parts.append(f"Question {state['index'] + 1} is open, so its answer can't be discussed yet")
            item = state["questions"][state["index"] - 1] if state["index"] > 0 else None
        elif state["phase"] == rules.READY:
            parts.append("The first question hasn't been shown yet")
        if item is not None and item["closed_at"] is not None:
            answer = next(option["text"] for option in item["options"] if option["id"] == item["answer"])
            right = [names[seat] for seat, given in enumerate(item["answers"]) if given and given["option"] == item["answer"]]
            parts.append(f'Last question: "{item["text"]}" The answer was "{answer}". '
                         f"Right: {', '.join(right) or 'nobody'}")
        return ". ".join(parts)
