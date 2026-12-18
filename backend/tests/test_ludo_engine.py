"""The Ludo engine: board, dice, rules, turns, places and companion strategies. No network or database."""
import copy
from collections import Counter
from random import Random

import pytest

from app.games import GAMES
from app.games.base import IllegalMove, is_stepwise
from app.games.ludo import MoveToken, Roll, dice, rules, strategies
from app.games.ludo import state as position
from app.games.ludo.board import (COLOURS, HOME, SAFE_SQUARES, TRACK_CELLS, TRACK_SQUARES, YARD, cell, is_safe,
                                  seat_colours, square)
from app.games.personalities import PERSONALITIES, style_for
from app.personas.registry import CHARACTERS

LUDO = GAMES["ludo"]
Y = YARD


def table(tokens, *, turn=0, phase="roll", die=None, sixes=0, ranking=(), first=0, levels=None, colour="red"):
    """A position with the given tokens, one row of four per seat."""
    state = LUDO.start(first, colour=colour, levels=levels or (None, *["hard"] * (len(tokens) - 1)))
    return position.validate({**state, "tokens": [list(row) for row in tokens], "turn": turn, "phase": phase,
                              "dice": die, "sixes": sixes, "ranking": list(ranking)})


def roll(state, die, seat=None):
    return LUDO.play(state, state["turn"] if seat is None else seat, Roll(die))


def move(state, token, seat=None):
    return LUDO.play(state, state["turn"] if seat is None else seat, MoveToken(token))


def refused(code, action):
    with pytest.raises(IllegalMove) as error:
        action()
    assert error.value.code == code


def play_out(levels, seed, styles=None, check=None):
    """Play a whole match with seeded dice. Every seat is a companion."""
    rng = Random(seed)
    state, steps = LUDO.start(seed % len(levels), colour=COLOURS[seed % 4], levels=levels), []
    while not LUDO.outcome(state).finished:
        seat = state["turn"]
        chosen = LUDO.choose_move(state, seat, levels[seat], (styles or ["steady"] * 4)[seat], rng)
        step = LUDO.play(state, seat, LUDO.with_chance(state, seat, chosen, lambda: rng.randint(1, 6)))
        if check:
            check(state, step)
        state = step.state
        steps.append(step)
        assert len(steps) < 10_000
    return state, steps


# --- Board ------------------------------------------------------------------------

def test_the_track_has_52_connected_squares_around_the_board():
    assert len(TRACK_CELLS) == len(set(TRACK_CELLS)) == TRACK_SQUARES == 52
    for (row, col), (next_row, next_col) in zip(TRACK_CELLS, TRACK_CELLS[1:] + TRACK_CELLS[:1], strict=True):
        # Neighbours touch. At the inner corners the track steps diagonally past the centre.
        assert max(abs(row - next_row), abs(col - next_col)) == 1
        assert 0 <= row < 15 and 0 <= col < 15


@pytest.mark.parametrize("colour, start, last, lane, home", [
    # The same fixed points are checked in frontend/tests/ludo.test.js.
    ("red", (6, 1), (7, 0), (7, 1), (7, 6)), ("green", (1, 8), (0, 7), (1, 7), (6, 7)),
    ("blue", (8, 13), (7, 14), (7, 13), (7, 8)), ("yellow", (13, 6), (14, 7), (13, 7), (8, 7)),
])
def test_each_colour_starts_laps_and_turns_into_its_own_lane(colour, start, last, lane, home):
    assert [cell(colour, step) for step in (0, 50, 51, HOME)] == [start, last, lane, home]
    path = [cell(colour, step) for step in range(HOME + 1)]
    assert len(set(path)) == HOME + 1
    for (row, col), (next_row, next_col) in zip(path, path[1:]):
        assert max(abs(row - next_row), abs(col - next_col)) == 1
    with pytest.raises(ValueError):
        cell(colour, YARD)


def test_home_lanes_are_private():
    lanes = {colour: {cell(colour, step) for step in range(51, HOME + 1)} for colour in COLOURS}
    for colour in COLOURS:
        assert not lanes[colour] & set(TRACK_CELLS)
        assert all(square(colour, step) is None for step in range(51, HOME + 1))
        for other in set(COLOURS) - {colour}:
            assert not lanes[colour] & {cell(other, step) for step in range(HOME + 1)}


def test_safe_squares_are_the_starts_and_the_stars():
    assert {TRACK_CELLS[index] for index in SAFE_SQUARES} == {
        (6, 1), (1, 8), (8, 13), (13, 6), (2, 6), (6, 12), (12, 8), (8, 2)}
    assert all(is_safe(colour, 0) and is_safe(colour, 8) and is_safe(colour, 51) for colour in COLOURS)
    assert not is_safe("red", 1) and is_safe("red", 13) and not is_safe("red", 50)
    # Paths cross the end of the numbering: green's lap wraps from square 51 to 0.
    assert square("green", 38) == 51 and square("green", 39) == 0 and square("green", 50) == 11


@pytest.mark.parametrize("colour", COLOURS)
def test_seats_go_clockwise_and_two_players_sit_opposite(colour):
    index = COLOURS.index(colour)
    assert seat_colours(colour, 2) == (colour, COLOURS[(index + 2) % 4])
    for seats in (3, 4):
        assert seat_colours(colour, seats) == tuple(COLOURS[(index + step) % 4] for step in range(seats))


def test_the_registry_exposes_ludo_beside_tic_tac_toe():
    assert list(GAMES) == ["tic-tac-toe", "ludo", "chess", "quiz-battle", "truth-or-dare", "would-you-rather",
                           "20-questions", "love-talk"]
    assert LUDO.player_counts == (2, 3, 4) and list(LUDO.levels) == list(GAMES["tic-tac-toe"].levels)
    assert is_stepwise(LUDO) and not is_stepwise(GAMES["tic-tac-toe"])


# --- Dice -------------------------------------------------------------------------

def test_the_die_is_fair_and_within_range():
    counts = Counter(dice.roll() for _ in range(12_000))
    assert set(counts) == {1, 2, 3, 4, 5, 6}
    # 12,000 rolls: each face is expected 2,000 times, standard deviation 41. Eight deviations allowed.
    assert all(abs(count - 2000) < 330 for count in counts.values())


def test_the_die_uses_the_operating_systems_randomness(monkeypatch):
    asked = []
    monkeypatch.setattr(dice.secrets, "randbelow", lambda sides: asked.append(sides) or sides - 1)
    assert dice.roll() == 6 and asked == [6]


def test_only_a_legal_roll_uses_the_dice():
    state = LUDO.new_state(0)
    assert LUDO.with_chance(state, 0, Roll(), lambda: 4) == Roll(4)
    assert LUDO.with_chance(state, 0, Roll(6), lambda: 2) == Roll(2), "a value that came from elsewhere is replaced"

    def unused():
        pytest.fail("no dice needed")

    assert LUDO.with_chance(state, 0, MoveToken(1), unused) == MoveToken(1)
    assert LUDO.with_chance(state, 1, Roll(), unused) == Roll()
    waiting = LUDO.play(state, 0, Roll(6)).state
    assert LUDO.with_chance(waiting, 0, Roll(), unused) == Roll()
    with pytest.raises(IllegalMove, match="Choose a token"):
        LUDO.play(waiting, 0, Roll())


@pytest.mark.parametrize("die", [0, 7, -1, 2.5, True, None, "6"])
def test_impossible_dice_are_refused(die):
    refused("invalid_move", lambda: roll(LUDO.new_state(0), die))


# --- Starting and releasing -----------------------------------------------------------

@pytest.mark.parametrize("seats", [2, 3, 4])
def test_a_new_match(seats):
    state = LUDO.start(1, colour="blue", levels=(None, *["easy"] * (seats - 1)))
    assert position.validate(state) == state
    assert state["tokens"] == [[YARD] * 4] * seats and state["colours"][0] == "blue"
    assert (state["turn"], state["phase"], state["dice"]) == (1, "roll", None)
    assert LUDO.legal_moves(state) == [{"type": "roll"}] and LUDO.seat_to_move(state) == 1
    assert [LUDO.level_for(state, seat) for seat in range(seats)] == [None] + ["easy"] * (seats - 1)
    assert LUDO.marker(state, 0) == "blue"


@pytest.mark.parametrize("levels", [(None,), (None, "easy", "easy", "easy", "easy")])
def test_a_match_needs_two_to_four_seats(levels):
    refused("invalid_state", lambda: LUDO.start(0, colour="red", levels=levels))


@pytest.mark.parametrize("die", [1, 2, 3, 4, 5])
def test_the_turn_passes_when_every_token_waits_for_a_six(die):
    step = roll(LUDO.new_state(0), die)
    assert step.event == {"type": "roll", "value": die, "result": "no_move", "reasons": ["needs_six"], "next": 1}
    assert (step.state["turn"], step.state["phase"], step.state["dice"]) == (1, "roll", None)


def test_a_six_brings_a_token_out_and_rolls_again():
    rolled = roll(LUDO.new_state(0), 6)
    assert rolled.event["result"] == "choose" and rolled.state["dice"] == 6
    assert LUDO.legal_moves(rolled.state) == [{"type": "move", "token": token} for token in range(4)]
    moved = move(rolled.state, 2)
    assert moved.state["tokens"][0] == [Y, Y, 0, Y]
    assert moved.event == {"type": "move", "token": 2, "value": 6, "from": Y, "to": 0, "again": True, "bonus": ["six"],
                           "next": 0}
    assert (moved.state["turn"], moved.state["phase"], moved.state["sixes"]) == (0, "roll", 1)
    assert {"released", "again"} <= moved.facts


def test_steps_must_come_in_order_from_the_player_on_turn():
    state = LUDO.new_state(0)
    refused("roll_first", lambda: move(state, 0))
    refused("not_your_turn", lambda: roll(state, 3, seat=1))
    waiting = roll(state, 6).state
    refused("move_first", lambda: roll(waiting, 6))
    refused("not_your_turn", lambda: move(waiting, 0, seat=1))


# --- Moving -----------------------------------------------------------------------

def test_a_token_moves_by_the_die_and_the_turn_passes():
    waiting = roll(table([[10, Y, Y, Y], [Y] * 4]), 4).state
    assert rules.legal_tokens(waiting) == [0]
    moved = move(waiting, 0)
    assert moved.state["tokens"][0][0] == 14 and moved.state["turn"] == 1 and moved.state["dice"] is None
    assert moved.event["next"] == 1 and "again" not in moved.event
    refused("illegal_token", lambda: move(waiting, 1))


@pytest.mark.parametrize("progress, die, landing", [(48, 1, 49), (48, 2, 50), (48, 3, 51), (50, 1, 51), (45, 6, 51),
                                                    (51, 5, 56), (55, 1, 56)])
def test_tokens_turn_into_their_own_lane_and_need_the_exact_number(progress, die, landing):
    state = table([[progress, Y, Y, Y], [Y] * 4], colour="yellow")
    assert move(roll(state, die).state, 0).state["tokens"][0][0] == landing


@pytest.mark.parametrize("progress, die", [(51, 6), (53, 4), (55, 2), (55, 6)])
def test_overshooting_home_is_illegal(progress, die):
    state = table([[progress, 3, Y, Y], [Y] * 4])
    waiting = roll(state, die).state
    assert 0 not in rules.legal_tokens(waiting)
    refused("illegal_token", lambda: move(waiting, 0))


def test_finished_tokens_never_move():
    waiting = roll(table([[HOME, 4, Y, Y], [Y] * 4]), 2).state
    assert rules.legal_tokens(waiting) == [1]


def test_missing_the_exact_number_is_explained():
    step = roll(table([[54, HOME, Y, Y], [Y] * 4]), 4)
    assert step.event["result"] == "no_move" and step.event["reasons"] == ["needs_exact", "needs_six"]
    assert "missed_home" in step.facts and step.state["turn"] == 1


# --- Sharing squares and captures -------------------------------------------------------

def test_own_tokens_cannot_share_an_ordinary_square():
    waiting = roll(table([[1, 4, Y, Y], [Y] * 4]), 3).state
    assert rules.legal_tokens(waiting) == [1]
    refused("illegal_token", lambda: move(waiting, 0))
    # With every token blocked, the turn passes and says why: 45 + 5 is taken and 53 + 5 is past home.
    stuck = roll(table([[45, 50, 53, HOME], [Y] * 4]), 5)
    assert rules.legal_tokens(stuck.state) == [1]
    none = roll(table([[46, 50, 55, HOME], [Y] * 4], sixes=0), 4)
    assert rules.legal_tokens(none.state) == [1]
    blocked = {token: rules.blocked(none.state, 0, token, 4) for token in range(4)}
    assert blocked == {0: "own_token", 1: None, 2: "needs_exact", 3: "needs_exact"}


@pytest.mark.parametrize("tokens, die, token, after", [
    ([3, 8, Y, Y], 5, 0, [8, 8, Y, Y]), ([0, Y, Y, Y], 6, 1, [0, 0, Y, Y]), ([50, 52, Y, Y], 2, 0, [52, 52, Y, Y])])
def test_own_tokens_share_safe_squares_and_the_home_lane(tokens, die, token, after):
    assert move(roll(table([tokens, [Y] * 4]), die).state, token).state["tokens"][0] == after


def test_tokens_pass_each_other_without_blockades():
    # Red at 10 passes blue's two tokens (squares 11 and 12) and its own at 13.
    state = table([[10, 13, Y, Y], [37, 38, Y, Y]])
    assert [square("blue", step) for step in (37, 38)] == [11, 12]
    moved = move(roll(state, 5).state, 0)
    assert moved.state["tokens"] == [[15, 13, Y, Y], [37, 38, Y, Y]]


def test_landing_on_an_opponent_sends_it_back_and_rolls_again():
    state = table([[10, Y, Y, Y], [38, 20, Y, Y]])
    moved = move(roll(state, 2).state, 0)
    assert moved.state["tokens"] == [[12, Y, Y, Y], [Y, 20, Y, Y]]
    assert moved.event["captured"] == [{"seat": 1, "token": 0}] and moved.event["bonus"] == ["capture"]
    assert (moved.state["turn"], moved.state["phase"], moved.state["sixes"]) == (0, "roll", 0)
    assert [row["captures"] for row in moved.state["stats"]] == [1, 0]
    assert [row["lost"] for row in moved.state["stats"]] == [0, 1]
    assert "captured" in moved.facts


@pytest.mark.parametrize("safe", sorted(SAFE_SQUARES - {0}))
def test_no_captures_on_safe_squares(safe):
    blue = (safe - 26) % 52
    if blue > 50:
        pytest.skip("not on blue's path")
    state = table([[safe - 1, Y, Y, Y], [blue, Y, Y, Y]])
    moved = move(roll(state, 1).state, 0)
    assert moved.state["tokens"] == [[safe, Y, Y, Y], [blue, Y, Y, Y]] and "captured" not in moved.event
    assert moved.state["turn"] == 1


def test_a_released_token_shares_its_starting_square_with_an_opponent():
    state = table([[Y] * 4, [26, Y, Y, Y]])
    assert square("blue", 26) == 0
    moved = move(roll(state, 6).state, 0)
    assert moved.state["tokens"] == [[0, Y, Y, Y], [26, Y, Y, Y]] and "captured" not in moved.event


def test_home_lanes_and_the_yard_cannot_be_hit():
    # Blue's home lane (51-55) is a different place from red's, even at the same progress.
    state = table([[50, Y, Y, Y], [53, Y, Y, Y]])
    assert move(roll(state, 3).state, 0).state["tokens"] == [[53, Y, Y, Y], [53, Y, Y, Y]]


# --- Extra rolls, sixes and turns ----------------------------------------------------------

def test_bringing_a_token_home_earns_one_roll():
    moved = move(roll(table([[52, 10, Y, Y], [Y] * 4]), 4).state, 0)
    assert moved.event["home"] is True and moved.event["bonus"] == ["home"]
    assert (moved.state["turn"], moved.state["phase"]) == (0, "roll")


def test_several_bonuses_still_earn_one_roll():
    state = table([[6, Y, Y, Y], [38, Y, Y, Y]])
    moved = move(roll(state, 6).state, 0)
    assert moved.event["bonus"] == ["six", "capture"] and moved.state["turn"] == 0
    after = move(roll(moved.state, 1).state, 0)
    assert after.state["turn"] == 1, "one extra roll, not two"


def test_a_third_six_in_a_row_is_lost_and_earlier_moves_stay():
    state = LUDO.new_state(0)
    for _ in range(2):
        state = move(roll(state, 6).state, 0).state
    assert state["tokens"][0] == [6, Y, Y, Y] and state["sixes"] == 2
    third = roll(state, 6)
    assert third.event == {"type": "roll", "value": 6, "result": "third_six", "next": 1}
    assert third.state["tokens"][0] == [6, Y, Y, Y]
    assert (third.state["turn"], third.state["phase"], third.state["sixes"]) == (1, "roll", 0)
    assert third.state["stats"][0] == {"rolls": 3, "sixes": 3, "captures": 0, "lost": 0}


def test_the_six_count_resets_after_another_number_and_between_turns():
    # 6, 6, then a capture with a 2 (which keeps the turn), then 6, 6: no penalty.
    state = table([[10, Y, Y, Y], [38, Y, Y, Y]], sixes=2)
    kept = move(roll(state, 2).state, 0).state
    assert kept["turn"] == 0 and kept["sixes"] == 0
    assert roll(kept, 6).event["result"] == "choose"
    passed = roll(table([[Y] * 4, [Y] * 4], sixes=2), 3).state
    assert passed["turn"] == 1 and passed["sixes"] == 0


def test_a_six_with_no_move_still_rolls_again_except_the_third():
    stuck = [[53, HOME, HOME, HOME], [Y] * 4]
    again = roll(table(stuck), 6)
    assert again.event["result"] == "no_move" and again.event["again"] is True
    assert (again.state["turn"], again.state["phase"], again.state["sixes"]) == (0, "roll", 1)
    lost = roll(table(stuck, sixes=2), 6)
    assert lost.event["result"] == "third_six" and lost.state["turn"] == 1


@pytest.mark.parametrize("seats", [2, 3, 4])
def test_turns_rotate_clockwise(seats):
    state, order = LUDO.start(1, colour="green", levels=(None, *["easy"] * (seats - 1))), []
    for _ in range(seats * 2):
        order.append(state["turn"])
        state = roll(state, 2).state
    assert order == [(1 + turn) % seats for turn in range(seats * 2)]


# --- Places -----------------------------------------------------------------------

def test_the_first_player_home_wins_a_two_player_match():
    moved = move(roll(table([[55, HOME, HOME, HOME], [3, Y, Y, Y]]), 1).state, 0)
    outcome = LUDO.outcome(moved.state)
    assert outcome.finished and outcome.winner == 0 and outcome.ranking == (0, 1)
    assert moved.event["place"] == 1 and moved.event["next"] is None and "again" not in moved.event
    assert moved.state["turn"] is None and LUDO.legal_moves(moved.state) == [] and LUDO.seat_to_move(moved.state) is None
    refused("game_over", lambda: roll(moved.state, 3, seat=1))
    assert position.validate(moved.state)


def test_a_larger_match_continues_without_the_finished_player():
    done = [HOME] * 4
    moved = move(roll(table([[55, HOME, HOME, HOME], [3, Y, Y, Y], [4, Y, Y, Y], [5, Y, Y, Y]]), 1).state, 0)
    assert not LUDO.outcome(moved.state).finished and moved.state["ranking"] == [0] and moved.state["turn"] == 1
    # The finished seat is skipped from now on.
    state = table([done, [9, Y, Y, Y], [9, Y, Y, Y], [9, Y, Y, Y]], turn=3, ranking=(0,))
    assert move(roll(state, 1).state, 0).state["turn"] == 1
    second = move(roll(table([done, [9, Y, Y, Y], [55, HOME, HOME, HOME], [9, Y, Y, Y]], turn=2, ranking=(0,)), 1).state, 0)
    assert second.event["place"] == 2 and second.state["ranking"] == [0, 2] and second.state["turn"] == 3
    third = move(roll(table([done, [9, Y, Y, Y], done, [55, HOME, HOME, HOME]], turn=3, ranking=(0, 2)), 1).state, 0)
    outcome = LUDO.outcome(third.state)
    assert outcome.finished and outcome.ranking == (0, 2, 3, 1) and outcome.winner == 0


def test_finished_tokens_do_not_decide_places_early():
    # Seat 1 is far ahead on progress but only finishing all four counts.
    state = table([[55, HOME, HOME, HOME], [55, 55, 55, 55]])
    assert LUDO.outcome(state).ranking == ()


# --- Saved state ----------------------------------------------------------------------

@pytest.mark.parametrize("change", [
    {"schema": 2}, {"rules": 9}, {"turn": 5}, {"turn": None}, {"phase": "done"}, {"dice": 3}, {"sixes": 3},
    {"tokens": [[57, Y, Y, Y], [Y] * 4]}, {"tokens": [[Y] * 3, [Y] * 4]}, {"tokens": [[True, Y, Y, Y], [Y] * 4]},
    {"tokens": [[Y] * 4]}, {"ranking": [0]}, {"ranking": [1, 1]}, {"colours": ["red", "red"]}, {"levels": [None]},
    {"phase": "move", "dice": 7}, {"phase": "over", "turn": None, "ranking": [0, 1]}, {"tokens": None},
    {"tokens": [[HOME] * 4, [Y] * 4]},
])
def test_damaged_saved_states_are_refused(change):
    refused("invalid_state", lambda: position.validate({**LUDO.new_state(0), **change}))
    refused("invalid_state", lambda: position.validate({}))


def test_playing_never_changes_the_state_it_was_given():
    state = table([[10, Y, Y, Y], [38, Y, Y, Y]])
    before = copy.deepcopy(state)
    waiting = roll(state, 2).state
    waited = copy.deepcopy(waiting)
    move(waiting, 0)
    assert state == before and waiting == waited


@pytest.mark.parametrize("action", [{}, None, {"type": "move"}, {"type": "move", "token": 4}, {"cell": 2},
                                    {"type": "move", "token": True}, {"type": "move", "token": "1"}])
def test_unknown_actions_are_refused(action):
    refused("invalid_move", lambda: LUDO.parse_move(action))


def test_a_client_roll_carries_no_value():
    assert LUDO.parse_move({"type": "roll", "value": 6, "die": 6}) == Roll(None)
    for move_made in (Roll(), MoveToken(3)):
        assert LUDO.parse_move(LUDO.action_for(move_made)) == move_made


def test_the_public_view_hides_nothing_needed_and_leaks_nothing_extra():
    view = LUDO.view(roll(table([[10, Y, Y, Y], [Y] * 4]), 4).state)
    assert set(view) == {"rules", "colours", "levels", "tokens", "turn", "phase", "dice", "sixes", "ranking", "stats",
                         "legal_tokens"}
    assert view["legal_tokens"] == [0] and view["dice"] == 4
    assert LUDO.view(LUDO.new_state(0))["legal_tokens"] == []


def test_descriptions_for_table_chat():
    state = table([[10, 52, HOME, Y], [Y] * 4])
    assert LUDO.describe(state) == ("Board: red has 1 home, 1 in its home lane, 1 on the track and 1 in the yard; "
                                    "blue has 0 home, 0 in its home lane, 0 on the track and 4 in the yard")
    assert LUDO.describe_event(roll(LUDO.new_state(0), 3).event) == "rolled a 3 and couldn't move"
    capture = move(roll(table([[10, Y, Y, Y], [38, Y, Y, Y]]), 2).state, 0)
    assert LUDO.describe_event(capture.event) == "moved a token and captured one"


def test_a_roll_says_how_many_different_choices_it_left():
    state = table([[8, 8, 20, Y], [Y] * 4])
    assert roll(state, 6).event["choices"] == 3, "two tokens on one square are the same choice"
    assert roll(state, 3).event["choices"] == 2
    assert "choices" not in roll(LUDO.new_state(0), 6).event, "four tokens in the yard are one choice"


# --- Whole matches --------------------------------------------------------------------

@pytest.mark.parametrize("seats", [2, 3, 4])
@pytest.mark.parametrize("seed", range(4))
def test_random_matches_always_finish_and_keep_the_rules(seats, seed):
    levels = tuple(Random(seed).choice(list(LUDO.levels)) for _ in range(seats))

    def check(before, step):
        position.validate(step.state)
        state, event = step.state, step.event
        if event["type"] == "move":
            assert event["token"] in rules.legal_tokens(before)
            assert step.state["tokens"][step.seat][event["token"]] == event["to"] <= HOME
            for hit in event.get("captured", ()):
                assert state["tokens"][hit["seat"]][hit["token"]] == YARD
        # No ordinary shared square ever holds two tokens.
        here = [square(colour, spot) for colour, row in zip(state["colours"], state["tokens"], strict=True)
                for spot in row if not is_safe(colour, spot)]
        assert len(here) == len(set(here))
        # Someone can always act, and nobody who finished is asked to.
        if not LUDO.outcome(state).finished:
            assert LUDO.legal_moves(state) and state["turn"] not in state["ranking"]

    state, steps = play_out(levels, seed, check=check)
    assert sorted(state["ranking"]) == list(range(seats))
    assert all(step == HOME for seat in state["ranking"][:-1] for step in state["tokens"][seat])
    assert not all(step == HOME for step in state["tokens"][state["ranking"][-1]])
    places = [step.seat for step in steps if "finished" in step.facts]
    assert places == state["ranking"][:-1]


def test_seeded_matches_replay_exactly():
    first, _ = play_out(("hard", "medium", "easy"), 7)
    assert play_out(("hard", "medium", "easy"), 7)[0] == first


# --- Companion strategies ----------------------------------------------------------------

def pick(state, level, style="steady", seed=0):
    chosen = LUDO.choose_move(state, state["turn"], level, style, Random(seed))
    return chosen.token


def test_a_companion_rolls_first_and_never_picks_the_die():
    state = LUDO.start(1, colour="red", levels=(None, "hard"))
    assert LUDO.choose_move(state, 1, "hard", "steady", Random(0)) == Roll(None)
    refused("not_your_turn", lambda: LUDO.choose_move(state, 0, "hard", "steady", Random(0)))
    refused("invalid_level", lambda: LUDO.choose_move(state, 1, "expert", "steady", Random(0)))


@pytest.mark.parametrize("level", ["medium", "hard"])
def test_better_levels_take_a_capture(level):
    # Seat 0 can hit blue on square 20 with token 1, or shuffle token 0 along.
    state = table([[2, 17, Y, Y], [46, Y, Y, Y]], phase="move", die=3)
    assert square("blue", 46) == 20
    choices = Counter(pick(state, level, seed=seed) for seed in range(60))
    assert choices[1] >= (50 if level == "medium" else 60)


@pytest.mark.parametrize("level", ["medium", "hard"])
def test_better_levels_take_a_token_home(level):
    state = table([[53, 20, Y, Y], [Y] * 4], phase="move", die=3)
    choices = Counter(pick(state, level, seed=seed) for seed in range(60))
    assert choices[0] >= (50 if level == "medium" else 60)


def test_hard_moves_an_exposed_token_to_safety():
    # Blue stands right behind (squares 26 and 27). This five takes red's token from 29 to the star on 34.
    state = table([[29, 2, Y, Y], [0, 1, Y, Y]], phase="move", die=5)
    assert pick(state, "hard") == 0


def test_hard_avoids_stopping_in_front_of_an_opponent():
    # Token 0 would land on square 30, two ahead of blue. Token 1 moves in the quiet stretch behind.
    state = table([[26, 10, Y, Y], [2, Y, Y, Y]], phase="move", die=4)
    assert strategies.exposure(strategies.after(state, 0, 0, 4), 0, 30) > 0.15
    assert pick(state, "hard", "steady") == 1


def test_beginner_spreads_over_every_legal_token():
    state = table([[2, 17, 30, Y], [46, Y, Y, Y]], phase="move", die=3)
    choices = Counter(pick(state, "beginner", seed=seed) for seed in range(150))
    assert set(choices) == {0, 1, 2} and min(choices.values()) > 25


def test_hit_chances_count_direct_rolls_and_a_six_first():
    # Blue stands 3 behind red's square 20: one direct roll in six, plus six then nothing useful.
    three_behind = table([[20, Y, Y, Y], [43, HOME, HOME, HOME]])
    assert square("blue", 43) == 17
    assert strategies.hit_chance(three_behind, 1, 20, bonus=False) == pytest.approx(1 / 6)
    # Eight behind needs a six and then a two.
    eight_behind = table([[20, Y, Y, Y], [38, HOME, HOME, HOME]])
    assert strategies.hit_chance(eight_behind, 1, 20) == pytest.approx(1 / 36)
    # A yard token needs a six to enter and then the exact distance from its start (square 26).
    from_yard = table([[30, Y, Y, Y], [Y] * 4])
    assert strategies.hit_chance(from_yard, 1, 30) == pytest.approx(1 / 36)
    assert strategies.exposure(from_yard, 0, 34) == 0, "a starred square is safe"
    # A token about to turn into its own lane can't reach squares past its lap.
    turning = table([[25, Y, Y, Y], [49, HOME, HOME, HOME]])
    assert square("blue", 49) == 23 and strategies.hit_chance(turning, 1, 25) == 0


def test_finished_players_are_no_threat():
    state = table([[20, Y, Y, Y], [HOME] * 4, [1, Y, Y, Y]], ranking=(1,), colour="red")
    assert strategies.hit_chance(state, 1, 20) == 0


def test_personalities_choose_differently_from_the_same_position():
    # With this three, token 0 can capture on square 20 and token 1 can reach the star on square 34.
    state = table([[17, 31, Y, Y], [46, 2, Y, Y]], phase="move", die=3)
    assert square("blue", 46) == 20 and 34 in SAFE_SQUARES
    attacker, guardian = strategies.STYLES["hunter"], strategies.STYLES["guardian"]
    taste = {name: strategies.score(state, 0, 0, 3, 2, style) - strategies.score(state, 0, 1, 3, 2, style)
             for name, style in (("hunter", attacker), ("guardian", guardian))}
    assert taste["hunter"] > taste["guardian"] + 10


def test_every_companion_has_a_distinct_ludo_style():
    styles = {key: style_for(key, "ludo") for key in CHARACTERS}
    assert set(PERSONALITIES) == set(CHARACTERS) and set(styles.values()) == set(strategies.STYLES)
    assert len(set(styles.values())) == len(CHARACTERS)
    assert style_for("aarav", "tic-tac-toe") == "attacking", "the Tic-Tac-Toe style is unchanged"


def test_every_level_and_style_always_chooses_a_legal_token():
    for seed, style in enumerate(strategies.STYLES):
        for level in LUDO.levels:
            rng = Random(seed)
            tokens = [[rng.choice([Y, *range(0, 56)]) for _ in range(4)] for _ in range(3)]
            for die in range(1, 7):
                state = {**LUDO.start(0, colour="red", levels=(None, level, level)), "tokens": tokens, "phase": "move",
                         "dice": die}
                if rules.legal_tokens(state):
                    assert pick(state, level, style, seed) in rules.legal_tokens(state)


def test_choices_are_reproducible_and_bounded(monkeypatch):
    state = table([[2, 17, 30, 40], [46, 5, 12, 33], [8, 19, 27, 45], [3, 16, 22, 41]], phase="move", die=3)
    assert len({pick(state, "hard", "playful", seed=4) for _ in range(5)}) == 1
    calls = []
    original = strategies.gain
    monkeypatch.setattr(strategies, "gain", lambda *args: calls.append(1) or original(*args))
    pick(state, "hard")
    assert len(calls) <= 4 * (1 + 6 * 4)


@pytest.mark.parametrize("better, worse, at_least", [("hard", "beginner", 80), ("hard", "easy", 80),
                                                     ("medium", "beginner", 75), ("hard", "medium", 54)])
def test_higher_levels_win_more(better, worse, at_least):
    # Seeded, so this never flakes. Seats and starting player alternate with the seed.
    games = 150
    wins = sum(play_out((better, worse), seed)[0]["ranking"][0] == 0 for seed in range(games))
    assert wins * 100 / games >= at_least, f"{better} won {wins} of {games}"


def test_dice_do_not_depend_on_the_player_or_level():
    # With one shared random source, the dice a seat sees are exactly the source's next values.
    values = iter([6, 1, 6, 2, 3, 6] * 400)
    seen = []

    def roll_die():
        value = next(values)
        seen.append(value)
        return value

    rng, state, rolled = Random(3), LUDO.start(0, colour="red", levels=("hard", "beginner")), []
    for _ in range(300):
        seat = state["turn"]
        chosen = LUDO.choose_move(state, seat, ("hard", "beginner")[seat], "hunter", rng)
        step = LUDO.play(state, seat, LUDO.with_chance(state, seat, chosen, roll_die))
        if step.event["type"] == "roll":
            rolled.append(step.event["value"])
        state = step.state
        if LUDO.outcome(state).finished:
            break
    assert rolled == seen
