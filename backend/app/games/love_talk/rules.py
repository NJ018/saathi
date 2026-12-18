"""Love Talk's rules: one scenario at a time, the user's and the partner's hidden choices, the reveal, and
the conversation about it.

Pure functions over a JSON state. Seat 0 is the user and seat 1 their partner companion, named in
`state["players"]`. Nothing here calls a model: the partner's choice and its explanation come from one model
request made by the service and are handed back through `voted`; this module checks them against the round
and keeps them hidden until both have chosen. A round has Would You Rather's shape, so the steps that count
an attempt and save a line are that game's own functions.

A round: the user's `next` shows a scenario of the match's mode, never one already shown in the match, and
first those the account hasn't seen. The user and the partner each choose A or B without seeing the other's
choice. Once both have chosen, the round is revealed: both choices and the partner's explanation join the
conversation together. The partner may then react to the user's choice in one line, and the round stays open
for the user to talk it over, a few messages a round, or go on with Next. Nothing is scored, nobody wins, and
agreeing or not is never counted. While the partner's choice is unresolved, Skip and End are the only ways on:
Next never passes over it, and a choice that couldn't be made is never guessed.

Options keep the bank's order: the five fixed modes show their own two labels (A is always the first, such as
Bare Minimum), and Love Language its scenario's own two options. Choices are kept as letters.

A match shows scenarios in one content language, `content_language`, set from the account's saved preference
when it begins: English for English, Hinglish for Hindi and Hinglish. The round stores the scenario and options
as shown, so neither a later change to the bank nor to the preference alters a saved round, and the partner
chooses on the words the user read. The conversation itself follows what the user writes.

The public record (`events`) is kept while the match is unfinished. Ending, abandoning or replacing the match
erases it with every round's text and choices, keeping only counts, the mode and the IDs of scenarios shown.
"""
import copy
from uuid import uuid4

from app.games import localized
from app.games.base import IllegalMove
from app.games.love_talk import bank as scenario_bank
from app.games.would_you_rather import rules as shared
from app.games.would_you_rather import selection
# A round has Would You Rather's shape, so its moves, limits and choice and line steps are that game's own.
from app.games.would_you_rather.rules import (ABSTAINED, FAILED, LETTERS, LOCKED, OPEN, REACT, REPLIES, REPLY,
                                              STATUS_SHOWN, TEXT_CHARS, USER, VOTING, WAITING, Context, End, Limits,
                                              Next, Retry, Say, Skip, Vote, ballots, drop, due, owes, reserve,
                                              reserve_vote, said, step, stored, vote_failed, voting)
from app.graph.context import content_language

__all__ = ["ABSTAINED", "Context", "End", "LETTERS", "Limits", "Next", "PARTNER", "Retry", "Say", "Skip", "USER",
           "Vote", "ballots", "drop", "due", "end", "erase", "moves_open", "new_state", "owes", "parse", "phase",
           "play", "preview", "public_round", "reserve", "reserve_vote", "said", "seat_to_move", "shown", "step",
           "stored", "validate", "view", "vote_failed", "voted", "voting"]

SCHEMA = 1
PARTNER = 1
MODES = scenario_bank.MODES

Move = Next | Vote | Retry | Say | Skip | End


def parse(action: dict) -> Move:
    kind = action.get("type") if isinstance(action, dict) else None
    if kind == "next" and action.get("category") is None:
        return Next()
    if kind == "vote" and action.get("option") in LETTERS:
        return Vote(action["option"])
    if kind == "say" and isinstance(action.get("text"), str) and action["text"].strip():
        to = action.get("to")
        return Say(action["text"].strip(), to if isinstance(to, str) else None)
    simple = {"retry": Retry, "skip": Skip, "end": End}
    if kind in simple:
        return simple[kind]()
    raise IllegalMove("invalid_move", "That isn't a Love Talk move.")


# --- State ---------------------------------------------------------------------------------

def new_state(companions: list[str], language: str, mode: str | None, now: int) -> dict:
    if len(companions) != 1:
        raise IllegalMove("invalid_players", "Love Talk is for you and your partner.")
    if mode not in MODES:
        raise IllegalMove("invalid_setup", "Choose one of the six Love Talk modes.")
    return {"schema": SCHEMA, "players": ["user", *companions], "language": language,
            "content_language": content_language(language), "mode": mode,
            "started_at": now, "ended_at": None, "turn": None, "events": [], "digest": "", "seq": 0, "shown": [],
            "counts": {"rounds": 0, "answered": 0, "skipped": 0, "talk": 0},
            "requests": 0, "ended": False, "erased": False}


def validate(state: dict) -> dict:
    shared.validate(state)
    if len(state["players"]) != 2 or state.get("mode") not in MODES:
        raise IllegalMove("invalid_state", "This match can't be read.")
    return state


def phase(state: dict) -> str:
    return shared.phase(state)


def moves_open(state: dict) -> list[str]:
    """What the user may do now. While a choice is open there is no Next: Skip is the way past it."""
    if state["ended"]:
        return []
    turn = state.get("turn")
    if turn is None:
        return ["next", "end"]
    if turn["phase"] == VOTING:
        moves = ["vote"] if turn["user"] is None else []
        if any(vote["status"] == FAILED and vote["tries"] < turn["attempts"] for vote in ballots(turn).values()):
            moves.append("retry")
        return [*moves, "skip", "end"]
    moves = ["next"]
    if turn["phase"] == REPLIES:
        moves.append("skip")
    if turn["phase"] == OPEN and turn["revealed"] and turn["talks"] < turn["talk_limit"]:
        moves.append("say")
    return [*moves, "end"]


def seat_to_move(state: dict) -> int | None:
    return None if state["ended"] else USER


# --- Changing the state --------------------------------------------------------------------

def shown(state: dict, scenario: scenario_bank.Scenario) -> scenario_bank.Scenario:
    """`scenario` in the match's content language. A record written in one language comes back as it is."""
    language = state.get("content_language")
    return scenario.in_language(language) if language in localized.LANGUAGES else scenario


def _bank_round(state: dict, context: Context) -> None:
    library = scenario_bank.load()
    used = [scenario_id for scenario_id, _ in state["shown"]]
    recent = [found for scenario_id in used[-5:] if (found := library.by_id(scenario_id))]
    scenario = selection.choose(library.scenarios(state["mode"], adult=context.adult), context.seen, used, recent,
                                context.rng)
    if scenario is None:
        raise IllegalMove("scenarios_exhausted",
                          "That's every scenario in this mode for this game. Try another mode, or end here.")
    state["shown"].append([scenario.id, context.now])
    wording = shown(state, scenario)
    options = [wording.option_a, wording.option_b]
    number = (state["turn"]["number"] if state.get("turn") else 0) + 1
    state["counts"]["rounds"] += 1
    limits = context.limits
    state["turn"] = {
        "number": number, "id": uuid4().hex, "source": "bank",
        "question": {"id": scenario.id, "category": scenario.category, "text": wording.scenario},
        "options": options, "user": None, "attempts": limits.attempts,
        "votes": {str(PARTNER): {"status": WAITING, "tries": 0, "option": None, "text": ""}},
        "phase": VOTING, "revealed": False, "steps": [], "done": [],
        "budget": {"used": 0, "limit": limits.reactions}, "automatic": limits.automatic,
        "talks": 0, "talk_limit": limits.talks, "result": None, "serious": False,
    }
    # The partner reads the card out, as a companion brings up a Would You Rather question.
    shared._record(state, PARTNER, "question", wording.scenario, options=options, category=scenario.category,
                   to=[USER])


def _reveal_if_ready(state: dict) -> None:
    """Reveal once both have chosen, or the partner gave a safety reply instead. No tally, no agreement count."""
    turn = state["turn"]
    vote = turn["votes"][str(PARTNER)]
    if turn["user"] is None or vote["status"] in (WAITING, FAILED):
        return
    turn["revealed"] = True
    picked = lambda letter: turn["options"][LETTERS.index(letter)]  # noqa: E731
    shared._record(state, USER, "choice", "", option=turn["user"], picked=picked(turn["user"]))
    state["counts"]["answered"] += 1
    if vote["status"] == LOCKED:
        shared._record(state, PARTNER, "vote", vote["text"], option=vote["option"], picked=picked(vote["option"]))
    else:
        shared._record(state, PARTNER, "vote", vote["text"], option=None, crisis=True)
    react = vote["status"] == LOCKED and not turn["serious"] and turn["automatic"] >= 1
    turn["steps"] = [{"speaker": PARTNER, "role": REACT, "to": [USER], "optional": True}] if react else []
    turn["phase"] = REPLIES if turn["steps"] else OPEN
    if not turn["steps"]:
        turn["result"] = "done"


def play(state: dict, move: Move, context: Context) -> dict:
    """The state after the user's move, or IllegalMove. Never changes `state`."""
    validate(state)
    if state["ended"]:
        raise IllegalMove("match_finished", "This game has ended.")
    name = shared.NAMES[type(move)]
    if name not in moves_open(state):
        raise IllegalMove("not_now", {
            "vote": "There's no scenario to choose on right now.",
            "say": "You can talk about it once both choices are revealed.",
            "retry": "Your partner's choice doesn't need another try.",
            "next": "Your partner is still choosing. Skip this one, or wait for the reveal.",
        }.get(name, "That isn't possible right now."))
    state = copy.deepcopy(state)
    turn = state.get("turn")
    if isinstance(move, End):
        return end(state, context.now)
    if isinstance(move, Next):
        if turn and turn["result"] is None:
            shared._close_round(state, "done")
        _bank_round(state, context)
        return state
    if isinstance(move, Vote):
        turn["user"] = move.option
        _reveal_if_ready(state)
        return state
    if isinstance(move, Retry):
        for vote in turn["votes"].values():
            if vote["status"] == FAILED and vote["tries"] < turn["attempts"]:
                vote["status"] = WAITING
        return state
    if isinstance(move, Say):
        turn["talks"] += 1
        state["counts"]["talk"] += 1
        shared._record(state, USER, "message", move.text, to=[PARTNER])
        turn["serious"] = turn["serious"] or context.serious
        turn["budget"] = {"used": 0, "limit": context.limits.follow_up}
        turn["steps"] = [{"speaker": PARTNER, "role": REPLY, "to": [USER], "optional": False}]
        turn["phase"] = REPLIES
        return state
    # Skip: the round ends here. A choice not yet revealed stays hidden for good.
    shared._close_round(state, "skipped" if turn["phase"] == VOTING else "done")
    return state


# --- The partner's choice ---------------------------------------------------------------------

def voted(state: dict, seat: int, option: str | None, text: str, *, crisis: bool = False) -> dict:
    """The state after the partner chose `option` (a letter) and explained it in `text`. With `crisis`, it gave
    the safety reply instead of choosing, and the round turns serious."""
    validate(state)
    if not voting(state) or str(seat) not in state["turn"]["votes"]:
        raise IllegalMove("nothing_pending", "Nobody needs to choose right now.")
    if not crisis and option not in LETTERS:
        raise IllegalMove("invalid_choice", "A choice must be A or B.")
    state = copy.deepcopy(state)
    turn = state["turn"]
    vote = turn["votes"][str(seat)]
    if vote["status"] != WAITING:
        raise IllegalMove("already_voted", "That choice is already in.")
    vote.update(status=ABSTAINED if crisis else LOCKED, option=None if crisis else option, text=text[:TEXT_CHARS])
    if crisis:
        turn["serious"] = True
    _reveal_if_ready(state)
    return state


# --- Ending ---------------------------------------------------------------------------------

def end(state: dict, now: int) -> dict:
    """The finished match: counts kept, everything written and chosen erased."""
    state = copy.deepcopy(state)
    turn = state.get("turn")
    if turn and turn["result"] is None:
        shared._close_round(state, "skipped" if turn["phase"] == VOTING else "done")
    state["ended"], state["ended_at"] = True, state.get("ended_at") or now
    return erase(state)


def erase(state: dict) -> dict:
    """Remove everything anyone wrote or chose, keeping counts, the mode and the scenario IDs shown. Used when a
    match ends, is abandoned or is replaced by a new one."""
    state = copy.deepcopy(state)
    state["events"], state["digest"], state["erased"] = [], "", True
    turn = state.get("turn")
    if turn:
        turn.update(question={"id": turn["question"].get("id"), "category": turn["question"].get("category"),
                              "text": ""}, options=["", ""], user=None, steps=[])
        for vote in turn["votes"].values():
            vote.update(option=None, text="")
    return state


# --- What the browser sees --------------------------------------------------------------------

def public_round(turn: dict) -> dict:
    """The round as the user may see it. Until the reveal, the partner's choice and words are hidden and only
    whether it has chosen shows; the user's own choice is theirs to see. Would You Rather's names, without a tally."""
    votes = ballots(turn)
    shown_round = {
        "number": turn["number"], "source": turn["source"],
        "question": {"text": turn["question"]["text"], "category": turn["question"]["category"],
                     "options": list(turn["options"])},
        "user_votes": True, "my_choice": turn["user"], "phase": turn["phase"],
        "revealed": turn["revealed"], "result": turn["result"], "serious": turn["serious"],
        "voters": [{"seat": seat, "status": STATUS_SHOWN[vote["status"]],
                    "can_retry": vote["status"] == FAILED and vote["tries"] < turn["attempts"]}
                   for seat, vote in votes.items()],
        "steps": [{"speaker": item["speaker"], "role": item["role"], "optional": item["optional"]}
                  for item in turn["steps"]],
        # No counts or limits: only whether the next line can still be tried.
        "stuck": bool(turn["steps"]) and turn["budget"]["used"] >= turn["budget"]["limit"],
        "choices": [],
    }
    if turn["revealed"]:
        shown_round["choices"] = [{"seat": USER, "option": turn["user"]}, *(
            {"seat": seat, "option": vote["option"], "status": "chose" if vote["status"] == LOCKED else "safety"}
            for seat, vote in votes.items())]
    return shown_round


def view(state: dict, now: int | None = None) -> dict:
    turn = state.get("turn")
    ended_at = state.get("ended_at") or now
    return {
        "phase": phase(state), "players": state["players"], "mode": state["mode"],
        "round": public_round(turn) if turn else None,
        "events": [dict(event) for event in state["events"]], "earlier": bool(state["digest"]),
        "counts": dict(state["counts"]), "moves": moves_open(state), "erased": state["erased"],
        "started_at": state["started_at"], "ended_at": state.get("ended_at"),
        "duration_s": max(0, (ended_at - state["started_at"]) // 1000) if ended_at else None,
    }


def preview(state: dict) -> dict:
    """What a list of matches shows."""
    turn = state.get("turn")
    return {"phase": phase(state), "players": state["players"], "mode": state["mode"],
            "round": turn["number"] if turn else 0, "counts": dict(state["counts"])}
