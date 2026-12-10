"""How companions choose a token. Local arithmetic over the legal moves only.

Every move is scored in "steps", roughly what it is worth in squares travelled:

    advance   squares moved
    release   bringing a token out of the yard
    capture   the squares the captured token loses, plus its way back out
    finish    bringing a token home
    safety    moving an exposed token to a safe square (leaving one costs half)
    threat    chance to capture something next turn          (Hard only)
    risk      chance of being captured x what would be lost  (Medium and Hard)
    leader    favours the token nearest home; spread favours the one furthest back

A difficulty level sets how much of this a companion sees and how often it plays
at random. A style (one per companion) sets the weights. They are independent,
and neither touches the dice: companions know only what the user can see.

Hard also looks one roll ahead, at most 4 tokens x 6 rolls x 4 replies, so a
choice is always a small, fixed amount of work.
"""
from dataclasses import dataclass
from random import Random

from app.games.base import Level
from app.games.ludo import state as position
from app.games.ludo.board import HOME, LAST_ON_TRACK, START, TRACK_SQUARES, YARD, is_safe, square
from app.games.ludo.rules import movable, target, victims

ENTRY = 8            # steps a token in the yard is behind one on its starting square
RELEASE = 10
FINISH = 12
SAFETY = 4
EXTRA_ROLL = 3.5     # the average roll
FOLLOW_UP = 0.5      # how much Hard trusts its one-roll look ahead


@dataclass(frozen=True)
class LudoLevel(Level):
    random_chance: float = 0.0    # how often it plays any legal token
    sight: int = 0                # 0: the move itself, 1: adds safety and direct risk, 2: adds threats and look-ahead


LEVELS: dict[str, LudoLevel] = {level.key: level for level in (
    LudoLevel("beginner", "Beginner", "Moves any token it can, with no plan.", random_chance=1.0),
    LudoLevel("easy", "Easy", "Likes captures and getting home, but misses plenty.", random_chance=0.45),
    LudoLevel("medium", "Medium", "Weighs captures against safety, with the odd slip.", random_chance=0.1, sight=1),
    LudoLevel("hard", "Hard", "Plays the odds: threats, safe squares and the next roll. Dice stay fair.", sight=2),
)}


@dataclass(frozen=True)
class Weights:
    advance: float = 1.0
    release: float = 1.0
    capture: float = 1.0
    finish: float = 1.0
    safety: float = 1.0
    threat: float = 1.0
    risk: float = 1.0
    leader: float = 0.0
    spread: float = 0.0
    whim: float = 0.0     # random wobble in steps, ignored on Hard


STYLES: dict[str, Weights] = {
    "hunter": Weights(capture=1.7, threat=1.6, risk=0.65),
    "playful": Weights(release=1.2, spread=0.5, whim=3.0),
    "rival": Weights(capture=1.4, threat=1.4, risk=0.85, leader=0.3),
    "protector": Weights(safety=1.7, risk=1.5),
    "finisher": Weights(finish=1.5, leader=1.0, safety=1.2, risk=1.1),
    "guardian": Weights(safety=2.2, risk=1.9, capture=0.6, threat=0.5),
    "steady": Weights(safety=1.2, risk=1.25),
    "opportunist": Weights(capture=1.3, finish=1.4, release=1.2, risk=0.8),
    "adventurer": Weights(release=1.5, spread=1.5, risk=0.75, whim=1.5),
}


def worth(progress: int) -> float:
    """What losing a token here costs its owner, in steps."""
    return 0 if progress == YARD else progress + ENTRY


def hit_chance(state: dict, hunter: int, here: int, *, bonus: bool = True) -> float:
    """Chance that `hunter` lands on shared square `here` on its next turn, by a
    direct roll or (with `bonus`) a six followed by the exact rest."""
    colour = state["colours"][hunter]
    direct, after_six = set(), set()
    start = square(colour, START)
    for step in state["tokens"][hunter]:
        if step == YARD:
            gap = (here - start) % TRACK_SQUARES
            if 1 <= gap <= 6:
                after_six.add(gap)
            continue
        if step > LAST_ON_TRACK:
            continue
        gap = (here - square(colour, step)) % TRACK_SQUARES
        if not 1 <= gap <= 12 or step + gap > LAST_ON_TRACK:
            continue
        (direct if gap <= 6 else after_six).add(gap if gap <= 6 else gap - 6)
    chance = len(direct) / 6
    if bonus and 6 not in direct:
        chance += len(direct | after_six) / 36
    return chance


def exposure(state: dict, seat: int, progress: int, *, bonus: bool = True) -> float:
    """Chance that a token of `seat` at `progress` is captured before its owner plays again."""
    colour = state["colours"][seat]
    if progress == YARD or is_safe(colour, progress):
        return 0.0
    here, survives = square(colour, progress), 1.0
    for other in range(len(state["tokens"])):
        if other != seat and other not in state["ranking"]:
            survives *= 1 - hit_chance(state, other, here, bonus=bonus)
    return 1 - survives


def at_risk(state: dict, seat: int) -> float:
    """Expected steps `seat` loses to captures before its next turn."""
    return sum(exposure(state, seat, step) * worth(step) for step in state["tokens"][seat])


def in_reach(state: dict, seat: int) -> float:
    """Expected steps `seat` could cost its opponents on its next turn."""
    total = 0.0
    for other, row in enumerate(state["tokens"]):
        if other == seat:
            continue
        for step in row:
            if step != YARD and not is_safe(state["colours"][other], step):
                total += hit_chance(state, seat, square(state["colours"][other], step), bonus=False) * worth(step)
    return total


def after(state: dict, seat: int, token: int, die: int) -> dict:
    """The tokens after a move. Only `tokens` changes; enough for scoring."""
    tokens = [list(row) for row in state["tokens"]]
    landing = target(tokens[seat][token], die)
    for other, victim in victims(state, seat, landing):
        tokens[other][victim] = YARD
    tokens[seat][token] = landing
    return {**state, "tokens": tokens}


def gain(state: dict, seat: int, token: int, die: int, weights: Weights) -> float:
    """What the move achieves by itself: travel, release, captures and getting home."""
    start = state["tokens"][seat][token]
    landing = target(start, die)
    score = weights.release * RELEASE if start == YARD else weights.advance * (landing - start)
    captured = victims(state, seat, landing)
    score += weights.capture * sum(worth(state["tokens"][other][victim]) for other, victim in captured)
    if landing == HOME:
        score += weights.finish * FINISH
    if die != 6 and (captured or landing == HOME):
        score += EXTRA_ROLL
    return score + 4 * (weights.leader * landing + weights.spread * (HOME - landing)) / HOME


def look_ahead(state: dict, seat: int, weights: Weights) -> float:
    """The average of the best gain over the six rolls the player could make next."""
    total = 0.0
    for die in range(1, 7):
        options = movable(state, seat, die)
        if options:
            total += max(gain(state, seat, token, die, weights) for token in options)
    return total / 6


def score(state: dict, seat: int, token: int, die: int, sight: int, weights: Weights) -> float:
    total = gain(state, seat, token, die, weights)
    if not sight:
        return total
    colour, start = state["colours"][seat], state["tokens"][seat][token]
    landing = target(start, die)
    if start != YARD:
        was_safe, now_safe = is_safe(colour, start), is_safe(colour, landing)
        total += weights.safety * SAFETY * (now_safe and not was_safe)
        total -= weights.safety * SAFETY / 2 * (was_safe and not now_safe)
    result = after(state, seat, token, die)
    if sight == 1:
        before = exposure(state, seat, start, bonus=False) * worth(start)
        return total - weights.risk * (exposure(result, seat, landing, bonus=False) * worth(landing) - before)
    total -= weights.risk * (at_risk(result, seat) - at_risk(state, seat))
    total += weights.threat * 0.5 * in_reach(result, seat)
    return total + FOLLOW_UP * look_ahead(result, seat, weights)


def choose(state: dict, seat: int, level: LudoLevel, style: str, rng: Random) -> int:
    """The token to move. Always one of the legal ones."""
    die, options = state["dice"], movable(state, seat, state["dice"])
    assert state["phase"] == position.MOVE and options
    if len(options) == 1:
        return options[0]
    if level.random_chance and rng.random() < level.random_chance:
        return rng.choice(options)
    weights = STYLES.get(style, STYLES["steady"])
    wobble = 0 if level.sight == 2 else weights.whim
    scores = {token: score(state, seat, token, die, level.sight, weights) + (rng.uniform(-wobble, wobble) if wobble else 0)
              for token in options}
    best = max(scores.values())
    return rng.choice([token for token in options if scores[token] >= best - 1e-9])
