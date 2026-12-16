"""20 Questions matches saved before it became a two-player game (schema 1): one player hosted a mystery and
everyone else guessed it together, sharing one counter of 20 attempts.

They are never played on under today's rules, which would mean something else by every field. Such a
match can still be opened, listed in history and ended (the only move left), which erases what was
written exactly as it did then. Nothing is reinterpreted and nothing is deleted.
"""
import copy

SCHEMA = 1
SOLVED, UNSOLVED, ENDED = "solved", "unsolved", "ended"


def is_legacy(state: object) -> bool:
    return isinstance(state, dict) and state.get("schema") == SCHEMA


def moves(state: dict) -> list[str]:
    return [] if state.get("ended") else ["end"]


def _result(state: dict) -> dict | None:
    """How the old game came out, with the answer only if it was a bank mystery or isn't erased yet."""
    if state.get("result") is None:
        return None
    mystery = state.get("mystery") or {}
    return {"outcome": state["result"], "solved_by": state.get("solved_by"), "answer": mystery.get("answer") or None,
            "attempts": state.get("attempts", 0), "max_attempts": state.get("max_attempts", 20)}


def view(state: dict, now: int | None = None) -> dict:
    """Enough to say what this match was and offer to end it. No conversation, turn or secret."""
    ended_at = state.get("ended_at") or now
    started_at = state.get("started_at") or 0
    return {"schema": SCHEMA, "legacy": True, "phase": "ended" if state.get("ended") else "legacy",
            "players": state["players"], "category": state.get("category"), "secret": None, "turn": None,
            "owed": None, "events": [], "log": [], "earlier": False, "moves": moves(state), "result": _result(state),
            "attempts": state.get("attempts", 0), "max_attempts": state.get("max_attempts", 20),
            "erased": bool(state.get("erased")), "started_at": started_at, "ended_at": state.get("ended_at"),
            "duration_s": max(0, (ended_at - started_at) // 1000) if ended_at and started_at else None}


def preview(state: dict) -> dict:
    result = _result(state)
    mystery = state.get("mystery") or {}
    return {"schema": SCHEMA, "legacy": True, "phase": "ended" if state.get("ended") else "legacy",
            "players": state["players"], "attempts": state.get("attempts", 0),
            "max_attempts": state.get("max_attempts", 20), "result": state.get("result"),
            "answer": result["answer"] if result and mystery.get("source") == "bank" else None}


def end(state: dict, now: int) -> dict:
    """Ended as the old rules ended a game: without a result if it had none, and erased."""
    state = copy.deepcopy(state)
    if state.get("result") is None:
        state["result"] = ENDED
    state["ended"], state["ended_at"] = True, state.get("ended_at") or now
    return erase(state)


def erase(state: dict) -> dict:
    """The old erase, unchanged: the conversation, every question and guess, and the user's own secret go;
    counts, answer words, verdicts and a bank mystery's ID and name stay."""
    state = copy.deepcopy(state)
    state["events"], state["digest"], state["erased"] = [], "", True
    for entry in state.get("log", []):
        entry["text"] = ""
    turn = state.get("turn")
    if turn:
        turn.update(question=None, guess=None, steps=[])
    mystery = state.get("mystery")
    if mystery:
        mystery.update(aliases=[], also=[])
        if mystery.get("source") == "custom":
            mystery["answer"] = ""
    return state
