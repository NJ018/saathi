"""How companions answer quiz questions: a small local model of knowing, guessing and timing.

No language model is asked. The server already holds the answer, so a companion's answer is
drawn when the question is shown: they "know" it with a chance set by KNOWS and their category
strengths, and otherwise guess among all the choices, which makes two-choice questions easier
for them just as for people. A wrong answer is any wrong choice, picked with confidence. The
plan is saved with the match and never depends on the user's answer, so reloading or retrying
can't change it.

Timing comes from a pace (quick, steady or deliberate) plus reading time for long questions.
Now and then a companion hesitates until late, and rarely runs out of time. Once the user has
answered, anyone still thinking answers within a few seconds, so nobody waits out the clock.

Strengths are small and balanced (each character's add up to about zero), drawn from each
character's description in the persona registry, never from gender, age or relationship.
"""
from dataclasses import dataclass, field
from random import Random

KNOWS = 0.52                 # base chance of knowing an answer outright
LOWEST, HIGHEST = 0.3, 0.8   # bounds after strengths
HESITATE, TIME_OUT = 0.1, 0.03
FASTEST_MS = 2500            # nobody answers sooner
MARGIN_MS = 1500             # a planned answer lands at least this long before the deadline
READING_MS_PER_CHAR = 25     # extra thinking for every character beyond READ_FREE
READ_FREE = 120
AFTER_USER_MS = (1200, 900, 700)   # first delay, step per companion, random spread, once the user has answered


@dataclass(frozen=True)
class Pace:
    mean_ms: int
    spread_ms: int


PACES = {
    "quick": Pace(8000, 2500),
    "steady": Pace(11000, 3000),
    "deliberate": Pace(14000, 3500),
}


@dataclass(frozen=True)
class QuizPlayer:
    pace: str
    strengths: dict[str, float] = field(default_factory=dict)


# Aarav notices funny little details; Meera follows the interesting thread; Arjun makes a big
# dilemma smaller; Ananya is straight-talking; Papa takes the longer view; Maa notices ordinary
# things; Kabir is measured and observant; Aditya celebrates small things; Kiara is quick-witted.
PLAYERS = {
    "aarav": QuizPlayer("quick", {"object-guess": 0.05, "movie-clue": 0.03, "brain-teasers": -0.05, "nostalgia": -0.02}),
    "meera": QuizPlayer("steady", {"brain-teasers": 0.04, "movie": 0.03, "object-guess": -0.04, "nostalgia": -0.03}),
    "arjun": QuizPlayer("steady", {"brain-teasers": 0.05, "movie-clue": 0.02, "movie": -0.04, "object-guess": -0.03}),
    "ananya": QuizPlayer("steady", {"nostalgia": 0.04, "object-guess": 0.03, "brain-teasers": -0.04, "movie-clue": -0.03}),
    "papa": QuizPlayer("deliberate", {"brain-teasers": 0.04, "movie-clue": 0.02, "movie": -0.03, "object-guess": -0.03}),
    "maa": QuizPlayer("deliberate", {"object-guess": 0.05, "nostalgia": 0.02, "brain-teasers": -0.03, "movie-clue": -0.04}),
    "kabir": QuizPlayer("deliberate", {"brain-teasers": 0.05, "nostalgia": 0.02, "movie": -0.04, "movie-clue": -0.03}),
    "aditya": QuizPlayer("quick", {"movie": 0.04, "nostalgia": 0.03, "brain-teasers": -0.04, "object-guess": -0.03}),
    "kiara": QuizPlayer("quick", {"movie-clue": 0.05, "movie": 0.02, "brain-teasers": -0.04, "nostalgia": -0.03}),
}
DEFAULT = QuizPlayer("steady")


def player(character: str) -> QuizPlayer:
    return PLAYERS.get(character, DEFAULT)


def chance(character: str, category: str, choices: int) -> float:
    """The chance a companion answers correctly: knowing it, or guessing right."""
    knows = min(HIGHEST, max(LOWEST, KNOWS + player(character).strengths.get(category, 0.0)))
    return knows + (1 - knows) / choices


def plan(character: str, category: str, text: str, options: list[str], answer: str, shown_at: int,
         deadline: int, rng: Random) -> dict:
    """{"option": a letter or None, "at": epoch ms when they lock in}. Correctness and timing are
    drawn independently, so how fast someone answers says nothing about whether they're right."""
    correct = rng.random() < chance(character, category, len(options))
    wrong = [letter for letter in options if letter != answer]
    option = answer if correct else rng.choice(wrong)
    window = deadline - shown_at
    if rng.random() < TIME_OUT:
        return {"option": None, "at": deadline}
    pace = PACES[player(character).pace]
    if rng.random() < HESITATE:
        delay = rng.uniform(0.7, 0.9) * window
    else:
        delay = rng.gauss(pace.mean_ms, pace.spread_ms) + READING_MS_PER_CHAR * max(0, len(text) - READ_FREE)
    delay = min(max(FASTEST_MS, delay), window - MARGIN_MS)
    return {"option": option, "at": shown_at + int(delay)}


def hurry(plans: list[dict | None], now: int, rng: Random) -> list[dict | None]:
    """After the user answers, companions still thinking lock in one after another within a few
    seconds. Someone who would have run out of time passes instead. `plans` has one entry per
    seat, None for the user."""
    first, step, spread = AFTER_USER_MS
    waiting = sorted((seat for seat, item in enumerate(plans) if item and item["at"] > now),
                     key=lambda seat: plans[seat]["at"])
    out = list(plans)
    for order, seat in enumerate(waiting):
        soon = now + first + step * order + int(rng.uniform(0, spread))
        out[seat] = {**plans[seat], "at": min(plans[seat]["at"], soon) if plans[seat]["option"] else soon}
    return out
