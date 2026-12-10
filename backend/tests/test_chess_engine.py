"""Chess rules, checked against published positions: legal moves, special moves, endings and saved games."""
import io
import json
from datetime import date
from pathlib import Path

import chess
import chess.pgn
import pytest

from app.games import GAMES
from app.games.base import IllegalMove, is_stepwise, is_thinking
from app.games.chess import rules
from app.games.chess.engine import ClaimDraw, Move, OfferDraw, Resign

game = GAMES["chess"]
USER, COMPANION = 0, 1
SHUFFLE = ("g1f3", "g8f6", "f3g1", "f6g8")


def start(fen=chess.STARTING_FEN, white=USER):
    return rules.new_state(white, fen)


def play(state, *moves):
    """Make moves for whoever's turn it is."""
    for uci in moves:
        state = game.play(state, game.seat_to_move(state), Move(uci)).state
    return state


def last(state, uci):
    return game.play(state, game.seat_to_move(state), Move(uci))


def destinations(state, square):
    return {move["to"] for move in game.legal_moves(state) if move["from"] == square}


def refusal(call, *args):
    with pytest.raises(IllegalMove) as error:
        call(*args)
    return error.value.code


# --- Legal moves ------------------------------------------------------------------

def perft(state, depth):
    """How many games of `depth` half-moves there are from here, counted through the game's own rules."""
    if depth == 0:
        return 1
    return sum(perft(play(state, move["uci"]), depth - 1) for move in game.legal_moves(state))


@pytest.mark.parametrize("fen, counts", [
    # Standard positions and their published counts: https://www.chessprogramming.org/Perft_Results
    (chess.STARTING_FEN, (20, 400)),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", (48, 2039)),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", (14, 191)),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", (6, 264)),
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", (44, 1486)),
])
def test_legal_moves_match_published_counts(fen, counts):
    state = start(fen)
    assert tuple(perft(state, depth) for depth in (1, 2)) == counts


@pytest.mark.parametrize("fen, depth, count", [
    (chess.STARTING_FEN, 4, 197281),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", 3, 97862),
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", 4, 43238),
])
def test_the_rules_library_agrees_further_down(fen, depth, count):
    def walk(board, left):
        if left == 1:
            return board.legal_moves.count()
        total = 0
        for move in board.legal_moves:
            board.push(move)
            total += walk(board, left - 1)
            board.pop()
        return total
    assert walk(chess.Board(fen), depth) == count


@pytest.mark.parametrize("fen, square, expected", [
    ("4k3/p7/8/8/3N4/8/8/4K3 w - - 0 1", "d4", "b3 b5 c2 c6 e2 e6 f3 f5"),
    ("4k3/7p/8/8/3B4/8/8/4K3 w - - 0 1", "d4", "a1 b2 c3 e5 f6 g7 h8 a7 b6 c5 e3 f2 g1"),
    ("4k3/8/8/8/3R4/8/8/4K3 w - - 0 1", "d4", "d1 d2 d3 d5 d6 d7 d8 a4 b4 c4 e4 f4 g4 h4"),
    ("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1", "e2", "e3 e4"),
    ("4k3/8/8/8/8/3p1p2/4P3/4K3 w - - 0 1", "e2", "e3 e4 d3 f3"),
    ("4k3/8/8/8/8/4p3/4P3/4K3 w - - 0 1", "e2", ""),                # blocked
    ("4k3/7p/8/8/8/8/8/K7 w - - 0 1", "a1", "a2 b1 b2"),
    ("4r1k1/8/8/8/8/8/4B3/4K3 w - - 0 1", "e2", ""),                # pinned to the king
    ("4r1k1/8/8/8/8/8/4R3/4K3 w - - 0 1", "e2", "e3 e4 e5 e6 e7 e8"),  # pinned, but free to move along the pin
    ("4k3/8/8/8/8/8/3r4/3K4 w - - 0 1", "d1", "c1 e1 d2"),          # the rook isn't protected
    ("4k3/8/8/8/4n3/8/3r4/3K4 w - - 0 1", "d1", "c1 e1"),           # and now it is
])
def test_where_pieces_may_go(fen, square, expected):
    assert destinations(start(fen), square) == set(expected.split())


def test_only_the_king_may_move_out_of_double_check():
    state = start("4k3/8/8/8/8/5n2/4r3/R3K2Q w - - 0 1")
    # Both the rook and the knight give check, and the queen could take the knight.
    assert {move["from"] for move in game.legal_moves(state)} == {"e1"}


def test_a_single_check_may_be_blocked_captured_or_escaped():
    state = start("4r1k1/8/8/7B/8/3N4/8/4K3 w - - 0 1")
    moves = {move["uci"] for move in game.legal_moves(state)}
    assert {"d3e5", "h5e8", "h5e2", "e1d1"} <= moves and "d3b4" not in moves


def test_kings_can_never_be_taken():
    board = chess.Board("4k3/8/8/8/8/8/8/4R1K1 w - - 0 1")
    assert not board.is_valid()       # the side not to move is in check, so no game gets here
    assert refusal(start, board.fen()) == "invalid_state"


def test_the_position_before_the_move_is_not_changed():
    state = start()
    before = {**state, "moves": list(state["moves"])}
    play(state, "e2e4", "e7e5")
    assert state == before


# --- Special moves ----------------------------------------------------------------

@pytest.mark.parametrize("white, uci, rook, squares", [
    (True, "e1g1", {"from": "h1", "to": "f1"}, "R4RK1"),
    (True, "e1c1", {"from": "a1", "to": "d1"}, "2KR3R"),
    (False, "e8g8", {"from": "h8", "to": "f8"}, "r4rk1"),
    (False, "e8c8", {"from": "a8", "to": "d8"}, "2kr3r"),
])
def test_castling_moves_both_pieces(white, uci, rook, squares):
    played = last(start(f"r3k2r/8/8/8/8/8/8/R3K2R {'w' if white else 'b'} KQkq - 0 1"), uci)
    assert played.event["castle"] == rook and "castled" in played.facts
    ranks = played.state["fen"].split()[0].split("/")
    assert (ranks[-1] if white else ranks[0]) == squares
    assert played.event["san"].startswith("O-O")


@pytest.mark.parametrize("fen, allowed", [
    ("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", {"c1", "g1"}),
    ("4k3/8/8/8/8/8/8/R3K2R w - - 0 1", set()),                # the right was lost
    ("4k3/8/8/8/8/8/8/R3K1NR w KQ - 0 1", {"c1"}),             # a piece between
    ("4kr2/8/8/8/8/8/8/R3K2R w KQ - 0 1", {"c1"}),             # through an attacked square
    ("4k1r1/8/8/8/8/8/8/R3K2R w KQ - 0 1", {"c1"}),            # into check
    ("3rk3/8/8/8/8/8/8/R3K2R w KQ - 0 1", {"g1"}),
    ("1r2k3/8/8/8/8/8/8/R3K2R w KQ - 0 1", {"c1", "g1"}),      # only the rook passes b1, which is fine
    ("4r1k1/8/8/8/8/8/8/R3K2R w KQ - 0 1", set()),              # out of check
])
def test_when_castling_is_allowed(fen, allowed):
    castles = {move["to"] for move in game.legal_moves(start(fen)) if "castle" in move}
    assert castles == allowed


def test_moving_the_king_or_a_rook_loses_the_right_to_castle():
    fen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
    for away, back, lost in (("e1e2", "e2e1", {"c1", "g1"}), ("h1h2", "h2h1", {"g1"}), ("a1b1", "b1a1", {"c1"})):
        state = play(start(fen), away, "a8b8", back, "b8a8")
        assert not {move["to"] for move in game.legal_moves(state) if "castle" in move} & lost


def test_castling_written_as_king_takes_rook_is_refused():
    assert refusal(last, start("4k3/8/8/8/8/8/8/R3K2R w KQ - 0 1"), "e1h1") == "illegal_move"


def test_en_passant_takes_the_pawn_that_passed():
    state = play(start(), "e2e4", "a7a6", "e4e5", "d7d5")
    move = next(move for move in game.legal_moves(state) if move["uci"] == "e5d6")
    assert move["captured"] == {"piece": "pawn", "square": "d5"}
    after = play(state, "e5d6")
    assert chess.Board(after["fen"]).piece_at(chess.D5) is None
    assert after["captured"] == {"white": ["pawn"], "black": []}


def test_en_passant_lasts_one_move():
    state = play(start(), "e2e4", "a7a6", "e4e5", "d7d5", "h2h3", "h7h6")
    assert "d6" not in destinations(state, "e5")


def test_en_passant_that_would_expose_the_king_is_refused():
    # Taking removes both pawns from the rank, opening it to the rook.
    state = start("8/8/8/8/k2Pp2Q/8/8/3K4 b - d3 0 1")
    assert "d3" not in destinations(state, "e4")


@pytest.mark.parametrize("letter, piece", [("q", "queen"), ("r", "rook"), ("b", "bishop"), ("n", "knight")])
def test_a_pawn_can_become_any_piece(letter, piece):
    state = start("7k/P7/8/8/8/8/8/K7 w - - 0 1")
    played = last(state, f"a7a8{letter}")
    assert played.event["promotion"] == piece and "promoted" in played.facts
    assert chess.Board(played.state["fen"]).piece_at(chess.A8).symbol() == letter.upper()


def test_a_promotion_needs_a_choice_and_a_sensible_one():
    state = start("7k/P7/8/8/8/8/8/K7 w - - 0 1")
    assert refusal(last, state, "a7a8") == "promotion_needed"
    assert refusal(game.parse_move, {"uci": "a7a8k"}) == "invalid_move"
    assert refusal(last, start(), "e2e4q") == "illegal_move"


def test_promoting_with_a_capture():
    played = last(start("1r5k/P7/8/8/8/8/8/K7 w - - 0 1"), "a7b8n")
    assert played.event["captured"] == {"piece": "rook", "square": "b8"} and played.event["promotion"] == "knight"
    assert {"captured", "promoted"} <= played.facts


# --- Endings ----------------------------------------------------------------------

@pytest.mark.parametrize("moves, winner", [
    (("f2f3", "e7e5", "g2g4", "d8h4"), COMPANION),                                        # Fool's mate
    (("e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f7"), USER),                     # Scholar's mate
])
def test_checkmate_ends_the_game(moves, winner):
    state = play(start(), *moves[:-1])
    played = last(state, moves[-1])
    assert played.state["result"] == {"reason": "checkmate", "winner": winner}
    assert {"mate", "check"} <= played.facts and played.event["san"].endswith("#")
    assert played.event["result"] == "checkmate"
    assert game.outcome(played.state).winner == winner
    assert game.seat_to_move(played.state) is None and game.legal_moves(played.state) == []
    assert refusal(game.play, played.state, USER, Move("a2a3")) == "game_over"


@pytest.mark.parametrize("fen, move, reason", [
    ("7k/5Q2/8/8/8/8/8/K7 w - - 0 1", "f7g6", "stalemate"),
    ("7k/8/8/8/8/8/6p1/K5B1 w - - 0 1", "g1h2", None),
    ("7k/8/8/8/8/8/1p6/K7 w - - 0 1", "a1b2", "insufficient_material"),                   # bare kings
    ("7k/8/8/8/8/8/1p6/K1B5 w - - 0 1", "c1b2", "insufficient_material"),                 # king and bishop
    ("7k/8/8/8/8/8/1p6/K2N4 w - - 0 1", "d1b2", "insufficient_material"),                 # king and knight
    ("5b1k/8/8/8/8/8/1p6/K1B5 w - - 0 1", "c1b2", "insufficient_material"),               # same-coloured bishops
    ("6bk/8/8/8/8/8/1p6/K1B5 w - - 0 1", "c1b2", None),                                   # opposite colours
    ("6nk/8/8/8/8/8/1p6/K1B5 w - - 0 1", "c1b2", None),
])
def test_positions_that_are_drawn_by_themselves(fen, move, reason):
    result = play(start(fen), move)["result"]
    assert result == (reason and {"reason": reason, "winner": None})


def test_checkmate_comes_before_the_seventy_five_move_rule():
    state = play(start("7k/8/6K1/8/8/8/8/R7 w - - 149 120"), "a1a8")
    assert state["result"] == {"reason": "checkmate", "winner": USER}


def test_seventy_five_moves_without_progress_end_the_game():
    state = start("7k/8/8/8/8/8/8/R3K3 w - - 148 120")
    state = play(state, "e1d1")
    assert state["result"] is None
    assert play(state, "h8g8")["result"] == {"reason": "seventyfive_moves", "winner": None}


def test_fifty_moves_must_be_claimed():
    state = start("7k/8/8/8/8/8/8/R3K3 w - - 99 100")
    assert state["claim"] is None
    # The move that would complete the fifty is marked, so it can be announced with a claim.
    marked = {move["uci"]: move.get("claim") for move in game.legal_moves(state)}
    assert set(marked.values()) == {"fifty_moves"}
    after = play(state, "e1d1")
    assert after["result"] is None and after["claim"] == "fifty_moves"
    assert play(after, "h8g8")["result"] is None         # and it lapses if nobody claims
    claimed = game.play(after, COMPANION, ClaimDraw()).state
    assert claimed["result"] == {"reason": "fifty_moves", "winner": None}
    announced = game.play(state, USER, ClaimDraw("e1d1"))
    assert announced.state["result"] == {"reason": "fifty_moves", "winner": None}
    assert announced.state["moves"] == [] and announced.event == {"type": "claim_draw", "reason": "fifty_moves",
                                                                  "uci": "e1d1"}


def test_a_capture_or_pawn_move_restarts_the_count():
    state = start("7k/8/8/8/8/8/P7/R3K3 w - - 99 100")
    claims = {move["uci"]: move.get("claim") for move in game.legal_moves(state)}
    assert claims["a2a3"] is None and claims["e1d1"] == "fifty_moves"
    assert refusal(game.play, state, USER, ClaimDraw("a2a3")) == "no_draw_to_claim"


def test_threefold_repetition_is_claimed_and_fivefold_is_automatic():
    state = play(start(), *SHUFFLE)
    assert state["claim"] is None
    nearly = play(state, *SHUFFLE[:3])
    assert next(move["claim"] for move in game.legal_moves(nearly) if move["uci"] == "f6g8") == "threefold_repetition"
    assert game.play(nearly, COMPANION, ClaimDraw("f6g8")).state["result"]["reason"] == "threefold_repetition"
    third = play(nearly, "f6g8")
    assert third["claim"] == "threefold_repetition" and third["result"] is None
    assert game.play(third, USER, ClaimDraw()).state["result"] == {"reason": "threefold_repetition", "winner": None}
    fifth = play(third, *SHUFFLE, *SHUFFLE)
    assert fifth["result"] == {"reason": "fivefold_repetition", "winner": None}


def test_a_position_without_the_same_castling_rights_is_not_a_repetition():
    state = start("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    state = play(state, "a1b1", "a8b8", "b1a1", "b8a8", "a1b1", "a8b8", "b1a1", "b8a8")
    assert state["claim"] is None          # the first time, both sides could still castle long


def test_nobody_can_claim_what_is_not_there():
    assert refusal(game.play, start(), USER, ClaimDraw()) == "no_draw_to_claim"
    assert refusal(game.play, start(), USER, ClaimDraw("e2e4")) == "no_draw_to_claim"
    assert refusal(game.play, start(), USER, ClaimDraw("e2e5")) == "illegal_move"
    assert refusal(game.play, start(), COMPANION, ClaimDraw()) == "not_your_turn"


def test_resigning_loses_on_either_turn():
    for state in (start(), play(start(), "e2e4")):
        played = game.play(state, USER, Resign())
        assert played.state["result"] == {"reason": "resignation", "winner": COMPANION}
        assert played.event == {"type": "resign"} and game.outcome(played.state).winner == COMPANION
        assert refusal(game.play, played.state, USER, Resign()) == "game_over"


def opened(agrees, ply=20):
    """A game `ply` half-moves old in which the companion has said what it thinks."""
    board, state = chess.Board(), start()
    while len(state["moves"]) < ply:
        # A quiet shuffle that never repeats three times.
        uci = min(move.uci() for move in board.legal_moves if board.piece_type_at(move.from_square) == chess.PAWN
                  and not board.is_capture(move))
        board.push_uci(uci)
        state = play(state, uci)
    return {**state, "analysis": {"ply": ply - 1, "score": 0, "agrees": agrees}}


def test_a_draw_offer_is_answered_by_how_the_companion_sees_the_game():
    agreed = game.play(opened(True), USER, OfferDraw())
    assert agreed.state["result"] == {"reason": "draw_agreement", "winner": None}
    assert agreed.event == {"type": "offer_draw", "accepted": True}
    refused = game.play(opened(False), USER, OfferDraw())
    assert refused.state["result"] is None and refused.event["accepted"] is False
    assert "draw_refused" in refused.facts and game.seat_to_move(refused.state) == USER
    assert not game.view(refused.state)["draw_offer"]
    assert refusal(game.play, refused.state, USER, OfferDraw()) == "draw_offer_too_soon"


def test_a_draw_is_not_agreed_early_or_on_old_news():
    assert game.play(opened(True, ply=18), USER, OfferDraw()).state["result"] is None
    stale = {**opened(True), "analysis": {"ply": 10, "score": 0, "agrees": True}}
    assert game.play(stale, USER, OfferDraw()).state["result"] is None
    unknown = {**opened(True), "analysis": None}
    assert game.play(unknown, USER, OfferDraw()).state["result"] is None
    assert refusal(game.play, start(), USER, OfferDraw()) == "draw_offer_too_soon"
    assert refusal(game.play, play(opened(True), "g1h3"), USER, OfferDraw()) == "not_your_turn"


# --- Turns, colours and bad input -------------------------------------------------

def test_white_moves_first_whoever_has_it():
    for white in (USER, COMPANION):
        state = start(white=white)
        assert game.seat_to_move(state) == white
        assert game.marker(state, white) == "white" and game.marker(state, 1 - white) == "black"
        assert game.seat_to_move(play(state, "e2e4")) == 1 - white


@pytest.mark.parametrize("uci, code", [("e2e5", "illegal_move"), ("e7e5", "illegal_move"), ("e1e2", "illegal_move"),
                                       ("d1d5", "illegal_move"), ("e4e5", "illegal_move")])
def test_illegal_moves_are_refused(uci, code):
    assert refusal(game.play, start(), USER, Move(uci)) == code


def test_playing_out_of_turn_is_refused():
    assert refusal(game.play, start(), COMPANION, Move("e7e5")) == "not_your_turn"


@pytest.mark.parametrize("action", [{}, {"uci": "e2"}, {"uci": "0000"}, {"uci": "e2e4e5"}, {"uci": 5}, {"uci": "E2E4"},
                                    {"type": "roll"}, {"cell": 3}, None, {"uci": "e2e4\nquit"},
                                    {"type": "claim_draw", "uci": "quit"}])
def test_unreadable_moves_are_refused(action):
    assert refusal(game.parse_move, action) == "invalid_move"


def test_actions_become_moves():
    assert game.parse_move({"uci": "e2e4"}) == Move("e2e4")
    assert game.parse_move({"type": "resign"}) == Resign()
    assert game.parse_move({"type": "offer_draw"}) == OfferDraw()
    assert game.parse_move({"type": "claim_draw", "uci": None}) == ClaimDraw()


# --- Saved games ------------------------------------------------------------------

def test_a_saved_game_is_checked_against_its_moves():
    state = play(start(), "e2e4", "e7e5", "g1f3")
    assert game.validate_state(state) is state
    for change in ({"fen": chess.STARTING_FEN}, {"moves": ["e2e4", "e7e5"]}, {"moves": ["e2e4", "e7e5", "e1e8"]},
                   {"moves": ["e2e4", "e7e5", "0000"]}, {"moves": None}, {"schema": 2}, {"rules": 9}, {"first": 2},
                   {"first": True}, {"initial_fen": "not a position"}, {"san": []}):
        assert refusal(game.validate_state, {**state, **change}) == "invalid_state", change
    mate = play(start(), "f2f3", "e7e5", "g2g4", "d8h4")
    assert refusal(game.validate_state, {**mate, "result": None}) == "invalid_state"
    assert refusal(game.validate_state, {**mate, "result": {"reason": "checkmate", "winner": USER}}) == "invalid_state"
    assert refusal(game.validate_state, "nonsense") == "invalid_state"


def test_a_resigned_game_is_still_valid():
    state = game.play(play(start(), "e2e4"), USER, Resign()).state
    assert game.validate_state(state) is state


def test_what_the_client_sees():
    state = {**play(start(), "e2e4", "d7d5", "e4d5"), "analysis": {"ply": 1, "score": -700, "agrees": True}}
    view = game.view(state)
    assert view == {"fen": state["fen"], "turn": "black", "check": False, "san": ["e4", "d5", "exd5"],
                    "captured": {"white": ["pawn"], "black": []}, "result": None, "claim": None, "draw_offer": True}
    assert game.preview(state) == {"fen": state["fen"]}
    # The engine's opinion would be a hint, so it stays on the server.
    assert "700" not in str(view)


def test_a_move_is_described_for_the_board():
    played = last(play(start(), "e2e4", "d7d5"), "e4d5")
    assert played.event == {"type": "move", "uci": "e4d5", "san": "exd5", "from": "e4", "to": "d5", "piece": "pawn",
                            "captured": {"piece": "pawn", "square": "d5"}}
    check = last(play(start(), "e2e4", "f7f6", "d2d4", "g7g5"), "d1h5")
    assert check.event["result"] == "checkmate"
    assert last(play(start(), "e2e4", "d7d5"), "f1b5").event["check"] is True
    with_pace = game.play(start(), USER, Move("e2e4", "simple"))
    assert with_pace.event["pace"] == "simple"


def test_the_position_in_words():
    state = play(start(), "e2e4", "f7f6", "d1h5")
    text = game.describe(state)
    assert "White has king e1; queen h5;" in text and "Black to move, in check" in text
    assert "better" not in text and "even" not in text        # nobody has judged it yet
    judged = {**state, "analysis": {"ply": 2, "score": 300, "agrees": False}}       # White's look, one move ago
    assert "White is clearly better" in game.describe(judged)
    assert "Black is clearly better" in game.describe({**judged, "analysis": {"ply": 1, "score": 300, "agrees": False}})
    assert "about even" in game.describe({**judged, "analysis": {"ply": 2, "score": -20, "agrees": True}})
    resigned = game.play(state, USER, Resign()).state
    assert "The game ended by resignation" in game.describe(resigned)
    assert game.describe_event(last(state, "g7g6").event) == "played g6"
    assert game.describe_event({"type": "offer_draw", "accepted": False}) == "offered a draw, which was declined"


def test_pgn_replays_to_the_same_position():
    state = play(start(white=COMPANION), "e2e4", "e7e5", "d1h5", "b8c6", "f1c4", "g8f6", "h5f7")
    text = game.pgn(state, {USER: 'As"ha\n', COMPANION: "Aarav"}, date(2026, 12, 11))
    assert '[White "Aarav"]' in text and "[Black \"As'ha\"]" in text and '[Date "2026.12.11"]' in text
    assert '[Result "1-0"]' in text and "4. Qxf7# 1-0" in text and '[Termination "checkmate"]' in text
    read = chess.pgn.read_game(io.StringIO(text))
    assert read.end().board().fen() == state["fen"] and not read.errors
    assert game.pgn(start(), {0: "A", 1: "B"}, date(2026, 1, 1)).endswith("*")


def test_the_registry_exposes_chess():
    assert list(game.levels) == ["easy", "medium", "hard", "expert"] and game.player_counts == (2,)
    assert is_thinking(game) and not is_stepwise(game)
    assert not any(is_thinking(GAMES[key]) for key in ("tic-tac-toe", "ludo"))


def test_the_games_the_browser_tests_use_still_follow_the_rules():
    """frontend/tests/chessGames.json stands in for this engine there."""
    scripts = json.loads((Path(__file__).parents[2] / "frontend" / "tests" / "chessGames.json").read_text())
    assert len(scripts) == 4
    for script in scripts.values():
        state = rules.new_state(0, script["fen"])
        for ply in script["plies"]:
            if action := ply["action"]:
                played = game.play(state, game.seat_to_move(state), Move(action["uci"], action.get("pace")))
                assert played.event == action
                state = played.state
            assert game.view(state) == ply["position"]
            legal = game.legal_moves(state)
            assert all(move in legal for move in ply["legal_moves"])
