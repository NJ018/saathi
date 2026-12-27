"""Chess as a JoySide AI game engine: rules, levels, styles and reactions behind one interface.

Choosing a companion's move takes real time, so it is split in two. `search_for` says
what to ask Stockfish and `choose` picks from its answer; the match service runs the
search in between. Nothing here starts a process or waits for one.
"""
from dataclasses import dataclass
from datetime import date
from random import Random

import chess
import chess.pgn

from app.games.base import IllegalMove, Outcome, Played
from app.games.chess import commentary, rules, strategies
from app.games.chess.strategies import Candidate, Search


@dataclass(frozen=True)
class Move:
    uci: str
    # Only for companions' moves: how hard it looked, and what the engine made of the position.
    pace: str | None = None
    analysis: dict | None = None
    swing: int = 0        # how far the user's last move moved the game, in centipawns for the companion


@dataclass(frozen=True)
class Resign:
    pass


@dataclass(frozen=True)
class OfferDraw:
    pass


@dataclass(frozen=True)
class ClaimDraw:
    uci: str | None = None


class Chess:
    key = "chess"
    name = "Chess"
    player_counts = (2,)
    levels = strategies.LEVELS
    thinks = True
    event_window = 8

    def new_state(self, first_seat: int) -> dict:
        return rules.new_state(first_seat)

    def validate_state(self, state: dict) -> dict:
        rules.replay(state)
        return state

    def marker(self, state: dict, seat: int) -> str:
        return rules.COLOURS[rules.colour_of(seat, state["first"])]

    def seat_to_move(self, state: dict) -> int | None:
        if state["result"]:
            return None
        return rules.seat_of(state["fen"].split()[1] == "w", state["first"])

    def legal_moves(self, state: dict) -> list[dict]:
        return rules.legal_moves(state)

    def parse_move(self, action: dict) -> Move | Resign | OfferDraw | ClaimDraw:
        kind = action.get("type") if isinstance(action, dict) else None
        if kind == "resign":
            return Resign()
        if kind == "offer_draw":
            return OfferDraw()
        uci = action.get("uci") if isinstance(action, dict) else None
        if kind == "claim_draw" and (uci is None or rules.is_uci(uci)):
            return ClaimDraw(uci)
        if kind not in (None, "move") or not rules.is_uci(uci):
            raise IllegalMove("invalid_move", "Choose a piece and a square to move it to.")
        return Move(uci)

    def play(self, state: dict, seat: int, move: Move | Resign | OfferDraw | ClaimDraw) -> Played:
        if isinstance(move, Resign):
            return rules.resign(state, seat, move)
        if isinstance(move, OfferDraw):
            return rules.offer_draw(state, seat, move)
        if isinstance(move, ClaimDraw):
            return rules.claim_draw(state, seat, move.uci, move)
        played = rules.play(state, seat, move.uci, move, {"pace": move.pace} if move.pace else None)
        if not move.analysis:
            return played
        facts = played.facts
        if abs(move.swing) >= strategies.SWING:
            facts |= {"user_slipped" if move.swing > 0 else "user_shone"}
        return Played({**played.state, "analysis": move.analysis}, move, seat, facts, played.event)

    def outcome(self, state: dict) -> Outcome:
        result = state["result"]
        return Outcome(True, result["winner"]) if result else Outcome(False)

    def search_for(self, state: dict, seat: int, level: str) -> Search | None:
        """What to ask the engine, or None when there is only one legal move."""
        board = rules.ensure_turn(state, seat)
        return None if board.legal_moves.count() == 1 else strategies.search_for(state, self.level(level))

    def choose(self, state: dict, seat: int, level: str, style: str, candidates: list[Candidate], rng: Random) -> Move:
        """The companion's move. `candidates` is the engine's answer, or empty for a forced move."""
        board = rules.ensure_turn(state, seat)
        legal = {move.uci() for move in board.legal_moves}
        candidates = [candidate for candidate in candidates if candidate.uci in legal]
        if len(legal) == 1:
            return Move(legal.pop(), "forced")
        if not candidates:
            raise IllegalMove("no_engine_move", "The engine found no move.")
        choice = strategies.pick(board, candidates, self.level(level), style, rng)
        score, best = strategies.settled(choice.score), strategies.settled(choice.best)
        played, last = len(state["moves"]), state["analysis"]
        # Compared with the companion's own previous turn, while the game was still in the balance.
        fresh = last and played - last["ply"] == 2 and abs(last["score"]) < strategies.CLEAR
        swing = best - last["score"] if fresh else 0
        return Move(choice.uci, strategies.pace(board, candidates),
                    {"ply": played, "score": score, "agrees": strategies.would_draw(score, style)}, swing)

    def choose_move(self, state: dict, seat: int, level: str, style: str, rng: Random) -> Move:
        return self.choose(state, seat, level, style, [], rng)

    def level(self, key: str) -> strategies.ChessLevel:
        try:
            return strategies.LEVELS[key]
        except KeyError:
            raise IllegalMove("invalid_level", "Unknown difficulty.") from None

    def action_for(self, move: Move) -> dict:
        return {"uci": move.uci}

    def view(self, state: dict) -> dict:
        board = chess.Board(state["fen"])
        result = state["result"]
        return {"fen": state["fen"], "turn": rules.COLOURS[board.turn], "check": board.is_check(),
                "san": state["san"], "captured": state["captured"], "result": result and result["reason"],
                "claim": state["claim"], "draw_offer": rules.may_offer_draw(state)}

    def preview(self, state: dict) -> dict:
        """The position without its move list, for lists of matches."""
        return {"fen": state["fen"]}

    def describe(self, state: dict) -> str:
        board = chess.Board(state["fen"])
        sides = []
        for colour, name in rules.COLOURS.items():
            pieces = "; ".join(f"{chess.piece_name(kind)} {' '.join(chess.square_name(square) for square in squares)}"
                               for kind in reversed(chess.PIECE_TYPES) if (squares := board.pieces(kind, colour)))
            sides.append(f"{name.capitalize()} has {pieces}")
        if result := state["result"]:
            sides.append(f"The game ended by {result['reason'].replace('_', ' ')}")
        else:
            sides.append(f"{rules.COLOURS[board.turn].capitalize()} to move" + (", in check" if board.is_check() else ""))
            opinion = state["analysis"]
            since = len(state["moves"]) - opinion["ply"] if opinion else None
            if since in (0, 1, 2):
                # Who the score is for: whoever was to move when the companion looked.
                sides.append(strategies.balance(opinion["score"], board.turn ^ bool(since % 2)))
        return ". ".join(sides)

    def describe_move(self, move: Move) -> str:
        return move.uci

    def describe_event(self, event: dict) -> str:
        kind = event["type"]
        if kind == "resign":
            return "resigned"
        if kind == "offer_draw":
            return f"offered a draw, which was {'agreed' if event['accepted'] else 'declined'}"
        if kind == "claim_draw":
            return f"claimed a draw by {event['reason'].replace('_', ' ')}"
        taken = event.get("captured")
        return f"played {event['san']}" + (f" (taking a {taken['piece']})" if taken else "")

    def reaction(self, steps: list[Played], companions: dict[int, str], outcome: Outcome, record: dict,
                 version: int, rng: Random) -> tuple[str | None, str | None, int | None]:
        return commentary.choose(steps, companions, outcome, record, version, rng)

    def pgn(self, state: dict, names: dict[int, str], day: date) -> str:
        """The game in PGN, the usual format for opening it in other chess programs. `names` is by seat."""
        game = chess.pgn.Game.from_board(rules.replay(state))
        white, black = (" ".join(names[seat].split()).replace('"', "'").replace("\\", "")
                        for seat in (state["first"], 1 - state["first"]))
        result = state["result"]
        score = "*" if not result else "1/2-1/2" if result["winner"] is None else (
            "1-0" if result["winner"] == state["first"] else "0-1")
        game.headers.update({"Event": "Casual game", "Site": "JoySide AI", "Date": day.strftime("%Y.%m.%d"),
                             "Round": "-", "White": white, "Black": black, "Result": score})
        if result:
            game.headers["Termination"] = result["reason"].replace("_", " ")
        return str(game)
