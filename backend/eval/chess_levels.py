"""Measure how strong each Chess level plays, with the real Stockfish.

    python -m eval.chess_levels --games 20

Each pairing plays half its games from either side, starting from a few random moves
so no two are alike. The reference opponents are Stockfish limited to a given UCI_Elo.
Its Elo is only a rough guide, and so is anything read off these results.
"""
import argparse
import asyncio
import time
from random import Random

import chess

from app.games.base import Outcome
from app.games.chess import Chess, strategies
from app.games.chess.strategies import LEVELS, STYLES, Search
from app.services import stockfish

game = Chess()
OPENING_MOVES = 6
LONGEST = 240      # half-moves; anything longer is scored from the engine's view of it


async def level_move(state: dict, level: str, style: str, rng: Random) -> str:
    seat = game.seat_to_move(state)
    wanted = game.search_for(state, seat, level)
    candidates = await stockfish.pool.search(wanted) if wanted else []
    return game.choose(state, seat, level, style, candidates, rng).uci


async def reference_move(state: dict, elo: int) -> str:
    wanted = Search(state["initial_fen"], tuple(state["moves"]), nodes=100_000, elo=elo)
    return (await stockfish.pool.search(wanted))[0].uci


async def one_game(player, opponent, rng: Random) -> Outcome:
    """`player` has seat 0 and plays White when it starts."""
    state = game.new_state(rng.randrange(2))
    while not game.outcome(state).finished and len(state["moves"]) < LONGEST:
        seat = game.seat_to_move(state)
        if len(state["moves"]) < OPENING_MOVES:
            uci = rng.choice(game.legal_moves(state))["uci"]
        else:
            uci = await (player if seat == 0 else opponent)(state, rng)
        state = game.play(state, seat, game.parse_move({"uci": uci})).state
        # A weak player would claim these too.
        if state["claim"]:
            return Outcome(True)
    return game.outcome(state)


def a_level(level: str, style: str | None = None):
    async def move(state: dict, rng: Random) -> str:
        return await level_move(state, level, style or rng.choice(list(STYLES)), rng)
    return move


def a_reference(elo: int):
    async def move(state: dict, rng: Random) -> str:
        return await reference_move(state, elo)
    return move


async def match(name: str, player, opponent, games: int) -> None:
    wins = draws = losses = 0
    began = time.monotonic()
    for number in range(games):
        outcome = await one_game(player, opponent, Random(number))
        if outcome.winner is None:
            draws += 1
        elif outcome.winner == 0:
            wins += 1
        else:
            losses += 1
    score = (wins + draws / 2) / games
    print(f"{name:34} +{wins} ={draws} -{losses}  {score:4.0%}  ({time.monotonic() - began:.0f}s)", flush=True)


async def random_move(state: dict, rng: Random) -> str:
    return rng.choice(game.legal_moves(state))["uci"]


async def main(games: int, only: str | None) -> None:
    keys = list(LEVELS)
    pairings = [(f"{high} v {low}", a_level(high), a_level(low)) for low, high in zip(keys, keys[1:])]
    pairings.append(("easy v random moves", a_level("easy"), random_move))
    pairings += [(f"{level} v UCI_Elo {elo}", a_level(level), a_reference(elo))
                 for level, elo in (("easy", 1320), ("medium", 1320), ("medium", 1800), ("hard", 2200),
                                    ("hard", 2700), ("expert", 2700), ("expert", 3190))]
    pairings += [(f"expert {style} v expert composed", a_level("expert", style), a_level("expert", "composed"))
                 for style in STYLES if style != "composed"]
    for name, player, opponent in pairings:
        if only is None or only in name:
            await match(name, player, opponent, games)
    await stockfish.pool.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--games", type=int, default=20)
    parser.add_argument("--only", help="play only pairings whose name contains this")
    args = parser.parse_args()
    asyncio.run(main(args.games, args.only))
