"""20 Questions' rules: two players, two secrets, alternating turns and an attempt counter each.

Pure functions over a JSON state. Seat 0 is the user and seat 1 their one companion. Each holds a secret
from the same category (`state["mysteries"][seat]`): the user writes theirs or has the game pick one, and
the companion's always comes from the bank, never the same thing as the user's. Both are locked before
the first turn and never change. Nothing here calls a model: the companion's question or guess, and its
answer to a question its secret's facts don't cover, come from the service and are handed back through
`acted` and `host_said`, which check them again before anything is recorded.

The user always goes first, and turns alternate. On their turn a player asks one clue question about the
other's secret, which the other answers, or makes one final guess, which the game judges (the user judges
a guess at a secret of their own that the game can't). Either uses one of that player's MAX_ATTEMPTS once
it is answered or judged; answering uses nothing. A correct guess wins at once. A player whose attempts are
used up only answers from then on, and when both have used theirs the game is a draw. The companion may
make a final guess only once it has `threshold` answered questions of its own (a number from 10 to 15,
drawn once per match and never shown); the user may guess on any turn. A failed request, a skipped turn
and a refused question cost nothing.

The two investigations are kept apart: each `log` entry belongs to the seat that asked or guessed, and only
the companion's own reach its guessing request. Its secret reaches only its own answering request.

The public record (`events`) is kept while the match is unfinished, the newest EVENTS in full and older
ones shortened into `digest`. Ending the match erases it and every written word, the user's own secret
included, keeping counts, answer words, verdicts and the bank mysteries' IDs and names.

A match has one content language, `content_language`, set from the account's saved preference when it
begins: English for English, Hinglish for Hindi and Hinglish. Wherever a bank secret's name is shown (the
reveal, the result, the user's own card and the match list), it is the mystery's display name in that
language (`shown_name`). The saved secret keeps its canonical answer and aliases, and only those judge a
guess, so a guess in any language finds the same thing. A match saved before it had a content language
shows each secret's stored answer, as it always did.

Matches saved before this (schema 1: one host and a team sharing one counter) are read by legacy.py and
never played under these rules.
"""
import copy
from dataclasses import dataclass, field
from random import Random
from uuid import uuid4

from app.games import localized
from app.games.base import IllegalMove
from app.games.twenty_questions import bank as mystery_bank
from app.games.twenty_questions import lines, selection, wording
from app.graph.context import content_language

SCHEMA = 2
USER, COMPANION = 0, 1
MAX_ATTEMPTS = 20           # each
THRESHOLD = (10, 15)        # the companion's answered questions before it may guess, drawn once per match
EVENTS = 80                 # newest public lines kept in full
DIGEST_CHARS = 1_500        # older ones, shortened
DIGEST_LINE = 80
TEXT_CHARS = 1_200          # longest stored line
SECRET_WORDS, ALIASES = 6, 8
SURPRISE = "surprise"       # the game picks the category, and both players are told it
CATEGORIES = mystery_bank.CATEGORIES
# Phases of a turn: the user choosing their secret, a player asking or guessing, the other answering a
# question, the user judging a guess at their own secret that the game can't, and the game being over.
SECRET, ACTING, ANSWERING, JUDGING, OVER = "secret", "acting", "answering", "judging", "over"
# Whether the request the companion owes may be made now, or its last try failed.
READY, FAILED = "ready", "failed"
REACT, REPLY = "react", "reply"
EVENT_TYPE = {REACT: "reaction", REPLY: "reply"}
# Results, from the user's side as match outcomes are. ENDED is a game stopped before anyone won.
WIN, LOSS, DRAW, ENDED = "win", "loss", "draw", "ended"
ANSWERS = wording.ANSWERS


@dataclass(frozen=True)
class Limits:
    action_attempts: int = 3    # model requests for the companion's question or guess
    host_attempts: int = 2      # for its answer, about its own secret, that the facts don't cover
    closing_reactions: int = 1  # its line once the game is over (0 turns it off)
    follow_up: int = 2          # for each message the user adds
    talks: int = 3              # messages the user may add during one turn


@dataclass(frozen=True)
class Context:
    """What the service knows that the rules don't: the time, randomness and facts about the account."""

    now: int
    rng: Random
    seen: dict[str, int] = field(default_factory=dict)     # mystery id: last shown, across the account
    adult: bool = False
    language: str = "english"       # for the companion's local lines
    named: tuple[int, ...] = ()     # companions the user's text speaks to or about
    speakers: tuple[int, ...] = ()  # who answers a message the user adds, in order
    serious: bool = False           # the user's text matched the crisis check
    limits: Limits = Limits()


# --- Moves ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Secret:
    """The user locks their secret: their own words, or one the game picks from the match's category."""

    text: str | None
    aliases: tuple[str, ...] = ()
    from_bank: bool = False


@dataclass(frozen=True)
class Question:
    text: str


@dataclass(frozen=True)
class Guess:
    text: str


@dataclass(frozen=True)
class HostAnswer:
    """The user answers the companion's question about the user's secret."""

    answer: str


@dataclass(frozen=True)
class Judge:
    """The user says whether a guess the game couldn't judge names their secret."""

    correct: bool


@dataclass(frozen=True)
class Skip:
    """Go on after the companion couldn't take its turn or answer: no attempt is used."""


@dataclass(frozen=True)
class Retry:
    """Ask the companion again after its request failed."""


@dataclass(frozen=True)
class Say:
    """Table talk: something the user says to the companion. Never a question in the game."""

    text: str
    to: str | None


@dataclass(frozen=True)
class End:
    pass


Move = Secret | Question | Guess | HostAnswer | Judge | Skip | Retry | Say | End
NAMES = {Secret: "secret", Question: "question", Guess: "guess", HostAnswer: "host_answer", Judge: "judge",
         Skip: "skip", Retry: "retry", Say: "say", End: "end"}


def _text(action: dict, key: str) -> str | None:
    value = action.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse(action: dict) -> Move:
    kind = action.get("type") if isinstance(action, dict) else None
    if kind == "secret":
        aliases = action.get("aliases") or []
        if isinstance(aliases, list) and all(isinstance(alias, str) for alias in aliases):
            text = _text(action, "text")
            from_bank = action.get("from_bank") is True
            if text or from_bank:
                return Secret(None if from_bank else text, tuple(alias.strip() for alias in aliases if alias.strip()),
                              from_bank)
    if kind in ("question", "guess") and (text := _text(action, "text")):
        return Question(text) if kind == "question" else Guess(text)
    if kind == "host_answer" and action.get("answer") in ANSWERS:
        return HostAnswer(action["answer"])
    if kind == "judge" and isinstance(action.get("correct"), bool):
        return Judge(action["correct"])
    if kind == "say" and (text := _text(action, "text")):
        to = action.get("to")
        return Say(text, to if isinstance(to, str) else None)
    simple = {"skip": Skip, "retry": Retry, "end": End}
    if kind in simple:
        return simple[kind]()
    raise IllegalMove("invalid_move", "That isn't a 20 Questions move.")


def stored(move: Move, turn: int | None) -> dict:
    """The permanent record of a move (a game_moves row). Never its words, and never the secret."""
    record: dict = {"type": NAMES[type(move)]}
    if turn is not None:
        record["turn"] = turn
    if isinstance(move, Secret):
        record["source"] = "bank" if move.from_bank else "custom"
    if isinstance(move, (Question, Guess, Say)):
        record["chars"] = len(move.text)
    if isinstance(move, HostAnswer):
        record["answer"] = move.answer
    if isinstance(move, Judge):
        record["correct"] = move.correct
    return record


# --- Setting up ----------------------------------------------------------------------------

def secret_problem(text: str | None, aliases: tuple[str, ...] | list[str]) -> str:
    """Why the user's own secret can't be locked, or ""."""
    if not text or not text.strip():
        return "Write your secret word, or let the game pick one for you."
    if len(text.strip()) > wording.GUESS_CHARS or len(wording.plain(text).split()) > SECRET_WORDS:
        return "Keep your secret to a short name: a few words at most."
    if not wording.name(text):
        return "Write the name of a thing, person or place."
    if len(aliases) > ALIASES:
        return f"Add at most {ALIASES} other names."
    if any(len(alias.strip()) > wording.GUESS_CHARS or not wording.name(alias) for alias in aliases):
        return "Each other name should be a short name too."
    return ""


def categories_for(adult: bool) -> list[str]:
    """Categories with enough mysteries for both secrets."""
    known = mystery_bank.load()
    return [category for category in CATEGORIES if len(known.eligible(category, group=False, adult=adult)) >= 2]


def new_state(companions: list[str], language: str, now: int, options: dict) -> dict:
    """A fresh match. `options` are the setup (category, and optionally secret, aliases or from_bank) and
    what the service adds: `seed` for the draw, `seen` mystery history and whether the account is `adult`."""
    if len(companions) != 1:
        raise IllegalMove("invalid_players", "20 Questions is played by you and one companion.")
    rng = Random(options.get("seed"))
    adult = bool(options.get("adult"))
    chosen = options.get("category") or SURPRISE
    if chosen != SURPRISE and chosen not in CATEGORIES:
        raise IllegalMove("invalid_setup", "Choose one of the listed categories.")
    open_now = categories_for(adult)
    category = rng.choice(open_now) if chosen == SURPRISE and open_now else chosen
    if category not in open_now:
        raise IllegalMove("no_mysteries", "There aren't enough mysteries in that category. Choose another one.")
    state = {
        "schema": SCHEMA, "players": ["user", *companions], "language": language,
        "content_language": content_language(language), "setup": {"category": chosen},
        "category": category, "mysteries": [None, None], "threshold": rng.randint(*THRESHOLD),
        "max_attempts": MAX_ATTEMPTS, "attempts": [0, 0], "clues": [0, 0], "turn": None, "log": [],
        "result": None, "winner": None, "events": [], "digest": "", "seq": 0, "shown": [],
        "counts": {"questions": 0, "guesses": 0, "wrong": 0, "skipped": 0, "talk": 0, "failed": 0},
        "requests": 0, "started_at": now, "ended_at": None, "ended": False, "erased": False,
    }
    limits = options.get("limits") or Limits()
    context = Context(now=now, rng=rng, seen=dict(options.get("seen") or {}), adult=adult, language=language,
                      limits=limits)
    if options.get("secret"):
        aliases = tuple(options.get("aliases") or ())
        if problem := secret_problem(options["secret"], aliases):
            raise IllegalMove("invalid_secret", problem)
        _lock(state, _custom(options["secret"], aliases, category), context)
    elif options.get("from_bank"):
        _lock(state, _draw(state, context), context)
    else:
        state["turn"] = _turn(1, USER, SECRET, limits)
    return state


def validate(state: dict) -> dict:
    if not isinstance(state, dict) or state.get("schema") != SCHEMA:
        raise IllegalMove("invalid_state", "This match can't be read.")
    players = state.get("players")
    if not isinstance(players, list) or players[:1] != ["user"] or len(players) != 2:
        raise IllegalMove("invalid_state", "This match can't be read.")
    return state


def other(seat: int) -> int:
    return COMPANION if seat == USER else USER


def companions(state: dict) -> dict[int, str]:
    return {COMPANION: state["players"][COMPANION]}


def left(state: dict, seat: int) -> int:
    """Attempts `seat` has left."""
    return state["max_attempts"] - state["attempts"][seat]


def ai_may_guess(state: dict) -> bool:
    """Whether the companion may make a final guess: it has enough answered questions of its own."""
    return state["clues"][COMPANION] >= state["threshold"]


def permitted(state: dict) -> tuple[str, ...]:
    """What the companion may do on its turn."""
    return ("question", "guess") if ai_may_guess(state) else ("question",)


def names(state: dict, seat: int) -> tuple[str, ...]:
    """Every name that counts as `seat`'s secret. Only for judging guesses and that seat's own answers."""
    mystery = state["mysteries"][seat]
    return wording.names_of(mystery["answer"], [*mystery["aliases"], *mystery.get("also", [])])


def shown_name(state: dict, seat: int) -> str:
    """What `seat`'s secret is called on screen: a bank mystery's display name in the match's content language,
    or the stored answer (the user's own words, or any secret in a match saved before it had a content
    language). Only for showing a secret once it may be shown, never for judging a guess."""
    mystery = state["mysteries"][seat]
    if not mystery:
        return ""
    language = state.get("content_language")
    found = (mystery_bank.load().by_id(mystery["id"] or "")
             if mystery["source"] == "bank" and language in localized.LANGUAGES else None)
    return found.display_name(language) if found else mystery["answer"] or ""


def asked(state: dict, seat: int) -> list[tuple[str, str]]:
    """The questions `seat` has had answered, as (question, answer)."""
    return [(entry["text"], entry["answer"]) for entry in state["log"]
            if entry["seat"] == seat and entry["kind"] == "question"]


def wrong_guesses(state: dict, seat: int) -> list[str]:
    return [entry["text"] for entry in state["log"]
            if entry["seat"] == seat and entry["kind"] == "guess" and not entry["correct"]]


def wrong_counts(state: dict) -> list[int]:
    return [sum(1 for entry in state["log"] if entry["seat"] == seat and entry["kind"] == "guess"
                and not entry["correct"]) for seat in (USER, COMPANION)]


def step(state: dict) -> dict | None:
    """The next planned line (a reaction or a reply), or None."""
    turn = state.get("turn")
    return turn["steps"][0] if turn and turn["steps"] and not state["ended"] else None


def owed(state: dict) -> dict | None:
    """What the companion owes the game next, for POST /speak: a line, its question or guess (an "action"),
    or an answer about its own secret that the facts don't cover. None while waiting for the user."""
    turn = state.get("turn")
    if state["ended"] or not turn:
        return None
    if turn["steps"]:
        return {"kind": "line", "seat": turn["steps"][0]["speaker"], "role": turn["steps"][0]["role"]}
    if turn["status"] != READY:
        return None
    if turn["phase"] == ACTING and turn["seat"] == COMPANION:
        return {"kind": "action", "seat": COMPANION}
    if turn["phase"] == ANSWERING and turn["seat"] == USER:
        return {"kind": "answer", "seat": COMPANION}
    return None


def phase(state: dict) -> str:
    if state["ended"]:
        return "ended"
    turn = state.get("turn")
    return turn["phase"] if turn else "ready"


def moves_open(state: dict) -> list[str]:
    """What the user may do now. Stopping a game before it's over is abandoning the match, not a move."""
    if state["ended"]:
        return []
    turn = state.get("turn")
    if turn is None or turn["phase"] == OVER:
        return ["end"]
    if turn["phase"] == SECRET:
        return ["secret"]
    moves = []
    if turn["phase"] == ACTING and turn["seat"] == USER:
        moves += ["question", "guess"]
    if turn["phase"] == ANSWERING and turn["seat"] == COMPANION:
        moves.append("host_answer")
    if turn["phase"] == JUDGING:
        moves.append("judge")
    if turn["status"] == FAILED:
        moves += [*(["retry"] if turn["tries"] < turn["limit"] else []), "skip"]
    if turn["talks"] < turn["talk_limit"]:
        moves.append("say")
    return moves


def seat_to_move(state: dict) -> int | None:
    return None if state["ended"] else USER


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
        if summary := _said(state, old):
            name = "the user" if old["speaker"] == USER else state["players"][old["speaker"]]
            entry = f"{name}: {summary[:DIGEST_LINE - 1] + '…' if len(summary) > DIGEST_LINE else summary}"
            state["digest"] = (f"{state['digest']} / {entry}" if state["digest"] else entry)[-DIGEST_CHARS:]
    return event


def _said(state: dict, event: dict) -> str:
    """An event in a few plain words, for the digest. Whose secret a question is about is who it's put to."""
    kind = event["type"]
    if kind == "question":
        return f"asked {event['question']}"
    if kind == "answer":
        return f"answered {event['answer']}"
    if kind == "guess":
        return f"guessed {event['guess']}"
    if kind == "verdict":
        return "that guess was right" if event["correct"] else "that guess was wrong"
    return " ".join((event.get("text") or "").split())


def _turn(number: int, seat: int, phase_now: str, limits: Limits, steps: list | None = None,
          budget: dict | None = None) -> dict:
    return {"number": number, "id": uuid4().hex, "seat": seat, "phase": phase_now, "status": READY, "tries": 0,
            "limit": limits.action_attempts, "question": None, "guess": None, "steps": list(steps or []), "done": [],
            "talks": 0, "talk_limit": limits.talks, "budget": budget or {"used": 0, "limit": 0}, "serious": False}


def _start_turn(state: dict, seat: int, context: Context) -> None:
    """`seat`'s turn. Replies to the user still to be said come along, so they're said before it begins;
    reactions to a moment that has passed are dropped."""
    turn = state.get("turn")
    replies = [item for item in turn["steps"] if item["role"] == REPLY] if turn else []
    budget = dict(turn["budget"]) if replies else None
    state["turn"] = _turn((turn["number"] if turn else 0) + 1, seat, ACTING, context.limits, replies, budget)


def bank_record(chosen: mystery_bank.Mystery) -> dict:
    return {"source": "bank", "id": chosen.id, "answer": chosen.answer, "aliases": list(chosen.aliases), "also": [],
            "category": chosen.category}


def _draw(state: dict, context: Context, avoid: frozenset[str] = frozenset()) -> dict:
    """A bank mystery from the match's category, unseen or least recently seen first, sharing no name with
    `avoid`."""
    pool = [mystery for mystery in mystery_bank.load().eligible(state["category"], group=False, adult=context.adult)
            if not avoid & set(mystery.names)]
    chosen = selection.choose(pool, context.seen, [found for found, _ in state["shown"]], [], context.rng)
    if chosen is None:
        raise IllegalMove("no_mysteries", "There aren't enough mysteries in that category. Choose another one.")
    state["shown"].append([chosen.id, context.now])
    return bank_record(chosen)


def _custom(text: str, aliases: tuple[str, ...], category: str) -> dict:
    """The user's own secret, with any names the bank knows for the same thing."""
    answer = " ".join(text.split())
    own = [" ".join(alias.split()) for alias in aliases]
    own = [alias for alias in dict.fromkeys(own) if wording.name(alias) != wording.name(answer)]
    known = next(filter(None, (mystery_bank.load().named(found) for found in (answer, *own))), None)
    mine = set(wording.names_of(answer, own))
    also = [found for found in (known.names if known else ()) if found not in mine]
    return {"source": "custom", "id": None, "answer": answer, "aliases": own, "also": also, "category": category}


def _lock(state: dict, mine: dict, context: Context) -> None:
    """Lock the user's secret, draw the companion's (never the same thing, by any name), and begin."""
    state["mysteries"][USER] = mine
    taken = frozenset(wording.names_of(mine["answer"], [*mine["aliases"], *mine["also"]]))
    state["mysteries"][COMPANION] = _draw(state, context, taken)
    _start_turn(state, USER, context)
    _record(state, USER, "locked", category=state["category"])
    _record(state, COMPANION, "opening", lines.line("opening", context.language, context.rng.randrange(3)),
            category=state["category"])


def _answer(state: dict, answer: str, text: str, context: Context) -> None:
    """The open question is answered by the other player: one attempt and one clue for whoever asked."""
    turn = state["turn"]
    question = turn["question"]
    asker = question["by"]
    state["attempts"][asker] += 1
    state["clues"][asker] += 1
    state["counts"]["questions"] += 1
    number = state["attempts"][asker]
    state["log"].append({"n": number, "seat": asker, "kind": "question", "text": question["text"], "answer": answer})
    _record(state, other(asker), "answer", text, answer=answer, n=number, by=asker)
    turn["question"] = None
    _next(state, context)


def _next(state: dict, context: Context) -> None:
    """The other player's turn, or the same player's again if the other has no attempts left. A draw once
    neither has any."""
    seat = state["turn"]["seat"]
    if left(state, USER) <= 0 and left(state, COMPANION) <= 0:
        _finish(state, DRAW, context)
        return
    _start_turn(state, other(seat) if left(state, other(seat)) > 0 else seat, context)


def verdict(state: dict, guess: str, holder: int) -> str:
    """"correct", "wrong", or "ask" when only the user, holding a secret of their own, can say. A bank
    mystery's names are checked words, so its verdict is always the game's own."""
    mystery = state["mysteries"][holder]
    found = wording.judge(guess, names(state, holder))
    if found == "correct":
        return "correct"
    if mystery["source"] == "bank":
        return "correct" if found == "typo" else "wrong"
    if found in ("typo", "partial"):
        return "ask"
    known = mystery_bank.load().named(guess)
    if known and not set(known.names) & set(names(state, holder)):
        return "wrong"      # another thing the game knows by name
    return "ask"


def _guess(state: dict, seat: int, guess: str, text: str, context: Context) -> None:
    turn = state["turn"]
    turn["guess"] = {"text": guess, "by": seat}
    _record(state, seat, "guess", text, guess=guess, n=state["attempts"][seat] + 1)
    found = verdict(state, guess, other(seat))
    if found == "ask":
        turn["phase"], turn["status"] = JUDGING, READY
        return
    _judged(state, found == "correct", context)


def _judged(state: dict, correct: bool, context: Context) -> None:
    """The guess is judged: one attempt for whoever made it. A correct one wins the game."""
    turn = state["turn"]
    guess = turn["guess"]
    seat, holder = guess["by"], other(guess["by"])
    state["attempts"][seat] += 1
    state["counts"]["guesses"] += 1
    number = state["attempts"][seat]
    state["log"].append({"n": number, "seat": seat, "kind": "guess", "text": guess["text"], "correct": correct})
    text = "" if holder == USER else lines.line("correct" if correct else "wrong", context.language, number)
    _record(state, holder, "verdict", text, correct=correct, n=number, guess=guess["text"], by=seat)
    turn["guess"] = None
    if correct:
        state["winner"] = seat
        _finish(state, WIN if seat == USER else LOSS, context)
        return
    state["counts"]["wrong"] += 1
    _next(state, context)


def _finish(state: dict, result: str, context: Context) -> None:
    """The game is over: reveal both secrets and plan the companion's closing line. The match ends when the
    user leaves it or plays again."""
    state["result"] = result
    turn = state["turn"]
    closing = min(1, context.limits.closing_reactions)
    turn.update(phase=OVER, status=READY, question=None, guess=None, steps=[], done=[],
                budget={"used": 0, "limit": closing})
    mine, theirs = shown_name(state, USER), shown_name(state, COMPANION)
    text = (lines.line("reveal", context.language, sum(state["attempts"]), answer=theirs)
            if result != WIN and theirs else "")
    _record(state, COMPANION, "reveal", text, answers=[mine, theirs], result=result, winner=state["winner"])
    if result != ENDED and closing:
        turn["steps"] = [{"speaker": COMPANION, "role": REACT, "to": [USER], "optional": True, "moment": result}]


def user_question_problem(state: dict, text: str) -> str:
    """Why the user's question can't be asked as it is, or ""."""
    if len(text) > wording.QUESTION_CHARS:
        return "Keep it to one short question."
    for earlier, answer in asked(state, USER):
        if wording.same_question(text, earlier) and answer in ("yes", "no"):
            return f"You've asked that already, and the answer was {'Yes' if answer == 'yes' else 'No'}."
    if wording.names_a_thing(text, mystery_bank.load().all_names):
        return "That sounds like a final guess. Use Make a guess to guess it."
    return ""


def host_answer_for(state: dict, question: str) -> str | None:
    """The companion's answer about its own secret without a model: the same as before for a question the
    user asked already, else from the secret's facts when the question plainly asks about one. None when
    neither settles it."""
    for earlier, answer in asked(state, USER):
        if wording.same_question(question, earlier):
            return answer
    mystery = mystery_bank.load().by_id(state["mysteries"][COMPANION]["id"])
    if mystery is None:
        return None
    return wording.answer_from(mystery.facts, wording.read(question))


def _ask(state: dict, seat: int, question: str, text: str, context: Context) -> None:
    """A question goes to the other player. The companion answers at once when it can without a model."""
    turn = state["turn"]
    _record(state, seat, "question", text, question=question, n=state["attempts"][seat] + 1)
    turn.update(question={"text": question, "by": seat}, phase=ANSWERING, status=READY, tries=0,
                limit=context.limits.host_attempts)
    if seat == USER and (answer := host_answer_for(state, question)) is not None:
        _answer(state, answer, lines.line(answer, context.language, state["attempts"][USER] + 1), context)


def _lock_secret(state: dict, move: Secret, context: Context) -> None:
    if move.from_bank:
        _lock(state, _draw(state, context), context)
        return
    if problem := secret_problem(move.text, move.aliases):
        raise IllegalMove("invalid_secret", problem)
    _lock(state, _custom(move.text, move.aliases, state["category"]), context)


def play(state: dict, move: Move, context: Context) -> dict:
    """The state after the user's move, or IllegalMove. Never changes `state`."""
    validate(state)
    if state["ended"]:
        raise IllegalMove("match_finished", "This game has ended.")
    name = NAMES[type(move)]
    if name not in moves_open(state):
        raise IllegalMove("not_now", {
            "question": "It isn't your turn to ask.",
            "guess": "It isn't your turn to guess.",
            "host_answer": "There's no question waiting for your answer.",
            "judge": "There's no guess waiting for you to judge.",
            "retry": "Nothing needs another try.",
            "skip": "Nothing needs skipping.",
            "say": "That's all the table talk for this turn. It opens again on the next one.",
            "secret": "Your secret is already locked.",
            "end": "This game is still going. To stop now, abandon it.",
        }.get(name, "That isn't possible right now."))
    state = _copy(state)
    turn = state["turn"]
    if isinstance(move, End):
        return end(state, context)
    if isinstance(move, Secret):
        _lock_secret(state, move, context)
        return state
    if isinstance(move, Question):
        if problem := user_question_problem(state, move.text):
            raise IllegalMove("invalid_question", problem)
        _ask(state, USER, move.text, "", context)
        return state
    if isinstance(move, Guess):
        if problem := wording.guess_problem(move.text, wrong_guesses(state, USER)):
            raise IllegalMove("invalid_guess", problem.replace("your one final guess in guess", "your guess"))
        _guess(state, USER, move.text, "", context)
        return state
    if isinstance(move, HostAnswer):
        _answer(state, move.answer, "", context)
        return state
    if isinstance(move, Judge):
        _judged(state, move.correct, context)
        return state
    if isinstance(move, Retry):
        turn["status"] = READY
        return state
    if isinstance(move, Say):
        speakers = [seat for seat in context.speakers if seat in companions(state)]
        if not speakers:
            raise IllegalMove("not_at_table", "Choose a companion at this table.")
        turn["talks"] += 1
        state["counts"]["talk"] += 1
        _record(state, USER, "message", move.text, to=[speakers[0]])
        turn["serious"] = turn["serious"] or context.serious
        turn["budget"] = {"used": 0, "limit": context.limits.follow_up}
        turn["steps"] = [{"speaker": speakers[0], "role": REPLY, "to": [USER], "optional": True}]
        return state
    _skip(state, context)
    return state


def _skip(state: dict, context: Context) -> None:
    """Go on without what the companion couldn't give. No attempt is used. Its question or guess turn
    passes to the user; a question of the user's it couldn't answer is withdrawn, and the user asks again."""
    turn = state["turn"]
    state["counts"]["skipped"] += 1
    _record(state, COMPANION, "skipped", "", phase=turn["phase"])
    if turn["phase"] == ANSWERING:
        # A new id, so a late answer to the withdrawn question can't be saved.
        turn.update(id=uuid4().hex, question=None, phase=ACTING, status=READY, tries=0,
                    limit=context.limits.action_attempts)
        return
    _start_turn(state, USER if left(state, USER) > 0 else COMPANION, context)


# --- The companion's requests ----------------------------------------------------------------

def reserve(state: dict) -> dict:
    """Count one model request for the next planned line, before it is made."""
    validate(state)
    turn = state.get("turn")
    if step(state) is None:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    if turn["budget"]["used"] >= turn["budget"]["limit"]:
        raise IllegalMove("turn_budget_spent", "That's all the replies for now.")
    state = _copy(state)
    state["turn"]["budget"]["used"] += 1
    state["requests"] += 1
    return state


def reserve_request(state: dict, kind: str) -> dict:
    """Count one model request for the companion's action or answer, before it is made."""
    validate(state)
    due = owed(state)
    if not due or due["kind"] != kind:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    turn = state["turn"]
    if turn["tries"] >= turn["limit"]:
        raise IllegalMove("turn_budget_spent", "That's all the tries for this turn. Skip it to go on.")
    state = _copy(state)
    state["turn"]["tries"] += 1
    state["requests"] += 1
    return state


def owes(state: dict, turn_id: str, kind: str, tries: int) -> bool:
    """Whether a request made for turn `turn_id` on try `tries` may still be saved: the turn is the same, it
    still waits for that kind of request, and nothing has come back for that try."""
    turn = state.get("turn")
    due = owed(state)
    return bool(turn) and turn["id"] == turn_id and bool(due) and due["kind"] == kind and turn["tries"] == tries


def action_problem(state: dict, fields: dict, text: str) -> str:
    """Why the companion's proposed action can't be accepted, or "". The same check runs while the reply is
    written (so the model can try again) and when it is saved."""
    kind = fields.get("action_type")
    allowed = permitted(state)
    if kind not in allowed:
        return ('action_type must be "question": final guesses aren\'t open yet' if allowed == ("question",)
                else 'action_type must be "question" or "guess"')
    known = mystery_bank.load().all_names
    if not ai_may_guess(state) and wording.reveals_guess(text, known):
        return "Don't announce or hint at a final answer yet: keep gathering clues"
    if kind == "question":
        if fields.get("guess"):
            return "A question turn has no guess: set guess to null"
        return wording.question_problem(fields.get("question"), asked(state, COMPANION), known, ai_may_guess(state))
    if fields.get("question"):
        return "A guess turn has no question: set question to null"
    return wording.guess_problem(fields.get("guess"), wrong_guesses(state, COMPANION))


def acted(state: dict, fields: dict, text: str, *, crisis: bool, context: Context) -> dict:
    """The companion asked a question or made a guess on its turn, and said `text` with it. With `crisis` it
    gave the safety reply instead, which is kept, and the turn waits."""
    validate(state)
    due = owed(state)
    if not due or due["kind"] != "action":
        raise IllegalMove("nothing_pending", "Nobody needs to ask right now.")
    state = _copy(state)
    turn = state["turn"]
    if crisis:
        _record(state, COMPANION, "reply", text, crisis=True)
        turn.update(serious=True, status=FAILED)
        return state
    if problem := action_problem(state, fields, text):
        raise IllegalMove("invalid_action", problem)
    if fields["action_type"] == "question":
        _ask(state, COMPANION, " ".join(fields["question"].split()), text, context)
    else:
        _guess(state, COMPANION, " ".join(fields["guess"].split()), text, context)
    return state


def host_problem(state: dict, answer: object, text: str) -> str:
    """Why the companion's answer about its own secret can't be accepted, or ""."""
    if answer not in ANSWERS:
        return 'Put exactly one of "yes", "no", "sometimes" or "unknown" in answer'
    if wording.mentions(text, names(state, COMPANION)):
        return "Never say your secret, or any of its names, while the game is on"
    if len(text) > 240:
        return "Keep the answer to a few words"
    return ""


def host_said(state: dict, answer: str, text: str, *, crisis: bool, context: Context) -> dict:
    """The companion answered the user's open question from its own reasoning."""
    validate(state)
    due = owed(state)
    if not due or due["kind"] != "answer":
        raise IllegalMove("nothing_pending", "There's no question waiting for an answer.")
    state = _copy(state)
    if crisis:
        _record(state, COMPANION, "reply", text, crisis=True)
        state["turn"].update(serious=True, status=FAILED)
        return state
    if problem := host_problem(state, answer, text):
        raise IllegalMove("invalid_answer", problem)
    _answer(state, answer, text, context)
    return state


def request_failed(state: dict) -> dict:
    """The latest request gave nothing usable. Nothing is guessed in its place and no attempt is used."""
    validate(state)
    state = _copy(state)
    turn = state["turn"]
    if turn and turn["status"] == READY:
        turn["status"] = FAILED
        state["counts"]["failed"] += 1
    return state


# --- Lines ---------------------------------------------------------------------------------

def _prune(turn: dict) -> None:
    if turn["budget"]["used"] >= turn["budget"]["limit"]:
        turn["steps"] = [item for item in turn["steps"] if not item["optional"]]


def said(state: dict, text: str, *, crisis: bool = False, named: tuple[int, ...] = ()) -> dict:
    """The state after the next line's speaker said `text`."""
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
    _prune(turn)
    return state


def drop(state: dict) -> dict:
    """Give up on the next line, as when it failed. A reply the user is owed leaves a note that it's missing."""
    validate(state)
    pending = step(state)
    if pending is None or not pending["optional"]:
        raise IllegalMove("nothing_pending", "Nobody needs to speak right now.")
    state = _copy(state)
    state["turn"]["steps"].pop(0)
    if pending["role"] == REPLY:
        _record(state, pending["speaker"], "missed", "")
    _prune(state["turn"])
    return state


# --- Ending ---------------------------------------------------------------------------------

def end(state: dict, context: Context) -> dict:
    """The finished match, once its game is over. Everything written is erased."""
    state = _copy(state)
    state["ended_at"] = state.get("ended_at") or context.now
    return erase(state)


def erase(state: dict) -> dict:
    """The match over, with everything anyone wrote removed, the user's own secret included. Counts, answer
    words, verdicts and the bank mysteries' IDs and names stay. Used when a match ends, is abandoned (a game
    stopped early ends without a winner) or is replaced by a new one."""
    state = _copy(state)
    if state["result"] is None:
        state["result"] = ENDED
        if state.get("turn"):
            state["turn"].update(phase=OVER, status=READY)
    state["ended"] = True
    state["events"], state["digest"], state["erased"] = [], "", True
    for entry in state["log"]:
        entry["text"] = ""
    turn = state.get("turn")
    if turn:
        turn.update(question=None, guess=None, steps=[])
    for mystery in state["mysteries"]:
        if mystery:
            mystery.update(aliases=[], also=[])
            if mystery["source"] == "custom":
                mystery["answer"] = ""
    return state


# --- What the browser sees --------------------------------------------------------------------

def public_turn(state: dict) -> dict:
    turn = state["turn"]
    due = owed(state)
    return {
        "number": turn["number"], "seat": turn["seat"], "phase": turn["phase"],
        "status": "failed" if turn["status"] == FAILED else "thinking" if due and due["kind"] != "line" else "waiting",
        "can_retry": turn["status"] == FAILED and turn["tries"] < turn["limit"],
        "question": dict(turn["question"]) if turn["question"] else None,
        "guess": dict(turn["guess"]) if turn["guess"] else None,
        "steps": [{"speaker": item["speaker"], "role": item["role"], "optional": item["optional"]}
                  for item in turn["steps"]],
        "serious": turn["serious"],
    }


def result_view(state: dict) -> dict | None:
    """Both secrets once the game is over (a secret of the user's own only until the match is erased), and
    how each player got on."""
    if state["result"] is None:
        return None
    guesses = [{"seat": entry["seat"], "text": entry["text"], "correct": entry["correct"]}
               for entry in state["log"] if entry["kind"] == "guess"]
    return {"outcome": state["result"], "winner": state["winner"],
            "answers": [shown_name(state, seat) or None for seat in (USER, COMPANION)],
            "attempts": list(state["attempts"]), "clues": list(state["clues"]), "wrong": wrong_counts(state),
            "remaining": [left(state, USER), left(state, COMPANION)],
            "winning_guess": next((guess["text"] for guess in guesses if guess["correct"]), None) or None,
            "guesses": guesses}


def secret_view(state: dict) -> dict | None:
    """The user's own secret, for the user. The companion's is never in a view before the game is over."""
    mystery = state["mysteries"][USER]
    if not mystery or not mystery["answer"] or state["erased"]:
        return None
    return {"answer": shown_name(state, USER), "aliases": list(mystery["aliases"]),
            "also": list(mystery.get("also", [])), "category": mystery.get("category"), "source": mystery["source"]}


def view(state: dict, now: int | None = None) -> dict:
    """The match as the user may see it: never the threshold, a bank mystery's ID or facts, or the
    companion's secret before the game is over."""
    turn = state.get("turn")
    # An abandoned match has no end time, so it has no duration rather than one that grows.
    ended_at = state.get("ended_at") or (None if state["ended"] else now)
    return {
        "schema": SCHEMA, "phase": phase(state), "players": state["players"], "setup": dict(state["setup"]),
        "category": state["category"], "secret": secret_view(state), "max_attempts": state["max_attempts"],
        "attempts": list(state["attempts"]), "remaining": [left(state, USER), left(state, COMPANION)],
        "clues": list(state["clues"]), "wrong": wrong_counts(state),
        "turn": public_turn(state) if turn else None, "owed": owed(state),
        "log": [dict(entry) for entry in state["log"]],
        "events": [dict(event) for event in state["events"]], "earlier": bool(state["digest"]),
        "counts": dict(state["counts"]), "moves": moves_open(state), "result": result_view(state),
        "erased": state["erased"], "started_at": state["started_at"], "ended_at": state.get("ended_at"),
        "duration_s": max(0, (ended_at - state["started_at"]) // 1000) if ended_at else None,
    }


def preview(state: dict) -> dict:
    """What a list of matches shows. The companion's secret only once the game is over."""
    over = state["result"] is not None
    return {"schema": SCHEMA, "phase": phase(state), "players": state["players"], "category": state["category"],
            "attempts": list(state["attempts"]), "max_attempts": state["max_attempts"], "result": state["result"],
            "winner": state["winner"],
            "answer": (shown_name(state, COMPANION) or None) if over else None}
