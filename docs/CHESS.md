# Chess

The user plays one companion. [python-chess](https://python-chess.readthedocs.io/) knows the rules and [Stockfish](https://stockfishchess.org/) scores the companion's possible moves. Both run on the server, so a game needs no AI provider, API key or GPU. Everything a game shares with Ludo and Tic-Tac-Toe is in [architecture](ARCHITECTURE.md#play-together-games).

## Install Stockfish

`pip install -r requirements.txt` brings python-chess. Stockfish is a separate program, installed once on each machine that runs the backend:

```sh
cd backend
bash scripts/install_stockfish.sh
```

The script downloads the official Stockfish 19 release, checks its SHA-256 and puts it in `backend/.engines/`, which Git ignores. The app itself never downloads anything.

| Where | What to do |
| --- | --- |
| macOS, Apple silicon or Intel | The script. `brew install stockfish` also works: the app finds it on `PATH`. |
| Linux, x86-64 or ARM64 | The script. Ubuntu 24.04's package is Stockfish 16, which is older than the version tested here. |
| Windows, or another processor | No script. Install Stockfish yourself and set `CHESS_ENGINE_PATH`. Not tried. |
| Docker | There is no Dockerfile yet. On a Debian or Ubuntu base with `curl`, add `RUN bash scripts/install_stockfish.sh` after copying `backend/`. An image handed to other people has to meet the [licence terms](#licences). |
| GitHub Actions | The "Chess Engine" job runs the script ([CI](CI.md)). |

The macOS ARM64 build runs in development and the Linux x86-64 one in CI. The Linux ARM64 build hasn't been run. The checksums for all three are in the script, and changing the Stockfish version means changing them too.

Without Stockfish the rest of JoySide AI works. The log says `chess_engine_missing` at startup, and starting a chess match gets a 503 with "Chess isn't set up on this server yet."

## Settings

All are optional, and go in `backend/.env`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `CHESS_ENGINE_PATH` | empty | The Stockfish program. When empty, the app looks in `backend/.engines/`, then on `PATH`. |
| `CHESS_ENGINE_PROCESSES` | 1 | Searches that can run at once, for each Uvicorn worker. |
| `CHESS_ENGINE_THREADS` | 1 | Threads in each search. With more than 1, the same position can get a different move. |
| `CHESS_ENGINE_HASH_MB` | 16 | Memory for each engine's own table. |
| `CHESS_ENGINE_MAX_NODES` | 1,000,000 | The most positions any search looks at, whatever the level. |
| `CHESS_ENGINE_MOVE_SECONDS` | 3 | The longest a search runs. An engine that hasn't answered 3 seconds after that is killed. |
| `CHESS_ENGINE_START_SECONDS` | 10 | How long an engine may take to start. |
| `CHESS_ENGINE_WAIT_SECONDS` | 10 | How long a search waits behind others before the user is asked to try again. |

## How a turn works

1. The browser sends `POST /moves` with one move, such as `{"uci":"e2e4"}`. The server rebuilds the game from its saved moves, checks the new one, and saves it by itself.
2. The browser asks for `POST /companion-move`. The server starts a search and ends its database transaction, so nothing is locked while Stockfish thinks.
3. When the answer comes, the server loads the match again. If it is still active and at the same `version`, the companion's move is saved. If the user paused, resigned or played on in another tab, the answer is dropped and the current match is returned.

Two tabs asking at the same moment share one search. Asking again after a failure is safe: the choice is seeded by the match and its version, so the same position gives the same move. Nothing runs between requests, so after a restart the match is simply waiting for step 2.

| Module | Job |
| --- | --- |
| [chess/rules.py](../backend/app/games/chess/rules.py) | Positions, legal moves, results and draws, on top of python-chess |
| [chess/strategies.py](../backend/app/games/chess/strategies.py) | Levels, playing styles, and picking one of the engine's moves |
| [chess/engine.py](../backend/app/games/chess/engine.py) | The `GameEngine` and `ThinkingEngine` methods the match service calls |
| [chess/commentary.py](../backend/app/games/chess/commentary.py) | Companions' remarks |
| [services/stockfish.py](../backend/app/services/stockfish.py) | Stockfish processes: starting, queueing, time limits, replacing a crashed one |

The first four do no I/O. `ThinkingEngine` in [base.py](../backend/app/games/base.py) is for any game where choosing a move takes real time.

## Rules

Castling, en passant, promotion to any of four pieces, check, checkmate and stalemate all work as usual.

- **Automatic draws.** Stalemate, not enough pieces to win, the same position five times, or 75 moves each without a capture or pawn move. Checkmate comes first.
- **Claimed draws.** On their own turn the user can claim the same position three times, or 50 moves each without a capture or pawn move. They can also claim by announcing the move that brings it about.
- **Draw offers.** On the user's turn, from the second move, and at most once every five moves. A companion says no during the first ten moves. After that it agrees if its last look at the board, no more than five half-moves ago, wasn't good enough for it to play on. Maa settles for a draw while a little ahead; Aditya holds out until clearly behind.
- **Resigning.** Any time, on either side's turn. It counts as a loss. **End match** counts as nothing.

### Differences from FIDE's laws

This is a casual game and doesn't follow the FIDE Laws of Chess in full.

- No clocks, touch-move, score sheets or arbiters.
- Resigning always loses. FIDE calls it a draw if the opponent couldn't possibly checkmate.
- A dead position ends the game only when too few pieces are left: bare kings, a king and one bishop or knight against a king, or only bishops on one colour of square. FIDE ends any position where neither side can checkmate, such as a fully blocked one.
- A draw is offered before moving rather than after, with the limits above.
- Companions never resign, offer a draw or claim one.

## Levels

Stockfish scores several legal moves. The level sets how far it looks and how much worse than the best move the companion may play. Moves that lose less are always likelier. Elo figures are rough: 12 to 20 games each, against Stockfish playing at a set rating with 100,000 positions a move.

| Level | Positions | Depth | Moves compared | May give up | Misses mates | Measured strength | Search time |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Easy | 8,000 | 5 | 40 | 9 pawns | 60% of the time | About 900 | 10 ms |
| Medium | 20,000 | 7 | 24 | 3.7 pawns | 35% of the time | About 1,250 | 18 ms |
| Hard | 50,000 | 10 | 14 | 2.2 pawns | Never | About 2,100 | 45 ms |
| Expert | 900,000 | No limit | 4 | 0.12 pawns | Never | Above 3,000 | 0.9 s |

- "May give up" is the limit, not the usual loss. It is a quarter as much in the first four moves, so nobody opens wildly.
- "Misses mates" is the chance, each turn, of not noticing a forced checkmate for either side.
- Stockfish's own skill setting isn't used: it changes only the one move Stockfish would play, and personalities need alternatives to choose from.

To measure again, run `python -m eval.chess_levels --games 20` from `backend/` ([details](../backend/eval/README.md#chess-levels)).

## Playing styles

A style tilts the choice among moves the level already allows. It counts least on Expert, where those moves are nearly equal.

| Companion | Style | Leans towards |
| --- | --- | --- |
| Aarav | `attacker` | The enemy king, checks, space |
| Meera | `creative` | Active pieces, sacrifices, and a whim of her own |
| Arjun Bhaiya | `tactician` | Attacks, captures, complications |
| Ananya Didi | `strategist` | The centre and healthy pawns |
| Papa | `classical` | Developing pieces, castling, an active king in endings |
| Maa | `guardian` | A safe king, even trades, no risks |
| Kabir | `composed` | A little of everything |
| Aditya | `challenger` | Attacks and space, rarely trades |
| Kiara | `wildcard` | Surprises |

## Table talk and reactions

**Reactions** are 567 prewritten lines (17 moments, 9 companions, 3 languages), with no model call. A moment is something the rules established, such as a capture, check, castling or the result. Two come from Stockfish's scores: "that was a strong move" and "that helped me" appear only if the user's move changed the companion's own view of the game by at least two pawns while it was still close. Most moves pass without a word.

**Table talk** is the one-companion kind Tic-Tac-Toe uses. Each message makes one model call, within the usual limits, and the companion gets the board as read-only text: where the pieces are, whose move it is, recent moves, and who is better if Stockfish has just looked. The conversation lives in the browser page. It isn't saved, isn't shared with other matches or Chats, and doesn't use the group conversation from Ludo.

**Pauses.** The screen makes companions appear to think, longer for harder moves, and counts the time Stockfish took as part of that. All timing is in [chessPlayback.js](../frontend/src/lib/games/chessPlayback.js). The server never waits on purpose.

## What is saved

Chess uses the same three `game_*` tables, with no migration. `game_matches.state` holds the moves in order, so a reopened game still knows about repeated positions. It also holds the position (FEN), notation, captured pieces, result and the companion's last view of the game, which never goes to the browser. Each move, resignation, draw offer and claim is one `game_moves` row.

`GET /games/matches/{id}/pgn` returns a match as PGN, with the user's saved name as one of the players. **Save game (PGN)** on the result screen downloads it.

## Limits on CPU and memory

Measured on an Apple silicon Mac:

| | |
| --- | --- |
| Memory for each engine | About 255 MB, most of it Stockfish's neural network |
| Starting an engine | 0.6 s, on the first chess move after the server starts |
| Disk | 105 MB |
| Checking a new move by replaying a long game (465 half-moves) | 7 ms |

One engine handles about one Expert move a second, and many more at lower levels. Further searches wait in line, then get a 503 `chess_engine_busy` after 10 seconds. Engines run outside the API's own process, so other requests aren't held up. For more players, raise `CHESS_ENGINE_PROCESSES`, allowing a core and 255 MB for each, and remember that every Uvicorn worker has its own.

## When the engine fails

A companion never plays a substitute move. If Stockfish crashes, it is started again once; if it stops answering, it is killed. If that doesn't help, the user gets a 503 and **Try again**, and the match stays as it was.

The only things sent to Stockfish are the moves saved on the server and numbers from the level and settings. It starts without the server's environment variables, so it can't read API keys.

## Tests

The regular suite never starts Stockfish: it uses scripted answers, and a small fake engine program for crashes and silence. [smoke_chess.py](../backend/tests/smoke_chess.py) uses the real one, and runs only when named:

```sh
cd backend
python -m pytest -q tests/smoke_chess.py
```

## Licences

Approved by the project owner on 11 December 2026.

| Part | Version | Licence | How JoySide AI uses it |
| --- | --- | --- | --- |
| [python-chess](https://pypi.org/project/chess/) | `chess` 1.11.2, pinned | GPL-3.0-or-later | Imported by the backend |
| [Stockfish](https://github.com/official-stockfish/Stockfish) | 19 | GPL-3.0 (networks: CC0) | A separate program, spoken to over UCI |

Importing python-chess makes the backend a combined work under the GPL, so JoySide AI is licensed [GPL-3.0](../LICENSE). Running it as a website doesn't count as distributing it. Giving someone a copy does, including a Docker image: they must get the GPL's text and the matching source, for Stockfish as well as JoySide AI. Running Stockfish as a separate process doesn't remove that duty. Neither program is modified, and Stockfish's binary isn't in the repository. See the [GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html). This is a summary, not legal advice.

The chess pieces on screen were drawn for JoySide AI.

## Known limits

- Levels were measured with few games, and only by engines. Nobody has checked how they feel to people. Medium to Hard and Hard to Expert are both big steps, and no human is likely to beat Expert.
- Styles affect which moves are chosen. Whether players notice has not been tested.
- Untimed only. No hints, analysis, opening names or take-backs.
- Searches are shared and queued inside each worker, so with several workers two tabs can search twice. The version check still saves only one move.
- On Linux, only the engine tests have run. Not tried in Docker, on PostgreSQL, or in Safari or Firefox.
