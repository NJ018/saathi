"""Quiz Battle rules: one saved state, changed only by these pure functions.

A match moves ready -> question -> reveal -> question -> ... -> over. The user starts each
question with a "next" action. While a question is open everyone answers once, at the same time;
it closes when its deadline passes, or as soon as the user and every companion have answered.
Times are epoch milliseconds given by the caller (the server's clock), never by the browser.

The state keeps a copy of every question the match asks, with its choices in the order shown
and the letter of the right one, so a later change to the question bank never changes a saved
match. Companions' answers are planned when a question opens (app.games.quiz.players) and stay
hidden until it closes; `view` shows the answer, the plans and other players' choices only after
that. Scoring: 100 points for a right answer, nothing for a wrong one or none, the same for
everyone. The highest score wins, and players with the same score share a place.

A match shows its questions in one content language, `content_language`, set from the account's saved
preference when it is set up: English for English, Hinglish for Hindi and Hinglish (app.graph.context).
Each question is copied in that language, its choices where the bank has them, so the shuffle, the
answer's letter, the time allowed and the companions' plans all come from the words shown. Table talk
follows what the user writes, not this. A match saved before it had a content language keeps the
questions it copied, as written. Questions are chosen and remembered by ID in either language.
"""
import math
from random import Random

from app.games.base import IllegalMove, Outcome
from app.games.quiz import players
from app.games.quiz.bank import CATEGORIES, Question
from app.graph.context import content_language

SCHEMA, RULES = 1, 1
READY, QUESTION, REVEAL, OVER = "ready", "question", "reveal", "over"
PHASES = (READY, QUESTION, REVEAL, OVER)
LETTERS = "abcd"
LENGTHS = (5, 10, 20)
POINTS = 100
BASE_SECONDS, MAX_SECONDS = 30, 45
GRACE_MS = 1000          # an answer this late still counts, for the trip from the browser
STREAKS = (3, 5, 7, 10, 15, 20)
COMEBACK_POINTS = 200    # how far behind the user must have been for drawing level to be a comeback
CATEGORY_NAMES = {**CATEGORIES, "mixed": "Surprise Me"}


def seconds_for(text: str) -> int:
    """Time to answer: 30 seconds, more for long questions, at most 45. It allows 18 seconds plus
    one for every 15 characters, rounded up to 5 seconds. Length only, so no question is labelled
    hard or easy."""
    return min(MAX_SECONDS, max(BASE_SECONDS, math.ceil((18 + len(text) / 15) / 5) * 5))


def shuffled(question: Question, rng: Random) -> tuple[list[dict], str]:
    """The choices in a fresh random order, as [{id, text}], and the letter of the right one.
    Choices about the whole set ("None of these") stay at the end in their own order."""
    free = [choice for choice in question.choices if choice not in question.last]
    rng.shuffle(free)
    order = free + list(question.last)
    return [{"id": LETTERS[index], "text": text} for index, text in enumerate(order)], LETTERS[order.index(question.answer)]


def new_state(questions: list[Question], category: str, companions: list[str], bank: str, rng: Random,
              language: str | None = None) -> dict:
    """A match asking `questions` in the content language for `language`, an account's saved preference."""
    seats, shown = 1 + len(companions), content_language(language)
    asked = []
    for question in (question.in_language(shown) for question in questions):
        options, answer = shuffled(question, rng)
        asked.append({"id": question.id, "category": question.category, "text": question.text, "options": options,
                      "answer": answer, "seconds": seconds_for(question.text), "shown_at": None, "deadline": None,
                      "closed_at": None, "plans": None, "answers": [None] * seats})
    return {"schema": SCHEMA, "rules": RULES, "bank": bank, "content_language": shown, "category": category,
            "length": len(questions), "first": 0, "players": [None, *companions], "questions": asked, "index": -1,
            "phase": READY, "scores": [score() for _ in range(seats)], "behind": 0}


def score() -> dict:
    return {"points": 0, "right": 0, "wrong": 0, "missed": 0, "streak": 0, "best": 0, "answered": 0, "time_ms": 0}


def validate(state: dict) -> dict:
    """The state if its shape is sound, else IllegalMove("invalid_state")."""
    try:
        seats = len(state["players"])
        ok = (state["schema"] == SCHEMA and state["phase"] in PHASES and state["length"] == len(state["questions"])
              and 2 <= seats <= 4 and state["players"][0] is None and len(state["scores"]) == seats
              and -1 <= state["index"] < state["length"]
              and all(len(item["answers"]) == seats and item["answer"] in LETTERS[:len(item["options"])]
                      for item in state["questions"]))
    except (KeyError, TypeError):
        ok = False
    if not ok:
        raise IllegalMove("invalid_state", "This quiz can't be read.")
    return state


def current(state: dict) -> dict | None:
    return state["questions"][state["index"]] if state["index"] >= 0 else None


def copy(state: dict) -> dict:
    """A copy deep enough that changing the current question or scores leaves `state` untouched."""
    out = {**state, "questions": list(state["questions"]), "scores": [dict(item) for item in state["scores"]]}
    if state["index"] >= 0:
        item = state["questions"][state["index"]]
        out["questions"][state["index"]] = {**item, "answers": list(item["answers"]),
                                            "plans": list(item["plans"]) if item["plans"] else None}
    return out


def show_next(state: dict, now: int, rng: Random) -> dict:
    """Open the next question. Companions' answers are decided now, before anyone sees it."""
    if state["phase"] not in (READY, REVEAL):
        raise IllegalMove("question_open", "Answer this question first.")
    out = copy({**state, "index": state["index"] + 1, "phase": QUESTION})
    item = out["questions"][out["index"]] = dict(out["questions"][out["index"]])
    deadline = now + item["seconds"] * 1000
    letters = [option["id"] for option in item["options"]]
    item.update(shown_at=now, deadline=deadline, answers=[None] * len(state["players"]), plans=[
        None if character is None else players.plan(character, item["category"], item["text"], letters, item["answer"],
                                                    now, deadline, rng)
        for character in state["players"]])
    return out


def answer(state: dict, seat: int, option: str, now: int, rng: Random) -> dict:
    """Lock in the user's answer. It can't be changed, and companions still thinking hurry up."""
    item = current(state)
    if state["phase"] != QUESTION:
        raise IllegalMove("question_closed", "This question has closed.")
    if item["answers"][seat] is not None:
        raise IllegalMove("already_answered", "Your answer is already locked in.")
    if now > item["deadline"] + GRACE_MS:
        raise IllegalMove("question_closed", "Time ran out for this question.")
    if option not in (choice["id"] for choice in item["options"]):
        raise IllegalMove("invalid_option", "Choose one of the answers shown.")
    out = copy(state)
    mine = out["questions"][out["index"]]
    mine["answers"][seat] = {"option": option, "at": min(now, item["deadline"])}
    mine["plans"] = players.hurry(mine["plans"], now, rng)
    return out


def locked(item: dict, seat: int, now: int) -> bool:
    if item["answers"][seat] is not None:
        return True
    plan = item["plans"][seat] if item["plans"] else None
    return plan is not None and plan["at"] <= now and plan["at"] < item["deadline"]


def closes_at(item: dict) -> int:
    """When the open question closes if not everyone has answered: at the deadline once the user has
    answered, otherwise GRACE_MS later, so an answer sent in the last second isn't turned away
    because another tab asked for the reveal first."""
    return item["deadline"] + (0 if item["answers"][0] is not None else GRACE_MS)


def due(state: dict, now: int) -> bool:
    """Whether the open question should close now."""
    item = current(state)
    if state["phase"] != QUESTION:
        return False
    return now >= closes_at(item) or all(locked(item, seat, now) for seat in range(len(state["players"])))


def close(state: dict, now: int) -> tuple[dict, dict]:
    """Close the open question: everyone's answer, points and standings. Returns the new state and
    the facts companions may react to."""
    item = current(state)
    closed_at = min(now, item["deadline"])
    out = copy(state)
    mine = out["questions"][out["index"]]
    before = leaders(state["scores"])
    results = {"right": [], "wrong": [], "missed": []}
    for seat in range(len(state["players"])):
        given = item["answers"][seat]
        if seat:
            plan = item["plans"][seat]
            given = ({"option": plan["option"], "at": plan["at"]}
                     if plan and plan["option"] and plan["at"] <= closed_at and plan["at"] < item["deadline"] else None)
            mine["answers"][seat] = given
        tally = out["scores"][seat]
        if given is None:
            tally["missed"] += 1
            tally["streak"] = 0
            results["missed"].append(seat)
            continue
        tally["answered"] += 1
        tally["time_ms"] += given["at"] - item["shown_at"]
        if given["option"] == item["answer"]:
            tally["points"] += POINTS
            tally["right"] += 1
            tally["streak"] += 1
            tally["best"] = max(tally["best"], tally["streak"])
            results["right"].append(seat)
        else:
            tally["wrong"] += 1
            tally["streak"] = 0
            results["wrong"].append(seat)
    mine["closed_at"] = closed_at
    top = max(tally["points"] for tally in out["scores"])
    out["behind"] = max(state["behind"], top - out["scores"][0]["points"])
    last = out["index"] == out["length"] - 1
    out["phase"] = OVER if last else REVEAL
    facts = {"type": "closed", "question": out["index"], "category": item["category"], **results,
             "before": before, "after": leaders(out["scores"]), "streak": out["scores"][0]["streak"],
             "was_behind": state["behind"], "last": last}
    return out, facts


def leaders(scores: list[dict]) -> list[int]:
    top = max(tally["points"] for tally in scores)
    return [seat for seat, tally in enumerate(scores) if tally["points"] == top]


def ranks(scores: list[dict]) -> list[int]:
    """Each seat's place, 1 for the highest score. Equal scores share a place."""
    return [1 + sum(other["points"] > tally["points"] for other in scores) for tally in scores]


def outcome(state: dict) -> Outcome:
    scores = state["scores"]
    order = tuple(sorted(range(len(scores)), key=lambda seat: (-scores[seat]["points"], -scores[seat]["right"], seat)))
    if state["phase"] != OVER:
        return Outcome(False, ranking=order)
    top = leaders(scores)
    return Outcome(True, top[0] if len(top) == 1 else None, ranking=order)


def result(state: dict, seat: int = 0) -> str:
    """"win" for sole first place, "draw" for a shared first place, otherwise "loss"."""
    top = leaders(state["scores"])
    return "win" if top == [seat] else "draw" if seat in top else "loss"


def standings(state: dict) -> list[dict]:
    place = ranks(state["scores"])
    return [{"seat": seat, "rank": place[seat], "points": tally["points"], "right": tally["right"],
             "wrong": tally["wrong"], "missed": tally["missed"], "streak": tally["streak"], "best": tally["best"],
             "average_ms": tally["time_ms"] // tally["answered"] if tally["answered"] else None}
            for seat, tally in enumerate(state["scores"])]


def public_question(item: dict) -> dict:
    return {"category": item["category"], "category_name": CATEGORY_NAMES[item["category"]], "text": item["text"],
            "options": item["options"], "seconds": item["seconds"]}


def revealed(item: dict) -> dict:
    return {"answer": item["answer"], "answers": [
        {"seat": seat, "option": given["option"] if given else None, "correct": bool(given) and given["option"] == item["answer"],
         "points": POINTS if given and given["option"] == item["answer"] else 0,
         "ms": given["at"] - item["shown_at"] if given else None}
        for seat, given in enumerate(item["answers"])]}


def view(state: dict, now: int | None) -> dict:
    """What every client may see. While a question is open: its text and choices, the time left,
    who has answered and the user's own choice. Never the answer or anyone else's choice."""
    item = current(state)
    phase = state["phase"]
    out = {"schema": state["schema"], "category": state["category"], "category_name": CATEGORY_NAMES[state["category"]],
           "length": state["length"], "phase": phase, "number": state["index"] + 1,
           "question": public_question(item) if item else None, "seats": standings(state),
           "locked": None, "my_answer": None, "deadline_in_ms": None, "refresh_in_ms": None, "reveal": None,
           "review": None}
    if item is None:
        return out
    mine = item["answers"][0]
    out["my_answer"] = mine["option"] if mine else None
    if phase == QUESTION:
        if now is not None:
            out["locked"] = [locked(item, seat, now) for seat in range(len(state["players"]))]
            pending = [plan["at"] for plan in item["plans"] or () if plan and now < plan["at"] < item["deadline"]]
            out["deadline_in_ms"] = max(0, item["deadline"] - now)
            out["refresh_in_ms"] = max(0, min(pending + [closes_at(item)]) - now)
        return out
    out["reveal"] = revealed(item)
    if phase == OVER:
        out["review"] = [{"number": number, **public_question(asked), **revealed(asked)}
                         for number, asked in enumerate(state["questions"], start=1) if asked["shown_at"] is not None]
    return out


def preview(state: dict) -> dict:
    """What a list of matches shows: no questions or answers."""
    return {"category": state["category"], "category_name": CATEGORY_NAMES[state["category"]],
            "length": state["length"], "number": state["index"] + 1, "phase": state["phase"],
            "points": [tally["points"] for tally in state["scores"]]}
