"""Tic-Tac-Toe rules, Minimax, difficulty levels and playing styles (pure engine, no API)."""
import copy
from dataclasses import replace
from random import Random

import pytest

from app.games import GAMES, get_engine
from app.games.base import IllegalMove
from app.games.tictactoe import (LEVELS, LINES, STYLES, TicTacToe, best_moves, empty_cells, line_winner, minimax,
                                 pick_move, place, scored_moves, to_move)

game = TicTacToe()
HUMAN, COMPANION = 0, 1


def state(board, first=HUMAN):
    return {"schema": 1, "board": board.replace(" ", ""), "first": first}


def play_all(first, cells):
    current = game.new_state(first)
    for cell in cells:
        current = game.play(current, game.seat_to_move(current), cell).state
    return current


def reachable_states():
    """Every position reachable from the empty board, X to move first."""
    seen, frontier = set(), ["........."]
    while frontier:
        board = frontier.pop()
        if board in seen:
            continue
        seen.add(board)
        if line_winner(board) or "." not in board:
            continue
        frontier.extend(place(board, cell, to_move(board)) for cell in empty_cells(board))
    return seen


# --- Rules ----------------------------------------------------------------------

def test_registry_exposes_tic_tac_toe():
    assert get_engine("tic-tac-toe") is GAMES["tic-tac-toe"]
    assert GAMES["tic-tac-toe"].player_counts == (2,)
    assert list(GAMES["tic-tac-toe"].levels) == ["beginner", "easy", "medium", "hard"]
    with pytest.raises(KeyError):
        get_engine("carrom")


@pytest.mark.parametrize("line", LINES)
def test_every_winning_line_ends_the_game_for_the_right_seat(line):
    # X plays the line; O's two marks elsewhere can never complete a line of their own.
    noughts = [cell for cell in range(9) if cell not in line][:2]
    moves = [line[0], noughts[0], line[1], noughts[1], line[2]]
    final = play_all(HUMAN, moves)
    result = game.outcome(final)
    assert result.finished and result.winner == HUMAN and result.line == tuple(sorted(line))
    assert game.legal_moves(final) == []
    assert game.seat_to_move(final) is None


def test_the_companion_can_win_as_o():
    final = play_all(HUMAN, [0, 4, 1, 2, 8, 6])
    result = game.outcome(final)
    assert (result.winner, result.line) == (COMPANION, (2, 4, 6))
    assert game.marker(final, COMPANION) == "O"


def test_a_full_board_without_a_line_is_a_draw():
    moves = [0, 4, 8, 1, 7, 6, 2, 5, 3]
    current = game.new_state(HUMAN)
    for cell in moves[:-1]:
        current = game.play(current, game.seat_to_move(current), cell).state
    last = game.play(current, game.seat_to_move(current), moves[-1])
    assert "draw" in last.facts and "win" not in last.facts
    assert last.state["board"] == "XOXXOOOXX"
    result = game.outcome(last.state)
    assert result.finished and result.winner is None and result.line is None


def test_completing_two_lines_at_once_highlights_both():
    final = game.play(state(".XXXOOXOO"), HUMAN, 0)
    result = game.outcome(final.state)
    assert "win" in final.facts
    assert result.winner == HUMAN and result.line == (0, 1, 2, 3, 6)


@pytest.mark.parametrize("first", [HUMAN, COMPANION])
def test_the_starting_seat_plays_x_and_moves_first(first):
    start = game.new_state(first)
    assert game.seat_to_move(start) == first
    assert game.marker(start, first) == "X" and game.marker(start, 1 - first) == "O"
    after = game.play(start, first, 4).state
    assert after["board"][4] == "X" and game.seat_to_move(after) == 1 - first
    with pytest.raises(IllegalMove):
        game.new_state(2)


def test_legal_moves_are_the_empty_squares():
    assert game.legal_moves(game.new_state(HUMAN)) == list(range(9))
    assert game.legal_moves(play_all(HUMAN, [4, 0])) == [1, 2, 3, 5, 6, 7, 8]


@pytest.mark.parametrize("cell", [-1, 9, "4", 4.0, True, None])
def test_invalid_cells_are_rejected(cell):
    with pytest.raises(IllegalMove) as error:
        game.play(game.new_state(HUMAN), HUMAN, cell)
    assert error.value.code == "invalid_move"
    with pytest.raises(IllegalMove):
        game.parse_move({"cell": cell})
    with pytest.raises(IllegalMove):
        game.parse_move("4")


def test_occupied_squares_wrong_turns_and_finished_games_are_rejected_without_changing_state():
    current = play_all(HUMAN, [4])
    snapshot = copy.deepcopy(current)
    with pytest.raises(IllegalMove) as taken:
        game.play(current, COMPANION, 4)
    with pytest.raises(IllegalMove) as turn:
        game.play(current, HUMAN, 0)
    finished = play_all(HUMAN, [0, 3, 1, 4, 2])
    with pytest.raises(IllegalMove) as over:
        game.play(finished, COMPANION, 8)
    with pytest.raises(IllegalMove) as computer_turn:
        game.choose_move(current, HUMAN, "hard", "balanced", Random(1))
    assert (taken.value.code, turn.value.code, over.value.code, computer_turn.value.code) == (
        "cell_taken", "not_your_turn", "game_over", "not_your_turn")
    assert current == snapshot


@pytest.mark.parametrize("bad", [
    None, [], {}, {"schema": 2, "board": ".........", "first": 0},
    {"schema": 1, "board": "........", "first": 0},
    {"schema": 1, "board": "....A....", "first": 0},
    {"schema": 1, "board": ".........", "first": 2},
    {"schema": 1, "board": ".........", "first": True},
    {"schema": 1, "board": "OO.......", "first": 0},          # O ahead of X
    {"schema": 1, "board": "XXX......", "first": 0},          # X two marks ahead
    {"schema": 1, "board": "XXXOOO...", "first": 0},          # both players have a line
    {"schema": 1, "board": "XXXOO.O..", "first": 0},          # X won but O moved afterwards
    {"schema": 1, "board": "OOOXX.X.X", "first": 0},          # O won but X moved afterwards
])
def test_unreachable_or_corrupt_states_are_refused(bad):
    with pytest.raises(IllegalMove) as error:
        game.validate_state(bad)
    assert error.value.code == "invalid_state"
    with pytest.raises(IllegalMove):
        game.play(bad, HUMAN, 0)


def test_move_facts_describe_only_what_happened():
    first = game.play(game.new_state(HUMAN), HUMAN, 4)
    assert first.facts == {"opening", "first_move"}
    assert game.play(first.state, COMPANION, 0).facts == {"first_move"}
    # O blocks X's 0-4-8 line.
    threat = game.play(play_all(HUMAN, [4, 1]), HUMAN, 0)
    assert threat.facts == {"threat"}
    blocked = game.play(threat.state, COMPANION, 8)
    assert "blocked" in blocked.facts
    # X sets up two lines at once.
    fork = game.play(state("XO..X...O"), HUMAN, 6)
    assert {"threat", "fork"} <= fork.facts
    won = game.play(fork.state, COMPANION, 3)
    assert "blocked" in won.facts and "win" not in won.facts
    final = game.play(won.state, HUMAN, 2)
    assert "win" in final.facts and "threat" not in final.facts


def test_play_never_mutates_its_input():
    current = play_all(COMPANION, [0, 4])
    snapshot = copy.deepcopy(current)
    game.play(current, game.seat_to_move(current), 8)
    game.choose_move(current, game.seat_to_move(current), "hard", "attacking", Random(3))
    assert current == snapshot
    assert game.view(current) == {"board": ["X", None, None, None, "O", None, None, None, None]}


# --- Minimax --------------------------------------------------------------------

def test_minimax_takes_an_immediate_win_over_a_slower_one():
    board = "X.X.O.O.."  # X to move: 1 wins now; 8 only sets up a fork.
    scores = scored_moves(board, "X")
    assert best_moves(board, "X") == (5, [1])
    assert 0 < scores[8] < scores[1]


def test_minimax_blocks_an_immediate_loss():
    board = "XX..O...."  # O to move must block 2.
    assert best_moves(board, "O")[1] == [2]


def test_minimax_creates_forks():
    board = "XO..X...O"
    fork_moves = {cell for cell in empty_cells(board) if "fork" in game.play(state(board), HUMAN, cell).facts}
    score, optimal = best_moves(board, "X")
    assert score > 0 and set(optimal) == fork_moves == {3, 6}


def test_minimax_avoids_the_opposite_corner_trap():
    # X in two opposite corners, O in the centre: a corner reply lets X fork.
    score, optimal = best_moves("X...O...X", "O")
    assert score == 0 and optimal == [1, 3, 5, 7]


def test_optimal_opening_responses():
    assert best_moves("X........", "O") == (0, [4])            # corner opening: take the centre
    assert best_moves("....X....", "O") == (0, [0, 2, 6, 8])   # centre opening: take a corner
    assert best_moves(".........", "X") == (0, list(range(9))) # every opening draws with perfect play


def test_scores_are_depth_aware_for_wins_and_losses():
    assert minimax("XXXOO....", "X") == 10 - 5
    assert minimax("XXXOO....", "O") == 5 - 10
    assert minimax("XOXXOOOXX", "X") == 0
    # The side to move in a lost position picks the move that loses latest.
    lost = next(board for board in sorted(reachable_states())
                if not line_winner(board) and "." in board
                and (scores := scored_moves(board, to_move(board))) and max(scores.values()) < 0
                and len(set(scores.values())) > 1)
    scores = scored_moves(lost, to_move(lost))
    assert pick_move(lost, to_move(lost), LEVELS["hard"], "balanced", Random(0)) in [
        cell for cell, value in scores.items() if value == max(scores.values())]


def test_equal_optimal_moves_vary_and_follow_the_style():
    openings = {style: [pick_move(".........", "X", LEVELS["hard"], style, Random(seed)) for seed in range(60)]
                for style in STYLES}
    assert len(set(openings["balanced"])) > 3
    assert sum(cell in (0, 2, 6, 8) for cell in openings["corners"]) > 35
    assert openings["centre"].count(4) > 18
    assert sum(cell in (1, 3, 5, 7) for cell in openings["edges"]) > 20
    # The same seed gives the same choice, so games can be reproduced in tests.
    assert pick_move(".........", "X", LEVELS["hard"], "corners", Random(7)) == pick_move(
        ".........", "X", LEVELS["hard"], "corners", Random(7))


def test_hard_always_chooses_an_optimal_move_in_every_reachable_position():
    for board in reachable_states():
        if line_winner(board) or "." not in board:
            continue
        me = to_move(board)
        _, optimal = best_moves(board, me)
        for style in STYLES:
            for seed in (0, 1):
                assert pick_move(board, me, LEVELS["hard"], style, Random(seed)) in optimal


@pytest.mark.parametrize("companion_first", [True, False])
def test_hard_cannot_lose_against_any_sequence_of_human_moves(companion_first):
    """Explores every human move at every turn and every move Hard might choose."""
    results = {"companion": 0, "draw": 0}

    def explore(current):
        result = game.outcome(current)
        if result.finished:
            assert result.winner != HUMAN, current["board"]
            results["companion" if result.winner == COMPANION else "draw"] += 1
            return
        seat = game.seat_to_move(current)
        if seat == HUMAN:
            cells = game.legal_moves(current)
        else:
            cells = best_moves(current["board"], game.marker(current, COMPANION))[1]
        for cell in cells:
            explore(game.play(current, seat, cell).state)

    explore(game.new_state(COMPANION if companion_first else HUMAN))
    assert results["draw"] > 0 and results["companion"] > 0


def test_minimax_never_changes_the_board_it_searches():
    board = "X...O...."
    best_moves(board, "X")
    minimax.cache_clear()
    best_moves(board, "X")
    assert board == "X...O...."


# --- Difficulty levels ----------------------------------------------------------

def test_every_level_and_style_always_returns_a_legal_move():
    boards = [board for board in sorted(reachable_states()) if not line_winner(board) and "." in board]
    rng = Random(11)
    for board in rng.sample(boards, 300):
        me = to_move(board)
        current = state(board)
        seat = game.seat_to_move(current)
        for level in LEVELS:
            for style in STYLES:
                assert game.choose_move(current, seat, level, style, rng) in empty_cells(board)
                assert game.marker(current, seat) == me


def test_unknown_level_is_rejected():
    with pytest.raises(IllegalMove) as error:
        game.choose_move(game.new_state(COMPANION), COMPANION, "impossible", "balanced", Random(0))
    assert error.value.code == "invalid_level"


def test_beginner_plays_randomly_and_can_miss_a_win():
    board = "XX..O.O.."  # X can win at 2.
    picks = {pick_move(board, "X", LEVELS["beginner"], "corners", Random(seed)) for seed in range(40)}
    assert 2 in picks and len(picks) > 2


def test_easy_takes_wins_sometimes_blocks_and_prefers_useful_squares():
    assert {pick_move("XX..O.O..", "X", LEVELS["easy"], "balanced", Random(seed)) for seed in range(30)} == {2}
    blocks = [pick_move("XX..O....", "O", LEVELS["easy"], "balanced", Random(seed)) for seed in range(60)]
    assert 0 < blocks.count(2) < 60
    openings = [pick_move(".........", "X", LEVELS["easy"], "balanced", Random(seed)) for seed in range(300)]
    assert openings.count(4) > openings.count(1)


def test_medium_mistakes_are_configurable():
    board = "XX..O...."  # O must block 2.
    never = replace(LEVELS["medium"], mistake_chance=0)
    always = replace(LEVELS["medium"], mistake_chance=1)
    assert {pick_move(board, "O", never, "balanced", Random(seed)) for seed in range(20)} == {2}
    assert 2 not in {pick_move(board, "O", always, "balanced", Random(seed)) for seed in range(20)}
    # With nothing worse available, even a mistake is optimal.
    assert pick_move("XOXXOOO.X", "X", always, "balanced", Random(0)) == 7
    assert 0 < LEVELS["medium"].mistake_chance < 1 and LEVELS["hard"].mistake_chance == 0


def test_medium_is_beatable_and_hard_is_not():
    human_wins = {"medium": 0, "hard": 0}
    for level in human_wins:
        for seed in range(200):
            rng = Random(seed)
            current = game.new_state(HUMAN)
            while not game.outcome(current).finished:
                seat = game.seat_to_move(current)
                if seat == HUMAN:
                    # A sharp human: perfect play, with the companion's tie-breaks randomised.
                    cell = pick_move(current["board"], game.marker(current, HUMAN), LEVELS["hard"], "balanced", rng)
                else:
                    cell = game.choose_move(current, COMPANION, level, "balanced", rng)
                current = game.play(current, seat, cell).state
            human_wins[level] += game.outcome(current).winner == HUMAN
    assert human_wins["hard"] == 0
    assert human_wins["medium"] > 20
