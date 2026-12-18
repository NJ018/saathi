"""Would You Rather's rules: rounds, hidden votes, the reveal, and the public record of the match.

Pure functions over a JSON state. Seat 0 is the user and seats 1-3 are companions, named in
`state["players"]`. Nothing here calls a model. A companion's choice and its explanation come from one
model request made by the service, and are handed back through `voted`; this module only checks them
against the round and keeps them hidden until everyone expected has chosen.

A round: the user's `next` shows a question from the bank, or `ask` puts the user's own question, to
everyone or to one companion. In "everyone" rounds the user and every companion choose A or B without
seeing anyone else's choice; in an "ask" round only the companion asked chooses. Once everyone expected
has chosen (or the user has passed, or chosen to go on without a companion who couldn't answer), the
round is revealed: every choice and explanation joins the public record at once, with the tally. Then
come any planned reactions, and an open round where the user may keep talking or move on. Nothing is
scored, nobody wins, and skipping costs nothing.

The option order is fixed when a round starts (`options`, with `flipped` saying whether the bank's
order was swapped) and votes are kept as the letters shown, so a refresh or retry can never change what
a vote meant.

A match shows bank questions in one content language, `content_language`, set from the account's saved
preference when the match begins: English for English, Hinglish for Hindi and Hinglish. The round stores
the question and options as shown, so every companion chooses on the words the user read. The table's own
talk still follows what the user writes. A match saved before it had a content language shows each
question as it was written. Questions are chosen and remembered by ID, so the language never changes
which questions come up or which option is A.

The round lives in `state["turn"]`, so the line-writing shared with Truth or Dare can name its steps.
The public record (`events`) is kept while the match is unfinished, the newest EVENTS in full and older
ones shortened into `digest`. Ending the match erases both, and every round's text and choices, keeping
only counts and the IDs of questions shown.
"""
import copy
from dataclasses import dataclass, field
from random import Random
from uuid import uuid4

from app.games import localized
from app.games.base import IllegalMove
from app.games.would_you_rather import bank as question_bank
from app.games.would_you_rather import selection
from app.graph.context import content_language

SCHEMA = 1
USER = 0
LETTERS = ("A", "B")
EVENTS = 80                 # newest public lines kept in full
DIGEST_CHARS = 1_500        # older ones, shortened
DIGEST_LINE = 80
TEXT_CHARS = 1_200          # longest stored line
EVERYONE = "everyone"
# Phases of a round.
VOTING, REPLIES, OPEN = "voting", "replies", "open"
# A companion's vote: not yet in, in, the last attempt failed, gave a safety reply instead of a choice,
# or left out at the reveal after failing.
WAITING, LOCKED, FAILED, ABSTAINED, UNAVAILABLE = "waiting", "locked", "failed", "abstained", "unavailable"
# What a planned line after the reveal is.
REACT, REPLY = "react", "reply"
EVENT_TYPE = {REACT: "reaction", REPLY: "reply"}


@dataclass(frozen=True)
class Limits:
    attempts: int = 2       # model requests for each companion's choice: one, and one retry
    reactions: int = 2      # model requests for lines after a reveal
    automatic: int = 1      # of those, reactions the game plans itself
    follow_up: int = 2      # for each message the user adds afterwards
    talks: int = 3          # messages the user may add to one round


@dataclass(frozen=True)
class Context:
    """What the service knows that the rules don't: the time, randomness and facts about the account."""

    now: int
    rng: Random
    seen: dict[str, int] = field(default_factory=dict)     # question id: last shown, across the account
    adult: bool = False
    named: tuple[int, ...] = ()     # companions the user's text speaks to or about
    speakers: tuple[int, ...] = ()  # who answers a message the user adds, in order
    serious: bool = False           # the user's text matched the crisis check
    limits: Limits = Limits()


# --- Moves ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Next:
    """Show the next question from the bank, optionally from another category from now on."""

    category: str | None = None


@dataclass(frozen=True)
class Ask:
    """The user's own question. `to` is a companion (only they choose) or "everyone" (everyone does)."""

    question: str
    option_a: str
    option_b: str
    to: str


@dataclass(frozen=True)
class Vote:
    option: str


@dataclass(frozen=True)
class Pass:
    """The user doesn't choose this time. The round goes on without their vote."""


@dataclass(frozen=True)
class Retry:
    """Try again for companions whose choice failed."""


@dataclass(frozen=True)
class Reveal:
    """Go on without the companions who couldn't choose."""


@dataclass(frozen=True)
class Say:
    """Something the user adds once a round is revealed. `to` is a companion, "everyone" or None."""

    text: str
    to: str | None


@dataclass(frozen=True)
class Skip:
    pass


@dataclass(frozen=True)
class End:
    pass


Move = Next | Ask | Vote | Pass | Retry | Reveal | Say | Skip | End
NAMES = {Next: "next", Ask: "ask", Vote: "vote", Pass: "pass", Retry: "retry", Reveal: "reveal", Say: "say",
         Skip: "skip", End: "end"}


def _text(action: dict, key: str) -> str | None:
    value = action.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse(action: dict) -> Move:
    kind = action.get("type") if isinstance(action, dict) else None
    if kind == "next":
        category = action.get("category")
        if category is None or category == question_bank.MIXED or category in question_bank.CATEGORIES:
            return Next(category)
    if kind == "ask":
        question, a, b, to = (_text(action, key) for key in ("question", "option_a", "option_b", "to"))
        if question and a and b and to:
            if a.casefold() == b.casefold():
                raise IllegalMove("same_options", "Give two different options.")
            return Ask(question, a, b, to)
    if kind == "vote" and action.get("option") in LETTERS:
        return Vote(action["option"])
    if kind == "say" and (text := _text(action, "text")):
        to = action.get("to")
        return Say(text, to if isinstance(to, str) else None)
    simple = {"pass": Pass, "retry": Retry, "reveal": Reveal, "skip": Skip, "end": End}
    if kind in simple:
        return simple[kind]()
    raise IllegalMove("invalid_move", "That isn't a Would You Rather move.")


def stored(move: Move, turn: int | None) -> dict:
    """The permanent record of a move (a game_moves row). Never its text or the user's choice."""
    record: dict = {"type": NAMES[type(move)]}
    if turn is not None:
        record["round"] = turn
    if isinstance(move, Next) and move.category:
        record["category"] = move.category
    if isinstance(move, Ask):
        record["chars"] = len(move.question) + len(move.option_a) + len(move.option_b)
        record["to"] = EVERYONE if move.to == EVERYONE else "companion"
    if isinstance(move, Say):
        record["chars"] = len(move.text)
    return record


# --- State ---------------------------------------------------------------------------------

def new_state(companions: list[str], language: str, category: str, now: int) -> dict:
    if not 1 <= len(companions) <= 3 or len(set(companions)) != len(companions):
        raise IllegalMove("invalid_players", "Would You Rather needs one to three different companions.")
    if category != question_bank.MIXED and category not in question_bank.CATEGORIES:
        raise IllegalMove("invalid_setup", "Choose one of the listed categories.")
    return {"schema": SCHEMA, "players": ["user", *companions], "language": language,
            "content_language": content_language(language), "category": category,
            "started_at": now, "ended_at": None, "asked": [0] * (len(companions) + 1), "turn": None,
            "events": [], "digest": "", "seq": 0, "shown": [],
            "counts": {"rounds": 0, "answered": 0, "skipped": 0, "custom": 0, "talk": 0, "agreed": 0, "split": 0},
            "requests": 0, "ended": False, "erased": False}


def validate(state: dict) -> dict:
    if not isinstance(state, dict) or state.get("schema") != SCHEMA:
        raise IllegalMove("invalid_state", "This match can't be read.")
    players = state.get("players")
    if not isinstance(players, list) or players[:1] != ["user"] or not 2 <= len(players) <= 4:
        raise IllegalMove("invalid_state", "This match can't be read.")
    return state


def companions(state: dict) -> dict[int, str]:
    return {seat: key for seat, key in enumerate(state["players"]) if seat}


def is_group(state: dict) -> bool:
    return len(state["players"]) > 2


def step(state: dict) -> dict | None:
    """The next planned line after a reveal, or None."""
    turn = state.get("turn")
    return turn["steps"][0] if turn and turn["steps"] and not state["ended"] else None


def phase(state: dict) -> str:
    if state["ended"]:
        return "ended"
    turn = state.get("turn")
    return turn["phase"] if turn else "ready"


def voting(state: dict) -> bool:
    turn = state.get("turn")
    return bool(turn) and turn["phase"] == VOTING and not state["ended"]


def ballots(turn: dict) -> dict[int, dict]:
    return {int(seat): vote for seat, vote in turn["votes"].items()}


def due(state: dict) -> list[int]:
    """Companions whose choice is still to be asked for, in seat order."""
    if not voting(state):
        return []
    return [seat for seat, vote in ballots(state["turn"]).items() if vote["status"] == WAITING]


def user_done(turn: dict) -> bool:
    return not turn["user_votes"] or turn["user"] is not None


def moves_open(state: dict) -> list[str]:
    """What the user may do now."""
    if state["ended"]:
        return []
    turn = state.get("turn")
    if turn is None:
        return ["next", "ask", "end"]
    if turn["phase"] == VOTING:
        moves = []
        if turn["user_votes"] and turn["user"] is None:
            moves += ["vote", "pass"]
        votes = ballots(turn).values()
        if any(vote["status"] == FAILED and vote["tries"] < turn["attempts"] for vote in votes):
            moves.append("retry")
        if (user_done(turn) and any(vote["status"] == FAILED for vote in votes)
                and all(vote["status"] != WAITING for vote in votes)):
            moves.append("reveal")
        return [*moves, "skip", "next", "ask", "end"]
    moves = ["next", "ask"]
    if turn["phase"] == REPLIES:
        moves.append("skip")
    if turn["phase"] == OPEN and turn["revealed"] and turn["talks"] < turn["talk_limit"]:
        moves.append("say")
    return [*moves, "end"]


def seat_to_move(state: dict) -> int | None:
    return None if state["ended"] else USER


# --- Changing the state --------------------------------------------------------------------

def _copy(state: dict) -> dict:
    return copy.deepcopy(state)


def _record(state: dict, speaker: int, event_type: str, text: str = "", **extra) -> dict:
    """Add a public line, shortening the oldest into the digest once there are too many."""
    state["seq"] += 1
    event = {"seq": state["seq"], "round": state["turn"]["number"] if state.get("turn") else 0, "speaker": speaker,
             "type": event_type, "text": text[:TEXT_CHARS], **extra}
    state["events"].append(event)
    while len(state["events"]) > EVENTS:
        old = state["events"].pop(0)
        if old.get("text"):
            name = "the user" if old["speaker"] == USER else state["players"][old["speaker"]]
            text = " ".join(old["text"].split())
            entry = f"{name}: {text[:DIGEST_LINE - 1] + '…' if len(text) > DIGEST_LINE else text}"
            state["digest"] = (f"{state['digest']} / {entry}" if state["digest"] else entry)[-DIGEST_CHARS:]
    return event


def _fair(seats: list[int], state: dict, rng: Random) -> int:
    """Whoever has brought up fewest questions, at random among equals."""
    fewest = min(state["asked"][seat] for seat in seats)
    return rng.choice(sorted(seat for seat in seats if state["asked"][seat] == fewest))


def _close_round(state: dict, result: str) -> None:
    """End the round: anything still planned or hidden is dropped, never revealed."""
    turn = state["turn"]
    if turn["result"] is None and result == "skipped":
        state["counts"]["skipped"] += 1
    turn["result"] = turn["result"] or result
    turn["steps"] = []
    turn["phase"] = OPEN
    if not turn["revealed"]:
        for vote in turn["votes"].values():
            vote.update(option=None, text="")


def _new_round(state: dict, *, mode: str, source: str, question: dict, by: int, to: int | None, voters: list[int],
               options: list[str], flipped: bool, serious: bool, involved: list[int], limits: Limits) -> dict:
    number = (state["turn"]["number"] if state.get("turn") else 0) + 1
    state["counts"]["rounds"] += 1
    state["turn"] = {
        "number": number, "id": uuid4().hex, "mode": mode, "source": source, "question": question,
        "options": options, "flipped": flipped, "by": by, "to": to, "involved": involved,
        "user_votes": mode == EVERYONE, "user": None, "attempts": limits.attempts,
        "votes": {str(seat): {"status": WAITING, "tries": 0, "option": None, "text": ""} for seat in voters},
        "phase": VOTING, "revealed": False, "tally": None, "steps": [], "done": [],
        "budget": {"used": 0, "limit": limits.reactions}, "automatic": limits.automatic,
        "talks": 0, "talk_limit": limits.talks, "result": None, "serious": serious,
    }
    return state["turn"]


def _shown_here(state: dict) -> list[str]:
    return [question_id for question_id, _ in state["shown"]]


def shown(state: dict, question: question_bank.Question) -> question_bank.Question:
    """`question` in the match's content language, or as written in a match saved before it had one."""
    language = state.get("content_language")
    return question.in_language(language) if language in localized.LANGUAGES else question


def _bank_round(state: dict, context: Context) -> None:
    bank = question_bank.load()
    seats = companions(state)
    pool = bank.eligible(list(seats.values()), state["category"], group=is_group(state), adult=context.adult)
    recent = [found for question_id in _shown_here(state)[-5:] if (found := bank.by_id(question_id))]
    question = selection.choose(pool, context.seen, _shown_here(state), recent, context.rng)
    if question is None:
        raise IllegalMove("questions_exhausted",
                          "There are no new questions of this kind for this table. Try another category, or end here.")
    owner = [seat for seat, key in seats.items() if key == question.persona]
    by = owner[0] if owner else _fair(list(seats), state, context.rng)
    state["asked"][by] += 1
    state["shown"].append([question.id, context.now])
    flipped = context.rng.random() < .5
    wording = shown(state, question)
    options = [wording.option_b, wording.option_a] if flipped else [wording.option_a, wording.option_b]
    _new_round(state, mode=EVERYONE, source="bank",
                      question={"id": question.id, "category": question.category, "persona": question.persona,
                                "text": wording.question},
                      by=by, to=None, voters=list(seats), options=options, flipped=flipped, serious=False,
                      involved=[], limits=context.limits)
    _record(state, by, "question", wording.question, options=options, mode=EVERYONE, source="bank",
            to=["everyone"], category=question.category)


def _custom_round(state: dict, move: Ask, context: Context) -> None:
    seats = companions(state)
    if move.to == EVERYONE:
        voters, to, mode = list(seats), None, EVERYONE
    else:
        chosen = [seat for seat, key in seats.items() if key == move.to]
        if not chosen:
            raise IllegalMove("not_at_table", "Choose a companion at this table.")
        voters, to, mode = chosen, chosen[0], "ask"
    involved = [seat for seat in context.named if seat in seats and seat != to][:1]
    state["counts"]["custom"] += 1
    _new_round(state, mode=mode, source="custom", question={"id": None, "category": None, "persona": None,
                                                            "text": move.question},
               by=USER, to=to, voters=voters, options=[move.option_a, move.option_b], flipped=False,
               serious=context.serious, involved=involved, limits=context.limits)
    _record(state, USER, "question", move.question, options=[move.option_a, move.option_b], mode=mode,
            source="custom", to=["everyone"] if to is None else [to])


def _tally(turn: dict) -> dict:
    """Counts and shares of the choices locked in, the user's included. Nobody else is counted."""
    picks = [vote["option"] for vote in ballots(turn).values() if vote["status"] == LOCKED]
    if turn["user"] in LETTERS:
        picks.append(turn["user"])
    total = len(picks)
    counts = {letter: picks.count(letter) for letter in LETTERS}
    share_a = round(100 * counts["A"] / total) if total else 0
    return {"A": counts["A"], "B": counts["B"], "total": total,
            "percent": {"A": share_a, "B": 100 - share_a if total else 0}}


def _plan_reactions(state: dict, rng: Random) -> list[dict]:
    """At most `automatic` reactions after a reveal: the companion with most reason to speak, never everyone.

    Asked a question of their own, the one the question brings in reacts to the answer. Otherwise a
    companion on the other side of a split speaks, or with everyone agreeing, one of them; alone with the
    user, the companion reacts to the user's choice only when there is one."""
    turn = state["turn"]
    if turn["serious"] or turn["automatic"] < 1:
        return []
    votes = {seat: vote["option"] for seat, vote in ballots(turn).items() if vote["status"] == LOCKED}
    seats = list(companions(state))
    if turn["mode"] == "ask":
        if turn["to"] not in votes:
            return []
        others = [seat for seat in seats if seat != turn["to"]]
        reactor = (turn["involved"] or [None])[0] or (rng.choice(others) if others else None)
        return [{"speaker": reactor, "role": REACT, "to": [turn["to"]], "optional": True}] if reactor else []
    picks = dict(votes)
    if turn["user"] in LETTERS:
        picks[USER] = turn["user"]
    if not votes or len(picks) < 2:
        return []
    if len(seats) == 1:
        return ([{"speaker": seats[0], "role": REACT, "to": [USER], "optional": True}]
                if USER in picks else [])
    sides = {letter: [seat for seat, pick in picks.items() if pick == letter] for letter in LETTERS}
    if sides["A"] and sides["B"]:
        smaller = min(LETTERS, key=lambda letter: (len(sides[letter]), letter))
        larger = "B" if smaller == "A" else "A"
        speakers = [seat for seat in sides[smaller] if seat != USER] or [seat for seat in sides[larger] if seat != USER]
        reactor = rng.choice(speakers)
        side = sides[larger] if reactor in sides[smaller] else sides[smaller]
        target = USER if USER in side else side[0]
        return [{"speaker": reactor, "role": REACT, "to": [target], "optional": True}]
    reactor = rng.choice(sorted(votes))
    return [{"speaker": reactor, "role": REACT, "to": [USER if USER in picks else
                                                          next(seat for seat in sorted(votes) if seat != reactor)],
             "optional": True}]


def _reveal_if_ready(state: dict, rng: Random) -> None:
    """Reveal once the user is done and every companion expected has chosen, abstained or been left out."""
    turn = state["turn"]
    votes = ballots(turn)
    if not user_done(turn) or any(vote["status"] in (WAITING, FAILED) for vote in votes.values()):
        return
    turn["revealed"] = True
    turn["tally"] = _tally(turn)
    picked = lambda letter: turn["options"][LETTERS.index(letter)]
    if turn["user_votes"]:
        _record(state, USER, "choice", "", option=turn["user"] if turn["user"] in LETTERS else None,
                **({"picked": picked(turn["user"])} if turn["user"] in LETTERS else {}))
        if turn["user"] in LETTERS:
            state["counts"]["answered"] += 1
    for seat, vote in votes.items():
        if vote["status"] == LOCKED:
            _record(state, seat, "vote", vote["text"], option=vote["option"], picked=picked(vote["option"]))
        elif vote["status"] == ABSTAINED:
            _record(state, seat, "vote", vote["text"], option=None, crisis=True)
        else:
            _record(state, seat, "vote", "", option=None, unavailable=True)
    if turn["tally"]["total"] >= 2:
        state["counts"]["agreed" if 0 in (turn["tally"]["A"], turn["tally"]["B"]) else "split"] += 1
    turn["steps"] = _plan_reactions(state, rng)
    turn["phase"] = REPLIES if turn["steps"] else OPEN
    if not turn["steps"]:
        turn["result"] = "done"


def play(state: dict, move: Move, context: Context) -> dict:
    """The state after the user's move, or IllegalMove. Never changes `state`."""
    validate(state)
    if state["ended"]:
        raise IllegalMove("match_finished", "This game has ended.")
    name = NAMES[type(move)]
    if name not in moves_open(state):
        raise IllegalMove("not_now", {
            "vote": "There's no question to choose on right now.",
            "say": "You can talk about it once the choices are revealed.",
            "retry": "Nobody's choice needs another try.",
            "reveal": "The choices aren't all in yet.",
        }.get(name, "That isn't possible right now."))
    state = _copy(state)
    turn = state.get("turn")
    if isinstance(move, End):
        return end(state, context.now)
    if isinstance(move, (Next, Ask)):
        if turn and turn["result"] is None:
            _close_round(state, "skipped" if turn["phase"] == VOTING else "done")
        if isinstance(move, Next):
            if move.category:
                state["category"] = move.category
            _bank_round(state, context)
        else:
            _custom_round(state, move, context)
        return state
    if isinstance(move, (Vote, Pass)):
        turn["user"] = move.option if isinstance(move, Vote) else "pass"
        _reveal_if_ready(state, context.rng)
        return state
    if isinstance(move, Retry):
        for vote in turn["votes"].values():
            if vote["status"] == FAILED and vote["tries"] < turn["attempts"]:
                vote["status"] = WAITING
        return state
    if isinstance(move, Reveal):
        for vote in turn["votes"].values():
            if vote["status"] == FAILED:
                vote["status"] = UNAVAILABLE
        _reveal_if_ready(state, context.rng)
        return state
    if isinstance(move, Say):
        speakers = [seat for seat in context.speakers if seat in companions(state)]
        if not speakers:
            raise IllegalMove("not_at_table", "Choose a companion at this table.")
        turn["talks"] += 1
        state["counts"]["talk"] += 1
        _record(state, USER, "message", move.text, to=["everyone"] if move.to == EVERYONE else [speakers[0]])
        turn["serious"] = turn["serious"] or context.serious
        turn["budget"] = {"used": 0, "limit": context.limits.follow_up}
        turn["steps"] = [{"speaker": speakers[0], "role": REPLY, "to": [USER], "optional": False},
                         *([] if context.serious else [{"speaker": seat, "role": REPLY, "to": [USER], "optional": True}
                                                       for seat in speakers[1:2]])]
        turn["phase"] = REPLIES
        return state
    # Skip: the round ends here. Choices not yet revealed stay hidden for good.
    _close_round(state, "skipped" if turn["phase"] == VOTING else "done")
    return state


# --- Companions' choices --------------------------------------------------------------------

def reserve_vote(state: dict, seat: int) -> dict:
    """Count one model request for `seat`'s choice, before it is made."""
    validate(state)
    if seat not in due(state):
        raise IllegalMove("nothing_pending", "Nobody needs to choose right now.")
    turn = state["turn"]
    if turn["votes"][str(seat)]["tries"] >= turn["attempts"]:
        raise IllegalMove("turn_budget_spent", "That's all the tries for this choice. Skip it, or go on without them.")
    state = _copy(state)
    state["turn"]["votes"][str(seat)]["tries"] += 1
    state["requests"] += 1
    return state


def owes(state: dict, round_id: str, seat: int, tries: int) -> bool:
    """Whether a choice asked for in round `round_id` on try `tries` may still be saved: the round is the
    same, still voting, and nothing has come back for that try."""
    turn = state.get("turn")
    if not voting(state) or turn["id"] != round_id or str(seat) not in turn["votes"]:
        return False
    vote = turn["votes"][str(seat)]
    return vote["status"] == WAITING and vote["tries"] == tries


def voted(state: dict, seat: int, option: str | None, text: str, *, crisis: bool = False, rng: Random) -> dict:
    """The state after `seat` chose `option` (a letter shown) and explained it in `text`. With `crisis`,
    the companion gave the safety reply instead of choosing, and the round turns serious."""
    validate(state)
    if not voting(state) or str(seat) not in state["turn"]["votes"]:
        raise IllegalMove("nothing_pending", "Nobody needs to choose right now.")
    if not crisis and option not in LETTERS:
        raise IllegalMove("invalid_choice", "A choice must be A or B.")
    state = _copy(state)
    turn = state["turn"]
    vote = turn["votes"][str(seat)]
    if vote["status"] != WAITING:
        raise IllegalMove("already_voted", "That choice is already in.")
    vote.update(status=ABSTAINED if crisis else LOCKED, option=None if crisis else option, text=text[:TEXT_CHARS])
    if crisis:
        turn["serious"] = True
    _reveal_if_ready(state, rng)
    return state


def vote_failed(state: dict, seat: int) -> dict:
    """`seat`'s latest try gave nothing usable. Its earlier choice, if any, is never replaced by a guess."""
    validate(state)
    if not voting(state) or str(seat) not in state["turn"]["votes"]:
        raise IllegalMove("nothing_pending", "Nobody needs to choose right now.")
    state = _copy(state)
    vote = state["turn"]["votes"][str(seat)]
    if vote["status"] == WAITING:
        vote["status"] = FAILED
    return state


# --- Lines after the reveal ------------------------------------------------------------------

def reserve(state: dict) -> dict:
    """Count one model request for the next planned line, before it is made."""
    validate(state)
    turn = state.get("turn")
    if step(state) is None:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    if turn["budget"]["used"] >= turn["budget"]["limit"]:
        raise IllegalMove("turn_budget_spent", "That's all the replies for this round. Move on to the next question.")
    state = _copy(state)
    state["turn"]["budget"]["used"] += 1
    state["requests"] += 1
    return state


def _prune(turn: dict) -> None:
    if turn["budget"]["used"] >= turn["budget"]["limit"]:
        turn["steps"] = [item for item in turn["steps"] if not item["optional"]]


def _finish_lines(state: dict) -> None:
    turn = state["turn"]
    _prune(turn)
    if not turn["steps"]:
        turn["phase"] = OPEN
        turn["result"] = turn["result"] or "done"


def said(state: dict, text: str, *, crisis: bool = False, named: tuple[int, ...] = ()) -> dict:
    """The state after the next line's speaker said `text`. `named` are seats it speaks to or about."""
    validate(state)
    pending = step(state)
    if pending is None:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    state = _copy(state)
    turn = state["turn"]
    turn["steps"].pop(0)
    turn["done"].append({"speaker": pending["speaker"], "role": pending["role"]})
    _record(state, pending["speaker"], EVENT_TYPE[pending["role"]], text, to=pending["to"], role=pending["role"],
            **({"crisis": True} if crisis else {}))
    if crisis:
        turn["serious"] = True
        turn["steps"] = []
    elif not turn["steps"] and is_group(state) and not turn["serious"]:
        # A companion the line brings up, who hasn't spoken since the reveal, may answer it once.
        spoken = {item["speaker"] for item in turn["done"]}
        joining = [seat for seat in named if seat not in (USER, pending["speaker"]) and seat not in spoken][:1]
        turn["steps"] = [{"speaker": seat, "role": REACT, "to": [pending["speaker"]], "optional": True}
                         for seat in joining]
    _finish_lines(state)
    return state


def drop(state: dict) -> dict:
    """Give up on the next line, which must be optional, as when it failed."""
    validate(state)
    pending = step(state)
    if pending is None or not pending["optional"]:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    state = _copy(state)
    state["turn"]["steps"].pop(0)
    _finish_lines(state)
    return state


# --- Ending ---------------------------------------------------------------------------------

def end(state: dict, now: int) -> dict:
    """The finished match: counts kept, everything written and chosen erased."""
    state = _copy(state)
    turn = state.get("turn")
    if turn and turn["result"] is None:
        _close_round(state, "skipped" if turn["phase"] == VOTING else "done")
    state["ended"], state["ended_at"] = True, state.get("ended_at") or now
    return erase(state)


def erase(state: dict) -> dict:
    """Remove everything anyone wrote or chose, keeping counts and the question IDs shown. Used when a match
    ends, is abandoned or is replaced by a new one."""
    state = _copy(state)
    state["events"], state["digest"], state["erased"] = [], "", True
    turn = state.get("turn")
    if turn:
        turn.update(question={"id": turn["question"].get("id"), "category": turn["question"].get("category"),
                              "persona": turn["question"].get("persona"), "text": ""},
                    options=["", ""], user=None, tally=None, steps=[], involved=[])
        for vote in turn["votes"].values():
            vote.update(option=None, text="")
    return state


# --- What the browser sees --------------------------------------------------------------------

STATUS_SHOWN = {WAITING: "thinking", LOCKED: "ready", FAILED: "failed", ABSTAINED: "ready", UNAVAILABLE: "unavailable"}


def public_round(turn: dict) -> dict:
    """The round as the user may see it. Until the reveal, a companion's choice and words are hidden and
    only whether it has chosen shows; the user's own choice is theirs to see."""
    votes = ballots(turn)
    shown = {
        "number": turn["number"], "mode": turn["mode"], "source": turn["source"], "by": turn["by"], "to": turn["to"],
        "question": {"text": turn["question"]["text"], "category": turn["question"]["category"],
                     "options": list(turn["options"])},
        "user_votes": turn["user_votes"], "my_choice": turn["user"], "phase": turn["phase"],
        "revealed": turn["revealed"], "result": turn["result"], "serious": turn["serious"],
        "voters": [{"seat": seat, "status": STATUS_SHOWN[vote["status"]],
                    "can_retry": vote["status"] == FAILED and vote["tries"] < turn["attempts"]}
                   for seat, vote in votes.items()],
        "steps": [{"speaker": item["speaker"], "role": item["role"], "optional": item["optional"]}
                  for item in turn["steps"]],
        # No counts or limits: only whether the next line can still be tried.
        "stuck": bool(turn["steps"]) and turn["budget"]["used"] >= turn["budget"]["limit"],
        "tally": None, "choices": [],
    }
    if turn["revealed"]:
        shown["tally"] = turn["tally"]
        shown["choices"] = ([{"seat": USER, "option": turn["user"] if turn["user"] in LETTERS else None}]
                            if turn["user_votes"] else [])
        shown["choices"] += [{"seat": seat, "option": vote["option"],
                              "status": "chose" if vote["status"] == LOCKED else
                              "safety" if vote["status"] == ABSTAINED else "unavailable"}
                             for seat, vote in votes.items()]
    return shown


def view(state: dict, now: int | None = None) -> dict:
    turn = state.get("turn")
    ended_at = state.get("ended_at") or now
    return {
        "phase": phase(state), "players": state["players"], "category": state["category"],
        "round": public_round(turn) if turn else None,
        "events": [dict(event) for event in state["events"]], "earlier": bool(state["digest"]),
        "counts": dict(state["counts"]), "moves": moves_open(state), "erased": state["erased"],
        "started_at": state["started_at"], "ended_at": state.get("ended_at"),
        "duration_s": max(0, (ended_at - state["started_at"]) // 1000) if ended_at else None,
    }


def preview(state: dict) -> dict:
    """What a list of matches shows."""
    turn = state.get("turn")
    return {"phase": phase(state), "players": state["players"], "category": state["category"],
            "round": turn["number"] if turn else 0, "counts": dict(state["counts"])}
