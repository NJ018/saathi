"""Chess positions, moves and results.

python-chess supplies legal moves, check, repetition and the automatic endings.
This module keeps its board in a plain dictionary the match service can store:

  schema, rules   versions of this layout and of the rules below
  first           the seat playing White, who moves first
  initial_fen     where the game began; always the normal starting position in real matches
  moves           every move in UCI form. Repetition depends on these, so a FEN alone isn't enough
  fen, san        the current position and the moves in notation, both worked out from `moves`
  captured        the pieces each colour has taken, in order
  claim           the draw the side to move may claim right now, or None
  result          {"reason", "winner"} once the game is over, where winner is a seat or None
  refused_at      how many moves had been played when a draw offer was last declined
  analysis        the companion's last look at the position (app.games.chess.strategies). Never sent to the client

Facts emitted by `play`, used for companion reactions: opening, first_move, captured,
check, castled, promoted, mate, draw, resigned, draw_refused.

Where this differs from FIDE's laws is listed in docs/CHESS.md.
"""
import re

import chess

from app.games.base import IllegalMove, Played

SCHEMA, RULES = 1, 1
UCI_PATTERN = r"^[a-h][1-8][a-h][1-8][qrbn]?$"
DRAW_OFFER_FROM = 20      # half-moves played before a companion will agree to a draw
DRAW_OFFER_GAP = 10       # half-moves between two offers
OPINION_LASTS = 5         # half-moves before the companion's last look is too old to answer an offer with
PIECE_VALUES = {"pawn": 1, "knight": 3, "bishop": 3, "rook": 5, "queen": 9, "king": 0}
COLOURS = {chess.WHITE: "white", chess.BLACK: "black"}
UNREADABLE = "This saved game can't be read."


def is_uci(text: object) -> bool:
    return isinstance(text, str) and bool(re.fullmatch(UCI_PATTERN, text))


def new_state(white_seat: int, fen: str = chess.STARTING_FEN) -> dict:
    if white_seat not in (0, 1) or isinstance(white_seat, bool):
        raise IllegalMove("invalid_state", "Chess has two seats.")
    board = start_from(fen)
    return {"schema": SCHEMA, "rules": RULES, "first": white_seat, "initial_fen": board.fen(), "fen": board.fen(),
            "moves": [], "san": [], "captured": {"white": [], "black": []}, "claim": None,
            "result": result_of(board, white_seat), "refused_at": None, "analysis": None}


def start_from(fen: str) -> chess.Board:
    try:
        board = chess.Board(fen)
    except (TypeError, ValueError, AttributeError):
        raise IllegalMove("invalid_state", UNREADABLE) from None
    if not board.is_valid():
        raise IllegalMove("invalid_state", "That position can't happen in a game.")
    return board


def replay(state: dict) -> chess.Board:
    """The board with its whole history, rebuilt from the moves and checked against what was saved."""
    if not isinstance(state, dict) or state.get("schema") != SCHEMA or state.get("rules") != RULES:
        raise IllegalMove("invalid_state", UNREADABLE)
    if state.get("first") not in (0, 1) or isinstance(state["first"], bool) or not isinstance(state.get("moves"), list):
        raise IllegalMove("invalid_state", UNREADABLE)
    board = start_from(state.get("initial_fen"))
    for uci in state["moves"]:
        if result_of(board, 0):
            raise IllegalMove("invalid_state", "This game goes on after it ended.")
        try:
            # parse_uci also takes null moves and castling written as king takes rook.
            move = board.parse_uci(uci) if is_uci(uci) else None
        except ValueError:
            move = None
        if move is None or move.uci() != uci:
            raise IllegalMove("invalid_state", "This game has a move that isn't legal.")
        board.push(move)
    ended, saved = result_of(board, state["first"]), state.get("result")
    if state.get("fen") != board.fen() or len(state.get("san", ())) != len(board.move_stack) or (ended and saved != ended):
        raise IllegalMove("invalid_state", "This saved game doesn't match its moves.")
    return board


def seat_of(colour: chess.Color, white_seat: int) -> int:
    return white_seat if colour == chess.WHITE else 1 - white_seat


def colour_of(seat: int, white_seat: int) -> chess.Color:
    return chess.WHITE if seat == white_seat else chess.BLACK


def result_of(board: chess.Board, white_seat: int) -> dict | None:
    """How the position ends the game by itself, if it does. Checkmate comes before any draw."""
    ended = board.outcome()
    if ended is None:
        return None
    winner = None if ended.winner is None else seat_of(ended.winner, white_seat)
    return {"reason": ended.termination.name.lower(), "winner": winner}


def claim_now(board: chess.Board) -> str | None:
    """The draw the side to move may claim in this position."""
    if board.is_repetition(3):
        return "threefold_repetition"
    return "fifty_moves" if board.is_fifty_moves() else None


def claim_with(board: chess.Board, move: chess.Move) -> str | None:
    """The draw the side to move may claim by announcing this move."""
    if board.halfmove_clock < 7 or board.is_zeroing(move):
        return None      # too soon for a third repetition, and captures and pawn moves reset both counts
    board.push(move)
    found = claim_now(board)
    board.pop()
    return found


def captured_square(board: chess.Board, move: chess.Move) -> int | None:
    if board.is_en_passant(move):
        return chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
    return move.to_square if board.is_capture(move) else None


def describe(board: chess.Board, move: chess.Move) -> dict:
    """What a legal move does, for the board on screen and the saved record."""
    made = {"uci": move.uci(), "san": board.san(move), "from": chess.square_name(move.from_square),
            "to": chess.square_name(move.to_square), "piece": chess.piece_name(board.piece_type_at(move.from_square))}
    taken = captured_square(board, move)
    if taken is not None:
        made["captured"] = {"piece": chess.piece_name(board.piece_type_at(taken)), "square": chess.square_name(taken)}
    if move.promotion:
        made["promotion"] = chess.piece_name(move.promotion)
    if board.is_castling(move):
        rank = chess.square_rank(move.from_square)
        rook = (7, 5) if board.is_kingside_castling(move) else (0, 3)
        made["castle"] = dict(zip(("from", "to"), (chess.square_name(chess.square(file, rank)) for file in rook)))
    return made


def legal_moves(state: dict) -> list[dict]:
    if state["result"]:
        return []
    board = replay(state)
    moves = []
    for move in board.legal_moves:
        made = describe(board, move)
        if claim := claim_with(board, move):
            made["claim"] = claim
        moves.append(made)
    return moves


def ensure_turn(state: dict, seat: int) -> chess.Board:
    board = replay(state)
    if state["result"]:
        raise IllegalMove("game_over", "This game has already finished.")
    if seat != seat_of(board.turn, state["first"]):
        raise IllegalMove("not_your_turn", "It isn't this player's turn.")
    return board


def find_move(board: chess.Board, uci: str) -> chess.Move:
    # Compared by name, because python-chess also accepts other spellings of castling.
    legal = {move.uci(): move for move in board.legal_moves}
    if uci in legal:
        return legal[uci]
    if f"{uci}q" in legal:
        raise IllegalMove("promotion_needed", "Choose what the pawn becomes.")
    raise IllegalMove("illegal_move", "That move isn't legal here.")


def play(state: dict, seat: int, uci: str, record: object, extra: dict | None = None) -> Played:
    """Make a move. `record` is kept as the move in the result; `extra` is added to its event."""
    board = ensure_turn(state, seat)
    move = find_move(board, uci)
    made = describe(board, move)
    mine = COLOURS[board.turn]
    facts = {name for name, key in (("captured", "captured"), ("castled", "castle"), ("promoted", "promotion"))
             if key in made}
    if not board.move_stack:
        facts.add("opening")
    if len(board.move_stack) < 2:
        facts.add("first_move")
    board.push(move)
    result = result_of(board, state["first"])
    if board.is_check():
        made["check"] = True
        facts.add("check")
    if result:
        facts.add("mate" if result["winner"] is not None else "draw")
        made["result"] = result["reason"]
    captured = state["captured"]
    if "captured" in made:
        captured = {**captured, mine: [*captured[mine], made["captured"]["piece"]]}
    after = {**state, "fen": board.fen(), "moves": [*state["moves"], uci], "san": [*state["san"], made["san"]],
             "captured": captured, "claim": None if result else claim_now(board), "result": result}
    return Played(after, record, seat, frozenset(facts), {"type": "move", **made, **(extra or {})})


def end(state: dict, seat: int, reason: str, winner: int | None, record: object, event: dict, *facts: str) -> Played:
    after = {**state, "claim": None, "result": {"reason": reason, "winner": winner}}
    return Played(after, record, seat, frozenset(facts), event)


def resign(state: dict, seat: int, record: object) -> Played:
    """Allowed on either player's turn."""
    replay(state)
    if state["result"]:
        raise IllegalMove("game_over", "This game has already finished.")
    return end(state, seat, "resignation", 1 - seat, record, {"type": "resign"}, "resigned")


def may_offer_draw(state: dict) -> bool:
    refused = state["refused_at"]
    return not state["result"] and len(state["moves"]) >= 2 and (
        refused is None or len(state["moves"]) - refused >= DRAW_OFFER_GAP)


def offer_draw(state: dict, seat: int, record: object) -> Played:
    """Offer a draw on your own turn. The answer comes from how the companion last judged the game."""
    ensure_turn(state, seat)
    if not may_offer_draw(state):
        raise IllegalMove("draw_offer_too_soon", "Play a few more moves before offering a draw.")
    played, opinion = len(state["moves"]), state["analysis"]
    agreed = bool(played >= DRAW_OFFER_FROM and opinion and opinion["agrees"]
                  and played - opinion["ply"] <= OPINION_LASTS)
    event = {"type": "offer_draw", "accepted": agreed}
    if agreed:
        return end(state, seat, "draw_agreement", None, record, event, "draw")
    return Played({**state, "refused_at": played}, record, seat, frozenset({"draw_refused"}), event)


def claim_draw(state: dict, seat: int, uci: str | None, record: object) -> Played:
    """Claim a draw by threefold repetition or the fifty-move rule, now or by announcing a move."""
    board = ensure_turn(state, seat)
    reason = claim_now(board) or (claim_with(board, find_move(board, uci)) if uci else None)
    if reason is None:
        raise IllegalMove("no_draw_to_claim", "There's no draw to claim here.")
    event = {"type": "claim_draw", "reason": reason, **({"uci": uci} if uci else {})}
    return end(state, seat, reason, None, record, event, "draw")
