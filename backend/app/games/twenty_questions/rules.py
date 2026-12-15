"""20 Questions' rules: the host, the locked mystery, turns, the attempt counter and the public record.

Pure functions over a JSON state. Seat 0 is the user and seats 1-3 are companions, named in
`state["players"]`. One participant hosts (`state["host"]`) and everyone else guesses together, taking
turns in a fixed order (`state["order"]`). Nothing here calls a model: a companion's question or guess,
and a companion host's answer to a question its facts don't cover, come from the service and are handed
back through `acted` and `host_said`, which check them again before anything is recorded.

The mystery is locked when the match starts (or, for a user who hosts without choosing yet, by their
`secret` move) and never changes. It lives in `state["mystery"]`, which only the host's view and the
judging of guesses read. A companion that guesses is never shown it.

Every turn is one attempt: a clue question once it is answered, or a final guess once it is judged. The
team has MAX_ATTEMPTS. A correct guess solves the mystery at once; using the last attempt without one
leaves it unsolved. Either way the answer is revealed and the game is over (`result`), and the match
ends when the user leaves it or plays again. Companions may make a final guess only once the team has
`threshold` answered questions (a number from 10 to 15, drawn once per match and never shown); the user
may guess on any turn of theirs. Skipping a turn, a failed request and a rejected question cost nothing.

The public record (`events`) is kept while the match is unfinished, the newest EVENTS in full and older
ones shortened into `digest`. Ending the match erases it and every written word, the user's own secret
included, keeping counts and the bank mystery's ID.
"""
import copy
from dataclasses import dataclass, field
from random import Random
from uuid import uuid4

from app.games.base import IllegalMove
from app.games.twenty_questions import bank as mystery_bank
from app.games.twenty_questions import lines, selection, wording

SCHEMA = 1
USER = 0
MAX_ATTEMPTS = 20
THRESHOLD = (10, 15)        # answered questions before companions may guess, drawn once per match
EVENTS = 80                 # newest public lines kept in full
DIGEST_CHARS = 1_500        # older ones, shortened
DIGEST_LINE = 80
TEXT_CHARS = 1_200          # longest stored line
SECRET_WORDS, ALIASES = 6, 8
MODES = ("companions_guess", "guess_companion", "group")
RANDOM = "random"
ANY = mystery_bank.ANY
# Phases of a turn: the user choosing their secret, the guesser asking or guessing, the host answering a
# question, the user host judging a guess the game can't, and the game being over.
SECRET, ACTING, ANSWERING, JUDGING, OVER = "secret", "acting", "answering", "judging", "over"
# Whether the request a companion owes may be made now, or its last try failed.
READY, FAILED = "ready", "failed"
REACT, REPLY = "react", "reply"
EVENT_TYPE = {REACT: "reaction", REPLY: "reply"}
SOLVED, UNSOLVED, ENDED = "solved", "unsolved", "ended"
ANSWERS = wording.ANSWERS


@dataclass(frozen=True)
class Limits:
    action_attempts: int = 3    # model requests for one companion's question or guess
    host_attempts: int = 2      # for a companion host's answer the facts don't cover
    guess_reactions: int = 1    # lines after a wrong guess (0 turns them off)
    closing_reactions: int = 2  # lines once the game is over
    follow_up: int = 2          # for each message the user adds
    talks: int = 3              # messages the user may add during one turn


@dataclass(frozen=True)
class Context:
    """What the service knows that the rules don't: the time, randomness and facts about the account."""

    now: int
    rng: Random
    seen: dict[str, int] = field(default_factory=dict)     # mystery id: last shown, across the account
    adult: bool = False
    language: str = "english"       # for a companion host's local lines
    named: tuple[int, ...] = ()     # companions the user's text speaks to or about
    speakers: tuple[int, ...] = ()  # who answers a message the user adds, in order
    serious: bool = False           # the user's text matched the crisis check
    limits: Limits = Limits()


# --- Moves ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Secret:
    """The user, hosting, locks their mystery: their own words, or one from the bank."""

    text: str | None
    aliases: tuple[str, ...] = ()
    category: str | None = None
    from_bank: bool = False


@dataclass(frozen=True)
class Question:
    text: str


@dataclass(frozen=True)
class Guess:
    text: str


@dataclass(frozen=True)
class HostAnswer:
    answer: str


@dataclass(frozen=True)
class Judge:
    """The user, hosting, says whether a guess the game couldn't judge names their secret."""

    correct: bool


@dataclass(frozen=True)
class Skip:
    """Pass this turn: nobody's attempt is used."""


@dataclass(frozen=True)
class Retry:
    """Ask the companion again after its request failed."""


@dataclass(frozen=True)
class Say:
    """Table talk: something the user says to everyone or to one companion. Never a question in the game."""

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
        category = action.get("category")
        if (isinstance(aliases, list) and all(isinstance(alias, str) for alias in aliases)
                and (category is None or category == ANY or category in mystery_bank.CATEGORIES)):
            text = _text(action, "text")
            from_bank = action.get("from_bank") is True
            if text or from_bank:
                return Secret(None if from_bank else text, tuple(alias.strip() for alias in aliases if alias.strip()),
                              None if category == ANY else category, from_bank)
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
        return "Write your secret, or let the game pick one for you."
    if len(text.strip()) > wording.GUESS_CHARS or len(wording.plain(text).split()) > SECRET_WORDS:
        return "Keep your secret to a short name: a few words at most."
    if not wording.name(text):
        return "Write the name of a thing, person or place."
    if len(aliases) > ALIASES:
        return f"Add at most {ALIASES} other names."
    if any(len(alias.strip()) > wording.GUESS_CHARS or not wording.name(alias) for alias in aliases):
        return "Each other name should be a short name too."
    return ""


def host_seat(companions: list[str], mode: str, host: str | None, rng: Random) -> int:
    """The seat that hosts. `host` is "user", a companion at the table or RANDOM."""
    seats = {key: seat for seat, key in enumerate(companions, start=1)}
    if mode not in MODES:
        raise IllegalMove("invalid_setup", "Choose one of the listed ways to play.")
    if mode == "companions_guess":
        if host not in (None, "user"):
            raise IllegalMove("invalid_setup", "In this mode you hold the secret.")
        return USER
    if host == RANDOM or (host is None and mode == "guess_companion"):
        return rng.choice(sorted(seats.values()) if mode == "guess_companion" else [USER, *sorted(seats.values())])
    if host == "user" and mode == "group":
        return USER
    if host in seats:
        return seats[host]
    raise IllegalMove("invalid_setup", "Choose who hosts from the table.")


def new_state(companions: list[str], language: str, now: int, options: dict) -> dict:
    """A fresh match. `options` are the setup (mode, host, category, secret, aliases, from_bank) and what
    the service adds: `seed` for the draw, `seen` mystery history and whether the account is `adult`."""
    if not 1 <= len(companions) <= 3 or len(set(companions)) != len(companions):
        raise IllegalMove("invalid_players", "20 Questions needs one to three different companions.")
    rng = Random(options.get("seed"))
    mode = options.get("mode") or "companions_guess"
    host = host_seat(companions, mode, options.get("host"), rng)
    category = options.get("category") or ANY
    if category != ANY and category not in mystery_bank.CATEGORIES:
        raise IllegalMove("invalid_setup", "Choose one of the listed categories.")
    threshold = rng.randint(*THRESHOLD)
    guessers = [seat for seat in range(len(companions) + 1) if seat != host]
    teammates = [seat for seat in guessers if seat != USER]
    rng.shuffle(teammates)
    state = {
        "schema": SCHEMA, "players": ["user", *companions], "language": language, "mode": mode, "host": host,
        "setup": {"host": options.get("host") or ("user" if host == USER else companions[host - 1]),
                  "category": category, "from_bank": bool(options.get("from_bank"))},
        "category": None, "mystery": None, "threshold": threshold, "max_attempts": MAX_ATTEMPTS,
        "attempts": 0, "clues": 0, "order": ([USER] if USER in guessers else []) + teammates, "next": 0,
        "turn": None, "log": [], "result": None, "solved_by": None,
        "events": [], "digest": "", "seq": 0, "shown": [],
        "counts": {"questions": 0, "guesses": 0, "wrong": 0, "skipped": 0, "talk": 0, "failed": 0},
        "requests": 0, "started_at": now, "ended_at": None, "ended": False, "erased": False,
    }
    limits = options.get("limits") or Limits()
    context = Context(now=now, rng=rng, seen=dict(options.get("seen") or {}), adult=bool(options.get("adult")),
                      language=language, limits=limits)
    if host != USER:
        _lock_bank(state, category, context)
    elif options.get("secret"):
        aliases = tuple(options.get("aliases") or ())
        if problem := secret_problem(options["secret"], aliases):
            raise IllegalMove("invalid_secret", problem)
        _lock_custom(state, options["secret"], aliases, category, context)
    elif options.get("from_bank"):
        _lock_bank(state, category, context)
    else:
        state["turn"] = _turn(1, USER, SECRET, limits)
    return state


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


def ai_may_guess(state: dict) -> bool:
    """Whether companions may make a final guess: the team has enough answered questions."""
    return state["clues"] >= state["threshold"]


def permitted(state: dict) -> tuple[str, ...]:
    """What the companion whose turn it is may do."""
    return ("question", "guess") if ai_may_guess(state) else ("question",)


def names(state: dict) -> tuple[str, ...]:
    """Every name that counts as the mystery. Only for judging guesses and the host's own requests."""
    mystery = state["mystery"]
    return wording.names_of(mystery["answer"], [*mystery["aliases"], *mystery.get("also", [])])


def asked(state: dict) -> list[tuple[str, str]]:
    """Questions answered so far, as (question, answer)."""
    return [(entry["text"], entry["answer"]) for entry in state["log"] if entry["kind"] == "question"]


def wrong_guesses(state: dict) -> list[str]:
    return [entry["text"] for entry in state["log"] if entry["kind"] == "guess" and not entry["correct"]]


def step(state: dict) -> dict | None:
    """The next planned line (a reaction or a reply), or None."""
    turn = state.get("turn")
    return turn["steps"][0] if turn and turn["steps"] and not state["ended"] else None


def owed(state: dict) -> dict | None:
    """What a companion owes the game next, for POST /speak: a line, a guesser's question or guess (an
    "action"), or a companion host's answer the facts don't cover. None while waiting for the user."""
    turn = state.get("turn")
    if state["ended"] or not turn:
        return None
    if turn["steps"]:
        return {"kind": "line", "seat": turn["steps"][0]["speaker"], "role": turn["steps"][0]["role"]}
    if turn["status"] != READY:
        return None
    if turn["phase"] == ACTING and turn["seat"] != USER:
        return {"kind": "action", "seat": turn["seat"]}
    if turn["phase"] == ANSWERING and state["host"] != USER:
        return {"kind": "answer", "seat": state["host"]}
    return None


def phase(state: dict) -> str:
    if state["ended"]:
        return "ended"
    turn = state.get("turn")
    return turn["phase"] if turn else "ready"


def moves_open(state: dict) -> list[str]:
    """What the user may do now."""
    if state["ended"]:
        return []
    turn = state.get("turn")
    if turn is None or turn["phase"] == OVER:
        return ["end"]
    if turn["phase"] == SECRET:
        return ["secret", "end"]
    moves = []
    mine = turn["seat"] == USER
    if turn["phase"] == ACTING and mine:
        moves += ["question", "guess"]
    if turn["phase"] == ANSWERING and state["host"] == USER:
        moves.append("host_answer")
    if turn["phase"] == JUDGING:
        moves.append("judge")
    if turn["status"] == FAILED and turn["tries"] < turn["limit"]:
        moves.append("retry")
    if turn["phase"] == ANSWERING or (turn["phase"] == ACTING and (not mine or len(state["order"]) > 1)):
        moves.append("skip")
    if turn["talks"] < turn["talk_limit"]:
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
    """An event in a few plain words, for the digest."""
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


def _start_turn(state: dict, context: Context, steps: list | None = None, budget: dict | None = None) -> None:
    """The next guesser's turn. Lines still planned come along, so they're said before it begins."""
    number = (state["turn"]["number"] if state.get("turn") else 0) + 1
    seat = state["order"][state["next"] % len(state["order"])]
    state["turn"] = _turn(number, seat, ACTING, context.limits, steps, budget)


def _carry(state: dict) -> tuple[list, dict | None]:
    """Replies to the user still to be said when a turn ends. Reactions to a moment that has passed are dropped."""
    turn = state["turn"]
    replies = [item for item in turn["steps"] if item["role"] == REPLY]
    return replies, (dict(turn["budget"]) if replies else None)


def _lock_bank(state: dict, category: str, context: Context) -> None:
    pool = mystery_bank.load().eligible(category, group=is_group(state), adult=context.adult)
    chosen = selection.choose(pool, context.seen, [found for found, _ in state["shown"]], [], context.rng)
    if chosen is None:
        raise IllegalMove("no_mysteries", "There are no mysteries in that category for this table. Choose another one.")
    state["mystery"] = {"source": "bank", "id": chosen.id, "answer": chosen.answer, "aliases": list(chosen.aliases),
                        "also": [], "category": chosen.category}
    state["shown"].append([chosen.id, context.now])
    state["category"] = None if category == ANY else category
    _open(state, context)


def _lock_custom(state: dict, text: str, aliases: tuple[str, ...], category: str, context: Context) -> None:
    """The user's own secret, with any names the bank knows for the same thing."""
    answer = " ".join(text.split())
    own = [" ".join(alias.split()) for alias in aliases]
    own = [alias for alias in dict.fromkeys(own) if wording.name(alias) != wording.name(answer)]
    known = next(filter(None, (mystery_bank.load().named(found) for found in (answer, *own))), None)
    mine = set(wording.names_of(answer, own))
    also = [found for found in (known.names if known else ()) if found not in mine]
    state["mystery"] = {"source": "custom", "id": None, "answer": answer, "aliases": own, "also": also,
                        "category": None if category == ANY else category}
    state["category"] = None if category == ANY else category
    _open(state, context)


def _open(state: dict, context: Context) -> None:
    """The mystery is locked: say so, and start the first turn."""
    _start_turn(state, context)
    host = state["host"]
    if host == USER:
        _record(state, USER, "locked", category=state["category"])
    else:
        kind, values = (("opening_category", {"category": lines.category_name(state["category"], context.language)})
                        if state["category"] else ("opening", {}))
        _record(state, host, "opening", lines.line(kind, context.language, context.rng.randrange(3), **values),
                category=state["category"])


def _answer(state: dict, answer: str, text: str, context: Context) -> None:
    """The host's answer to the open question. One attempt and one clue."""
    turn = state["turn"]
    question = turn["question"]
    state["attempts"] += 1
    state["clues"] += 1
    state["counts"]["questions"] += 1
    state["log"].append({"n": state["attempts"], "seat": question["by"], "kind": "question", "text": question["text"],
                         "answer": answer})
    _record(state, state["host"], "answer", text, answer=answer, n=state["attempts"], by=question["by"])
    turn["question"] = None
    _next(state, context)


def _next(state: dict, context: Context, steps: list | None = None, budget: dict | None = None) -> None:
    if state["attempts"] >= state["max_attempts"]:
        _finish(state, UNSOLVED, context)
        return
    carried, carried_budget = _carry(state)
    state["next"] += 1
    if steps:
        _start_turn(state, context, [*steps, *carried], budget)
    else:
        _start_turn(state, context, carried, carried_budget)


def verdict(state: dict, guess: str) -> str:
    """"correct", "wrong", or "ask" when only the user, hosting their own secret, can say. A bank mystery's
    names are checked words, so its verdict is always the game's own."""
    mystery = state["mystery"]
    found = wording.judge(guess, names(state))
    if found == "correct":
        return "correct"
    if mystery["source"] == "bank":
        return "correct" if found == "typo" else "wrong"
    if found in ("typo", "partial"):
        return "ask"
    other = mystery_bank.load().named(guess)
    if other and not set(other.names) & set(names(state)):
        return "wrong"      # another thing the game knows by name
    return "ask"


def _guess(state: dict, seat: int, guess: str, text: str, context: Context) -> None:
    turn = state["turn"]
    turn["guess"] = {"text": guess, "by": seat}
    _record(state, seat, "guess", text, guess=guess, n=state["attempts"] + 1)
    found = verdict(state, guess)
    if found == "ask":
        turn["phase"], turn["status"] = JUDGING, READY
        return
    _judged(state, found == "correct", context)


def _judged(state: dict, correct: bool, context: Context) -> None:
    """The guess is judged. One attempt; a correct one solves the mystery."""
    turn = state["turn"]
    guess = turn["guess"]
    state["attempts"] += 1
    state["counts"]["guesses"] += 1
    number = state["attempts"]
    state["log"].append({"n": number, "seat": guess["by"], "kind": "guess", "text": guess["text"], "correct": correct})
    host = state["host"]
    text = "" if host == USER else lines.line("correct" if correct else "wrong", context.language, number)
    _record(state, host, "verdict", text, correct=correct, n=number, guess=guess["text"], by=guess["by"])
    turn["guess"] = None
    if correct:
        state["solved_by"] = guess["by"]
        _finish(state, SOLVED, context)
        return
    state["counts"]["wrong"] += 1
    reactions = _react_to_guess(state, guess["by"], context)
    _next(state, context, reactions, {"used": 0, "limit": context.limits.guess_reactions} if reactions else None)


def _react_to_guess(state: dict, guesser: int, context: Context) -> list[dict]:
    """At most one companion on the team says something about a wrong guess. Never the host, who doesn't
    hint, and never the user's own seat."""
    if context.limits.guess_reactions < 1 or state["attempts"] >= state["max_attempts"]:
        return []
    others = [seat for seat in state["order"] if seat not in (USER, guesser)]
    if not others:
        return []
    return [{"speaker": context.rng.choice(others), "role": REACT, "to": [guesser], "optional": True,
             "moment": "wrong_guess"}]


def _finish(state: dict, result: str, context: Context) -> None:
    """The game is over: reveal the answer and plan the closing lines. The match ends when the user leaves."""
    state["result"] = result
    turn = state["turn"]
    turn.update(phase=OVER, status=READY, question=None, guess=None, steps=[], done=[],
                budget={"used": 0, "limit": context.limits.closing_reactions})
    host = state["host"]
    answer = state["mystery"]["answer"] if state.get("mystery") else ""
    text = (lines.line("reveal", context.language, state["attempts"], answer=answer)
            if host != USER and result != SOLVED and answer else "")
    _record(state, host, "reveal", text, answer=answer, result=result, solved_by=state["solved_by"])
    if result == ENDED or context.limits.closing_reactions < 1:
        return
    team = [seat for seat in state["order"] if seat != USER and seat != state["solved_by"]]
    context.rng.shuffle(team)
    if state["solved_by"] not in (None, USER):
        team.append(state["solved_by"])     # the solver already said their piece with the guess
    if host != USER:
        team.append(host)
    turn["steps"] = [{"speaker": seat, "role": REACT, "to": [state["solved_by"] if state["solved_by"] is not None
                                                             else USER], "optional": True, "moment": result}
                     for seat in team[:context.limits.closing_reactions]]


def _lock_secret(state: dict, move: Secret, context: Context) -> None:
    category = move.category or state["setup"].get("category") or ANY
    if move.from_bank:
        _lock_bank(state, category, context)
        return
    aliases = move.aliases
    if problem := secret_problem(move.text, aliases):
        raise IllegalMove("invalid_secret", problem)
    _lock_custom(state, move.text, aliases, category, context)


def user_question_problem(state: dict, text: str) -> str:
    """Why the user's question can't be asked as it is, or ""."""
    if len(text) > wording.QUESTION_CHARS:
        return "Keep it to one short question."
    for earlier, answer in asked(state):
        if wording.same_question(text, earlier) and answer in ("yes", "no"):
            return f"That one's been asked already, and the answer was {'Yes' if answer == 'yes' else 'No'}."
    if wording.names_a_thing(text, mystery_bank.load().all_names):
        return "That sounds like a final guess. Use Make final guess to guess it."
    return ""


def host_answer_for(state: dict, question: str) -> str | None:
    """A companion host's answer without a model: the same as before for a question already asked, else from
    the mystery's facts when the question plainly asks about one. None when neither settles it."""
    for earlier, answer in asked(state):
        if wording.same_question(question, earlier):
            return answer
    mystery = mystery_bank.load().by_id(state["mystery"]["id"]) if state["mystery"]["id"] else None
    if mystery is None:
        return None
    return wording.answer_from(mystery.facts, wording.read(question))


def _ask(state: dict, seat: int, question: str, text: str, context: Context) -> None:
    """A guesser's question goes to the host. A companion host answers at once when it can without a model."""
    turn = state["turn"]
    _record(state, seat, "question", text, question=question, n=state["attempts"] + 1)
    turn.update(question={"text": question, "by": seat}, phase=ANSWERING, status=READY, tries=0,
                limit=context.limits.host_attempts)
    if state["host"] != USER and (answer := host_answer_for(state, question)) is not None:
        _answer(state, answer, lines.line(answer, context.language, state["attempts"] + 1), context)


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
            "say": "That's all the table talk for this turn. It opens again on the next one.",
            "secret": "Your secret is already locked.",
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
        if problem := wording.guess_problem(move.text, wrong_guesses(state)):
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
        _record(state, USER, "message", move.text, to=["everyone"] if move.to == "everyone" else [speakers[0]])
        turn["serious"] = turn["serious"] or context.serious
        turn["budget"] = {"used": 0, "limit": context.limits.follow_up}
        turn["steps"] = [{"speaker": speakers[0], "role": REPLY, "to": [USER], "optional": True},
                         *([] if context.serious else [{"speaker": seat, "role": REPLY, "to": [USER], "optional": True}
                                                       for seat in speakers[1:2]])]
        return state
    # Skip: the turn passes without using an attempt; an unanswered question is dropped.
    state["counts"]["skipped"] += 1
    _record(state, turn["seat"], "skipped", "", phase=turn["phase"])
    turn["question"] = None
    _next_without_attempt(state, context)
    return state


def _next_without_attempt(state: dict, context: Context) -> None:
    carried, budget = _carry(state)
    state["next"] += 1
    _start_turn(state, context, carried, budget)


# --- Companions' requests -------------------------------------------------------------------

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
    """Count one model request for a guesser's action or a host's answer, before it is made."""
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
    """Why a guesser's proposed action can't be accepted, or "". The same check runs while the reply is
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
        return wording.question_problem(fields.get("question"), asked(state), known, ai_may_guess(state))
    if fields.get("question"):
        return "A guess turn has no question: set question to null"
    return wording.guess_problem(fields.get("guess"), wrong_guesses(state))


def acted(state: dict, fields: dict, text: str, *, crisis: bool, context: Context) -> dict:
    """The guesser whose turn it is asked a question or made a guess, and said `text` with it. With `crisis`
    the companion gave the safety reply instead, which is kept, and the turn waits."""
    validate(state)
    due = owed(state)
    if not due or due["kind"] != "action":
        raise IllegalMove("nothing_pending", "Nobody needs to ask right now.")
    state = _copy(state)
    turn = state["turn"]
    seat = turn["seat"]
    if crisis:
        _record(state, seat, "reply", text, crisis=True)
        turn.update(serious=True, status=FAILED)
        return state
    if problem := action_problem(state, fields, text):
        raise IllegalMove("invalid_action", problem)
    if fields["action_type"] == "question":
        _ask(state, seat, " ".join(fields["question"].split()), text, context)
    else:
        _guess(state, seat, " ".join(fields["guess"].split()), text, context)
    return state


def host_problem(state: dict, answer: object, text: str) -> str:
    """Why a companion host's answer can't be accepted, or ""."""
    if answer not in ANSWERS:
        return 'Put exactly one of "yes", "no", "sometimes" or "unknown" in answer'
    if wording.mentions(text, names(state)):
        return "Never say the mystery's name, or any of its names, while the game is on"
    if len(text) > 240:
        return "Keep the answer to a few words"
    return ""


def host_said(state: dict, answer: str, text: str, *, crisis: bool, context: Context) -> dict:
    """A companion host answered the open question from its own reasoning."""
    validate(state)
    due = owed(state)
    if not due or due["kind"] != "answer":
        raise IllegalMove("nothing_pending", "There's no question waiting for an answer.")
    state = _copy(state)
    if crisis:
        _record(state, state["host"], "reply", text, crisis=True)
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
    """The finished match. A game still going ends without a result; everything written is erased."""
    state = _copy(state)
    if state["result"] is None and state.get("mystery"):
        _finish(state, ENDED, context)
    elif state["result"] is None:
        state["result"] = ENDED
    state["ended"], state["ended_at"] = True, state.get("ended_at") or context.now
    return erase(state)


def erase(state: dict) -> dict:
    """Remove everything anyone wrote, the user's own secret included, keeping counts, the answers given,
    and the bank mystery's ID and name. Used when a match ends, is abandoned or is replaced by a new one."""
    state = _copy(state)
    state["events"], state["digest"], state["erased"] = [], "", True
    for entry in state["log"]:
        entry["text"] = ""
    turn = state.get("turn")
    if turn:
        turn.update(question=None, guess=None, steps=[])
    mystery = state.get("mystery")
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
    if state["result"] is None:
        return None
    mystery = state.get("mystery") or {}
    guesses = [{"seat": entry["seat"], "text": entry["text"], "correct": entry["correct"]}
               for entry in state["log"] if entry["kind"] == "guess"]
    return {"outcome": state["result"], "answer": mystery.get("answer") or None, "solved_by": state["solved_by"],
            "attempts": state["attempts"], "clues": state["clues"], "wrong": state["counts"]["wrong"],
            "remaining": state["max_attempts"] - state["attempts"], "guesses": guesses}


def secret_view(state: dict) -> dict | None:
    """The secret, for the user who hosts it. Nobody else's view ever has it."""
    mystery = state.get("mystery")
    if state["host"] != USER or not mystery or not mystery["answer"] or state["erased"]:
        return None
    return {"answer": mystery["answer"], "aliases": list(mystery["aliases"]), "also": list(mystery.get("also", [])),
            "category": mystery.get("category"), "source": mystery["source"]}


def view(state: dict, now: int | None = None) -> dict:
    """The match as the user may see it: never the threshold, a bank mystery's ID or facts, or the answer of
    a mystery someone else hosts before the game is over."""
    turn = state.get("turn")
    ended_at = state.get("ended_at") or now
    return {
        "phase": phase(state), "players": state["players"], "mode": state["mode"], "host": state["host"],
        "setup": dict(state["setup"]), "order": list(state["order"]), "category": state["category"],
        "secret": secret_view(state),
        "max_attempts": state["max_attempts"], "attempts": state["attempts"],
        "remaining": state["max_attempts"] - state["attempts"], "clues": state["clues"],
        "turn": public_turn(state) if turn else None, "owed": owed(state),
        "log": [dict(entry) for entry in state["log"]],
        "events": [dict(event) for event in state["events"]], "earlier": bool(state["digest"]),
        "counts": dict(state["counts"]), "moves": moves_open(state), "result": result_view(state),
        "erased": state["erased"], "started_at": state["started_at"], "ended_at": state.get("ended_at"),
        "duration_s": max(0, (ended_at - state["started_at"]) // 1000) if ended_at else None,
    }


def preview(state: dict) -> dict:
    """What a list of matches shows."""
    result = result_view(state)
    return {"phase": phase(state), "players": state["players"], "mode": state["mode"], "host": state["host"],
            "attempts": state["attempts"], "max_attempts": state["max_attempts"],
            "result": result["outcome"] if result else None,
            "answer": result["answer"] if result and (state.get("mystery") or {}).get("source") == "bank" else None,
            "solved_by": state["solved_by"]}
