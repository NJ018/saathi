"""Truth or Dare's rules: whose turn it is, who asks, what is pending, and the public record of the match.

Pure functions over a JSON state. Seat 0 is the user and seats 1-3 are companions, named in
`state["players"]`. Nothing here calls a model: when a companion has to say something written for the
moment, the turn holds a planned *step*, and the service has the chat pipeline write it, then hands
the text back through `said`. Every step is tried at most as often as the exchange's budget allows,
failed attempts included.

A turn: the next participant comes from a shuffled cycle in which everyone plays once. The user picks
Truth or Dare and a companion asks a prompt from the bank, or a companion picks and the user writes the
challenge (or lets another companion write one). Then come the answer, the planned replies, and a
completed turn where the user may keep talking or start the next one. There are no points, winners,
timers or levels, and skipping costs nothing.

The public record (`events`) is kept while the match is unfinished, the newest EVENTS of them in full
and older ones shortened into `digest`. Ending the match erases both and keeps only counts and the IDs
of prompts shown, which `selection` uses so the account rarely hears a prompt twice.

A match shows bank prompts in one content language, `content_language`, set from the account's saved
preference when the match begins: English for English, Hinglish for Hindi and Hinglish. The table's own
talk still follows what the user writes. A match saved before it had a content language shows each
prompt as it was written. Prompts are chosen and remembered by ID, so the language never changes which
prompts come up.
"""
import copy
from dataclasses import dataclass, field
from random import Random

from app.games import localized
from app.games.base import IllegalMove
from app.games.truth_or_dare import bank as prompt_bank
from app.games.truth_or_dare import selection
from app.games.truth_or_dare.lines import line
from app.graph.context import content_language

SCHEMA = 1
USER = 0
KINDS = ("truth", "dare")
EVENTS = 80                 # newest public lines kept in full
DIGEST_CHARS = 1_500        # older ones, shortened
DIGEST_LINE = 80
TEXT_CHARS = 1_200          # longest stored line
# Phases of a turn.
CHOOSE, CHALLENGE, RESPOND, REPLIES, OPEN = "choose", "challenge", "respond", "replies", "open"
# What a planned step writes.
ASK, PERFORM, FOLLOW_UP, REACT, COMEBACK, REPLY = "ask", "perform", "follow_up", "react", "comeback", "reply"
EVENT_TYPE = {ASK: "challenge", PERFORM: "answer", FOLLOW_UP: "reaction", REACT: "reaction", COMEBACK: "reaction",
              REPLY: "reply"}


@dataclass(frozen=True)
class Limits:
    exchange: int = 3       # model requests for a challenge, its answer and the reactions
    follow_up: int = 2      # for each message the user adds afterwards
    talks: int = 3          # messages the user may add to one turn


@dataclass(frozen=True)
class Context:
    """What the service knows that the rules don't: the time, randomness and facts about the account."""

    now: int
    rng: Random
    seen: dict[str, int] = field(default_factory=dict)   # the account's prompt history, from its other matches
    adult: bool = False
    named: tuple[int, ...] = ()       # seats the user's text names, found by the service
    speakers: tuple[int, ...] = ()    # who answers a message the user adds, decided by the service
    serious: bool = False             # the user's text looks like distress: no banter after it
    limits: Limits = Limits()


# --- Moves ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Spin:
    """Start the next turn."""


@dataclass(frozen=True)
class Choose:
    kind: str


@dataclass(frozen=True)
class Challenge:
    """The user's own truth or dare for the companion whose turn it is."""

    text: str


@dataclass(frozen=True)
class Delegate:
    """Let another companion (or any of them, when None) write the challenge."""

    companion: str | None


@dataclass(frozen=True)
class Respond:
    """The user's answer to a truth, or how they did the dare."""

    text: str


@dataclass(frozen=True)
class Say:
    """Something the user adds once a turn is done. `to` is a companion, "everyone" or None."""

    text: str
    to: str | None


@dataclass(frozen=True)
class Skip:
    pass


@dataclass(frozen=True)
class End:
    pass


Move = Spin | Choose | Challenge | Delegate | Respond | Say | Skip | End


def parse(action: dict) -> Move:
    kind = action.get("type") if isinstance(action, dict) else None
    text = action.get("text") if isinstance(action, dict) else None
    if kind == "spin":
        return Spin()
    if kind == "choose" and action.get("kind") in KINDS:
        return Choose(action["kind"])
    if kind in ("challenge", "respond", "say") and isinstance(text, str) and text.strip():
        text = text.strip()
        if kind == "challenge":
            return Challenge(text)
        if kind == "respond":
            return Respond(text)
        to = action.get("to")
        return Say(text, to if isinstance(to, str) else None)
    if kind == "delegate" and (action.get("companion") is None or isinstance(action.get("companion"), str)):
        return Delegate(action.get("companion"))
    if kind == "skip":
        return Skip()
    if kind == "end":
        return End()
    raise IllegalMove("invalid_move", "That isn't a Truth or Dare move.")


def stored(move: Move, turn: int | None) -> dict:
    """The permanent record of a move (a game_moves row). Never the text itself."""
    record: dict = {"type": {Spin: "spin", Choose: "choose", Challenge: "challenge", Delegate: "delegate",
                             Respond: "respond", Say: "say", Skip: "skip", End: "end"}[type(move)]}
    if turn is not None:
        record["turn"] = turn
    if isinstance(move, Choose):
        record["kind"] = move.kind
    if isinstance(move, (Challenge, Respond, Say)):
        record["chars"] = len(move.text)
    return record


# --- State ---------------------------------------------------------------------------------

def new_state(companions: list[str], language: str, now: int) -> dict:
    if not 1 <= len(companions) <= 3 or len(set(companions)) != len(companions):
        raise IllegalMove("invalid_players", "Truth or Dare needs one to three different companions.")
    return {"schema": SCHEMA, "players": ["user", *companions], "language": language,
            "content_language": content_language(language), "started_at": now, "ended_at": None, "cycle": [],
            "last_active": None, "asked": [0] * (len(companions) + 1), "turn": None,
            "events": [], "digest": "", "seq": 0, "shown": [],
            "counts": {"turns": 0, "truths": 0, "dares": 0, "skipped": 0, "talk": 0}, "requests": 0,
            "ended": False, "erased": False}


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


# --- Reading the state ---------------------------------------------------------------------

def step(state: dict) -> dict | None:
    """The next planned step, or None."""
    turn = state.get("turn")
    return turn["steps"][0] if turn and turn["steps"] and not state["ended"] else None


def phase(state: dict) -> str:
    if state["ended"]:
        return "ended"
    turn = state.get("turn")
    return turn["phase"] if turn else "ready"


def answered(turn: dict) -> bool:
    """Whether the turn's challenge has been answered or done."""
    return turn["answered"]


def only_optional_left(turn: dict) -> bool:
    return turn["phase"] == REPLIES and bool(turn["steps"]) and all(item["optional"] for item in turn["steps"])


def moves_open(state: dict) -> list[str]:
    """What the user may do now."""
    if state["ended"]:
        return []
    turn = state.get("turn")
    if turn is None:
        return ["spin", "end"]
    current = turn["phase"]
    moves = {CHOOSE: ["choose", "skip"], CHALLENGE: ["challenge", "delegate", "skip"], RESPOND: ["respond", "skip"],
             REPLIES: ["skip"], OPEN: ["spin"]}[current][:]
    if current == CHALLENGE and len(state["players"]) < 3:
        moves.remove("delegate")
    if current == OPEN and turn["result"] == "done" and turn["talks"] < turn["talk_limit"]:     # a skip moves on
        moves.append("say")
    if only_optional_left(turn):
        moves.append("spin")
    return [*moves, "end"]


def seat_to_move(state: dict) -> int | None:
    if state["ended"]:
        return None
    pending = step(state)
    return pending["speaker"] if pending else USER


# --- Changing the state --------------------------------------------------------------------

def _copy(state: dict) -> dict:
    return copy.deepcopy(state)


def _record(state: dict, speaker: int, event_type: str, text: str = "", **extra) -> dict:
    """Add a public line, shortening the oldest into the digest once there are too many."""
    state["seq"] += 1
    event = {"seq": state["seq"], "turn": state["turn"]["number"] if state.get("turn") else 0, "speaker": speaker,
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


def _next_active(state: dict, rng: Random) -> int:
    """Everyone once per cycle, in a new random order each time, never the same seat twice running."""
    if not state["cycle"]:
        order = list(range(len(state["players"])))
        rng.shuffle(order)
        if order[0] == state["last_active"] and len(order) > 1:
            order[0], order[1] = order[1], order[0]
        state["cycle"] = order
    seat = state["cycle"].pop(0)
    state["last_active"] = seat
    return seat


def _new_turn(state: dict, active: int, limits: Limits) -> dict:
    number = (state["turn"]["number"] if state.get("turn") else 0) + 1
    state["turn"] = {"number": number, "active": active, "asker": None, "kind": None, "phase": CHOOSE,
                     "source": None, "prompt": None, "involved": [], "steps": [], "done": [], "answered": False,
                     "budget": {"used": 0, "limit": limits.exchange}, "talks": 0, "talk_limit": limits.talks,
                     "result": None, "serious": False}
    return state["turn"]


def _close_turn(state: dict, result: str) -> None:
    turn = state["turn"]
    if turn["result"] is None:
        state["counts"]["turns"] += 1
        if result == "skipped":
            state["counts"]["skipped"] += 1
        else:
            state["counts"]["truths" if turn["kind"] == "truth" else "dares"] += 1
    turn["result"] = turn["result"] or result
    turn["steps"] = []
    turn["phase"] = OPEN


def _shown_here(state: dict) -> list[str]:
    return [prompt_id for prompt_id, _ in state["shown"]]


def _available(state: dict, seat: int, kind: str, context: Context) -> list[prompt_bank.Prompt]:
    used = set(_shown_here(state))
    return [prompt for prompt in prompt_bank.load().eligible(state["players"][seat], kind, group=is_group(state),
                                                             adult=context.adult) if prompt.id not in used]


def shown(state: dict, prompt: prompt_bank.Prompt) -> prompt_bank.Prompt:
    """`prompt` in the match's content language, or as written in a match saved before it had one."""
    language = state.get("content_language")
    return prompt.in_language(language) if language in localized.LANGUAGES else prompt


def _fair(seats: list[int], state: dict, rng: Random) -> int:
    """Whoever has asked least, at random among equals."""
    fewest = min(state["asked"][seat] for seat in seats)
    return rng.choice(sorted(seat for seat in seats if state["asked"][seat] == fewest))


def _ask_user(state: dict, kind: str, context: Context) -> None:
    """A companion asks the user a prompt from the bank."""
    turn = state["turn"]
    choices = {seat: found for seat in companions(state) if (found := _available(state, seat, kind, context))}
    if not choices:
        raise IllegalMove("prompts_exhausted", "There are no new prompts of that kind for this table. Try the other one.")
    asker = _fair(list(choices), state, context.rng)
    bank = prompt_bank.load()
    recent = [found for prompt_id in _shown_here(state)[-5:] if (found := bank.by_id(prompt_id))]
    prompt = selection.choose(choices[asker], context.seen, _shown_here(state), recent, context.rng)
    state["asked"][asker] += 1
    state["shown"].append([prompt.id, context.now])
    turn.update(asker=asker, kind=kind, source="bank", prompt=prompt.id, category=prompt.category, phase=RESPOND)
    _record(state, asker, "challenge", shown(state, prompt).text, kind=kind, to=[USER], source="bank",
            prompt=prompt.id, intro=line(state["players"][asker], kind, state["language"], context.rng))


def _plan_answer(state: dict, context: Context) -> None:
    """After the user's answer: the asker responds, and someone the answer names may add a word."""
    turn = state["turn"]
    steps = [{"speaker": turn["asker"], "role": FOLLOW_UP, "to": [USER], "optional": False}]
    if not context.serious:
        steps += [{"speaker": seat, "role": REACT, "to": [USER], "optional": True}
                  for seat in context.named if seat not in (USER, turn["asker"])][:1]
    turn["steps"] = steps
    turn["phase"] = REPLIES


def _plan_performance(state: dict) -> None:
    """After a companion is challenged: it answers, and anyone the challenge drags in reacts."""
    turn = state["turn"]
    active, involved = turn["active"], turn["involved"]
    to = involved or [turn["asker"]]
    steps = [{"speaker": active, "role": PERFORM, "to": to, "optional": False}]
    if involved:
        steps.append({"speaker": involved[0], "role": REACT, "to": [active], "optional": False})
        if turn["kind"] == "dare":
            steps.append({"speaker": active, "role": COMEBACK, "to": [involved[0]], "optional": True})
    elif turn["asker"] != USER:
        steps.append({"speaker": turn["asker"], "role": REACT, "to": [active], "optional": False})
    turn["steps"] = steps
    turn["phase"] = REPLIES


def _skip_line(state: dict, context: Context) -> None:
    """A companion lets a skipped challenge go. Nothing is said once it was answered or the turn was done."""
    turn = state["turn"]
    if answered(turn) or turn["result"] is not None:
        return
    if turn["active"] == USER:
        speaker = turn["asker"] or _fair(list(companions(state)), state, context.rng)
        _record(state, speaker, "skip", line(state["players"][speaker], "skip", state["language"], context.rng))
    else:
        speaker = turn["active"]
        _record(state, speaker, "skip", line(state["players"][speaker], "passed", state["language"], context.rng))


def play(state: dict, move: Move, context: Context) -> dict:
    """The state after the user's move, or IllegalMove. Never changes `state`."""
    validate(state)
    if state["ended"]:
        raise IllegalMove("match_finished", "This game has ended.")
    name = stored(move, None)["type"]
    if name not in moves_open(state):
        raise IllegalMove("not_now", {
            "spin": "Finish this turn first, or skip it.",
            "say": "You can keep talking once this turn is done.",
        }.get(name, "That isn't possible right now."))
    state = _copy(state)
    turn = state.get("turn")
    if isinstance(move, End):
        return end(state, context.now)
    if isinstance(move, Spin):
        if turn and turn["result"] is None:
            _close_turn(state, "done")
        turn = _new_turn(state, _next_active(state, context.rng), context.limits)
        _record(state, turn["active"], "turn")
        if turn["active"] != USER:
            kind = context.rng.choice(KINDS)
            turn.update(kind=kind, phase=CHALLENGE)
            _record(state, turn["active"], "pick", line(state["players"][turn["active"]], f"pick_{kind}",
                                                         state["language"], context.rng), kind=kind)
        return state
    if isinstance(move, Choose):
        _ask_user(state, move.kind, context)
        return state
    if isinstance(move, Challenge):
        involved = [seat for seat in context.named if seat not in (USER, turn["active"])][:1]
        turn.update(asker=USER, source="user", involved=involved)
        _record(state, USER, "challenge", move.text, kind=turn["kind"], to=[turn["active"], *involved], source="user")
        _plan_performance(state)
        return state
    if isinstance(move, Delegate):
        others = [seat for seat in companions(state) if seat != turn["active"]]
        if move.companion is not None:
            chosen = [seat for seat in others if state["players"][seat] == move.companion]
            if not chosen:
                raise IllegalMove("not_at_table", "Choose another companion at this table.")
            asker = chosen[0]
        else:
            asker = _fair(others, state, context.rng)
        state["asked"][asker] += 1
        turn.update(asker=asker, source="companion", phase=REPLIES,
                    steps=[{"speaker": asker, "role": ASK, "to": [turn["active"]], "optional": False}])
        return state
    if isinstance(move, Respond):
        _record(state, USER, "answer", move.text, to=[turn["asker"]])
        turn["answered"] = True
        turn["serious"] = context.serious
        _plan_answer(state, context)
        return state
    if isinstance(move, Say):
        speakers = [seat for seat in context.speakers if seat in companions(state)]
        if not speakers:
            raise IllegalMove("not_at_table", "Choose a companion at this table.")
        turn["talks"] += 1
        state["counts"]["talk"] += 1
        everyone = move.to == "everyone"
        _record(state, USER, "message", move.text, to=["everyone"] if everyone else [speakers[0]])
        turn["serious"] = turn["serious"] or context.serious
        turn["budget"] = {"used": 0, "limit": context.limits.follow_up}
        quiet = context.serious
        turn["steps"] = [{"speaker": speakers[0], "role": REPLY, "to": [USER], "optional": False},
                         *([] if quiet else [{"speaker": seat, "role": REPLY, "to": [USER], "optional": True}
                                             for seat in speakers[1:2]])]
        turn["phase"] = REPLIES
        return state
    # Skip: the turn ends here, with nothing held against anyone.
    _skip_line(state, context)
    _close_turn(state, "done" if answered(turn) else "skipped")
    return state


def reserve(state: dict) -> dict:
    """Count one model request for the next step, before it is made. IllegalMove once the budget is spent."""
    validate(state)
    turn = state.get("turn")
    if step(state) is None:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    if turn["budget"]["used"] >= turn["budget"]["limit"]:
        raise IllegalMove("turn_budget_spent", "That's all the replies for this turn. Skip ahead or start the next one.")
    state = _copy(state)
    state["turn"]["budget"]["used"] += 1
    state["requests"] += 1
    return state


def _prune(turn: dict) -> None:
    """Optional steps go once there is no budget left to try them."""
    if turn["budget"]["used"] >= turn["budget"]["limit"]:
        turn["steps"] = [item for item in turn["steps"] if not item["optional"]]


def said(state: dict, text: str, *, crisis: bool = False, named: tuple[int, ...] = ()) -> dict:
    """The state after the next step's speaker said `text`. `named` are seats the text speaks to or about."""
    validate(state)
    pending = step(state)
    if pending is None:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    state = _copy(state)
    turn = state["turn"]
    turn["steps"].pop(0)
    turn["done"].append({"speaker": pending["speaker"], "role": pending["role"]})
    turn["answered"] = turn["answered"] or pending["role"] == PERFORM
    _record(state, pending["speaker"], EVENT_TYPE[pending["role"]], text, to=pending["to"], role=pending["role"],
            **({"crisis": True} if crisis else {}), **({"kind": turn["kind"], "source": "companion"} if pending["role"] == ASK else {}))
    if crisis:
        # Safety information ends the banter for this turn.
        turn["serious"] = True
        turn["steps"] = []
    elif pending["role"] == ASK:
        involved = [seat for seat in named if seat not in (USER, turn["active"], pending["speaker"])][:1]
        turn["involved"] = involved
        _plan_performance(state)
        if involved:
            # The budget can't stretch to both: the companion dragged in reacts, not the one who asked.
            turn["steps"] = [item for item in turn["steps"] if item["role"] != COMEBACK]
    elif not turn["steps"] and pending["role"] in (PERFORM, REPLY, FOLLOW_UP) and is_group(state) and not turn["serious"]:
        # Someone the reply brings up, who hasn't spoken in this exchange, may answer.
        spoken = {item["speaker"] for item in turn["done"]}
        joining = [seat for seat in named if seat not in (USER, pending["speaker"]) and seat not in spoken][:1]
        turn["steps"] = [{"speaker": seat, "role": REACT, "to": [pending["speaker"]], "optional": True} for seat in joining]
    _prune(turn)
    if not turn["steps"]:
        _close_turn(state, "done")
    return state


def drop(state: dict) -> dict:
    """Give up on the next step, which must be optional, as when it failed. The turn still counts."""
    validate(state)
    pending = step(state)
    if pending is None or not pending["optional"]:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    state = _copy(state)
    turn = state["turn"]
    turn["steps"].pop(0)
    _prune(turn)
    if not turn["steps"]:
        _close_turn(state, "done")
    return state


def end(state: dict, now: int) -> dict:
    """The finished match: counts kept, conversation erased."""
    state = _copy(state)
    turn = state.get("turn")
    if turn and turn["result"] is None:
        if answered(turn):
            _close_turn(state, "done")
        else:
            turn["steps"] = []
            turn["phase"] = OPEN
    state["ended"], state["ended_at"] = True, state.get("ended_at") or now
    return erase(state)


def erase(state: dict) -> dict:
    """Remove everything anyone wrote, keeping counts and the prompt IDs shown. Used when a match ends,
    is abandoned or is replaced by a new one."""
    state = _copy(state)
    state["events"], state["digest"], state["erased"] = [], "", True
    if state.get("turn"):
        state["turn"]["steps"] = []
    return state


# --- What the browser sees --------------------------------------------------------------------

def view(state: dict, now: int | None = None) -> dict:
    turn = state.get("turn")
    ended_at = state.get("ended_at") or now
    public_turn = None
    if turn:
        public_turn = {key: turn[key] for key in ("number", "active", "asker", "kind", "source", "involved", "result",
                                                  "serious")}
        # No counts or limits: only whether the next line can still be tried.
        public_turn.update(phase=turn["phase"], steps=[{"speaker": item["speaker"], "role": item["role"],
                                                         "optional": item["optional"]} for item in turn["steps"]],
                           stuck=bool(turn["steps"]) and turn["budget"]["used"] >= turn["budget"]["limit"])
    return {
        "phase": phase(state), "players": state["players"], "turn": public_turn,
        "events": [dict(event) for event in state["events"]], "earlier": bool(state["digest"]),
        "counts": dict(state["counts"]), "moves": moves_open(state), "erased": state["erased"],
        "started_at": state["started_at"], "ended_at": state.get("ended_at"),
        "duration_s": max(0, (ended_at - state["started_at"]) // 1000) if ended_at else None,
    }


def preview(state: dict) -> dict:
    """What a list of matches shows."""
    turn = state.get("turn")
    return {"phase": phase(state), "players": state["players"], "turn": turn["number"] if turn else 0,
            "counts": dict(state["counts"])}
