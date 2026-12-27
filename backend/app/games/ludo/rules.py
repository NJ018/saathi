"""The JoySide AI Ludo rules, version 1.

1. A six brings a token out of the yard onto its starting square.
2. Tokens move clockwise by the die along their own path (app.games.ludo.board)
   and need the exact number to reach home.
3. Landing on an opponent's token on an ordinary shared square captures it: it
   goes back to its yard. Starting squares and starred squares are safe, and so
   is a home lane.
4. A token may not land on another of the same player's tokens on an ordinary
   shared square. Safe squares and home lanes hold any number. Tokens may pass
   each other; there are no blockades.
5. A six, a capture or bringing a token home earns one more roll. Several at
   once still earn only one.
6. A third six in a row doesn't count and ends the turn. Anything but a six, and
   the end of the turn, resets the count.
7. With nothing to move, the turn passes by itself. A six still earns another
   roll unless it is the third.
8. A player with all four tokens home takes the next place and stops playing.
   The match goes on until one player is left, who takes last place.

Everything here is pure: no randomness, database or network. The die is always
passed in.
"""
from app.games.base import IllegalMove, Played
from app.games.ludo import state as position
from app.games.ludo.board import HOME, LAST_ON_TRACK, START, YARD, is_safe, square

# Why a token can't use a roll.
NEEDS_SIX, NEEDS_EXACT, OWN_TOKEN = "needs_six", "needs_exact", "own_token"


def target(progress: int, die: int) -> int | None:
    """Where a token would land, ignoring other tokens, or None if the die is no use to it."""
    if progress == YARD:
        return START if die == 6 else None
    landing = progress + die
    return landing if progress != HOME and landing <= HOME else None


def blocked(state: dict, seat: int, token: int, die: int) -> str | None:
    """Why this token can't move, or None if it can. Finished tokens report NEEDS_EXACT."""
    row = state["tokens"][seat]
    landing = target(row[token], die)
    if landing is None:
        return NEEDS_SIX if row[token] == YARD else NEEDS_EXACT
    if not is_safe(state["colours"][seat], landing) and any(
            step == landing for index, step in enumerate(row) if index != token):
        return OWN_TOKEN
    return None


def movable(state: dict, seat: int, die: int) -> list[int]:
    return [token for token in range(len(state["tokens"][seat])) if blocked(state, seat, token, die) is None]


def legal_tokens(state: dict) -> list[int]:
    """Tokens the player to act may move now. Empty unless a die is waiting."""
    return movable(state, state["turn"], state["dice"]) if state["phase"] == position.MOVE else []


def victims(state: dict, seat: int, landing: int) -> list[tuple[int, int]]:
    """Opponent tokens, as (seat, token), captured by `seat` landing on `landing`."""
    colour = state["colours"][seat]
    if is_safe(colour, landing):
        return []
    here = square(colour, landing)
    return [(other, token) for other, row in enumerate(state["tokens"]) if other != seat
            for token, step in enumerate(row) if square(state["colours"][other], step) == here]


def next_seat(state: dict, seat: int) -> int:
    """The next player clockwise who hasn't finished."""
    seats = len(state["tokens"])
    return next(other for other in ((seat + step) % seats for step in range(1, seats + 1))
                if other not in state["ranking"])


def _pass_turn(state: dict, seat: int) -> None:
    state.update(turn=next_seat(state, seat), phase=position.ROLL, dice=None, sixes=0)


def _ensure_turn(state: dict, seat: int, phase: str) -> dict:
    state = position.validate(state)
    if state["phase"] == position.OVER:
        raise IllegalMove("game_over", "This game has already finished.")
    if seat != state["turn"]:
        raise IllegalMove("not_your_turn", "It isn't your turn.")
    if state["phase"] != phase:
        raise IllegalMove("roll_first" if phase == position.MOVE else "move_first",
                          "Roll the dice first." if phase == position.MOVE else "Choose a token to move first.")
    return position.copy(state)


def roll(state: dict, seat: int, die: int, chosen=None) -> Played:
    """Apply a die. The turn then waits for a token, or resolves itself if nothing can move."""
    state = _ensure_turn(state, seat, position.ROLL)
    if isinstance(die, bool) or die not in (1, 2, 3, 4, 5, 6):
        raise IllegalMove("invalid_move", "A die shows 1 to 6.")
    six = die == 6
    stats = state["stats"][seat]
    stats["rolls"] += 1
    stats["sixes"] += six
    state["sixes"] = state["sixes"] + 1 if six else 0
    event, facts = {"type": "roll", "value": die}, {"six"} if six else set()
    if state["sixes"] == 3:
        _pass_turn(state, seat)
        event["result"] = "third_six"
        facts = {"third_six"}
    elif options := movable(state, seat, die):
        state.update(phase=position.MOVE, dice=die)
        event["result"] = "choose"
        # Tokens on the same spot are one choice. Screens give a real decision more time.
        choices = len({state["tokens"][seat][token] for token in options})
        if choices > 1:
            event["choices"] = choices
    else:
        reasons = {blocked(state, seat, token, die) for token, step in enumerate(state["tokens"][seat]) if step != HOME}
        event.update(result="no_move", reasons=sorted(reasons))
        facts.add("no_move")
        if NEEDS_EXACT in reasons:
            facts.add("missed_home")
        if six:
            event["again"] = True
            facts.add("again")
        else:
            _pass_turn(state, seat)
    event["next"] = state["turn"]
    return Played(state, chosen, seat, frozenset(facts), event)


def move(state: dict, seat: int, token: int, chosen=None) -> Played:
    """Move a token by the waiting die, then resolve captures, bonus rolls and places."""
    state = _ensure_turn(state, seat, position.MOVE)
    die = state["dice"]
    if token not in movable(state, seat, die):
        raise IllegalMove("illegal_token", "That token can't move with this roll.")
    colour, row = state["colours"][seat], state["tokens"][seat]
    start, landing = row[token], target(row[token], die)
    captured = victims(state, seat, landing)
    event = {"type": "move", "token": token, "value": die, "from": start, "to": landing}
    facts = set()
    row[token] = landing
    if start == YARD:
        facts.add("released")
    elif landing <= LAST_ON_TRACK and is_safe(colour, landing) and not is_safe(colour, start):
        facts.add("safe")
    for other, victim in captured:
        state["tokens"][other][victim] = YARD
        state["stats"][seat]["captures"] += 1
        state["stats"][other]["lost"] += 1
    if captured:
        event["captured"] = [{"seat": other, "token": victim} for other, victim in captured]
        facts.add("captured")
    if landing == HOME:
        event["home"] = True
        facts.add("home")

    bonus = [why for why, earned in (("six", die == 6), ("capture", captured), ("home", landing == HOME)) if earned]
    if all(step == HOME for step in row):
        state["ranking"].append(seat)
        event["place"] = len(state["ranking"])
        facts.add("finished")
        left = [other for other in range(len(state["tokens"])) if other not in state["ranking"]]
        if len(left) == 1:
            state["ranking"] += left
            state.update(turn=None, phase=position.OVER, dice=None, sixes=0)
            facts.add("over")
        else:
            _pass_turn(state, seat)
    elif bonus:
        state.update(phase=position.ROLL, dice=None)
        event.update(again=True, bonus=bonus)
        facts.add("again")
    else:
        _pass_turn(state, seat)
    event["next"] = state["turn"]
    return Played(state, chosen, seat, frozenset(facts), event)
