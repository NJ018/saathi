"""How companions choose chess moves: levels, styles and what they refuse to do."""
from collections import Counter
from random import Random

import chess
import pytest

from app.games import GAMES
from app.games.base import IllegalMove
from app.games.chess import rules, strategies
from app.games.chess.engine import Move
from app.games.chess.strategies import LEVELS, MATE, STYLES, Candidate, features, pick
from app.games.personalities import PERSONALITIES, style_for

game = GAMES["chess"]
# The starting position, with the opening behind it.
BOARD = chess.Board()
for uci in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
    BOARD.push_uci(uci)
MOVES = [move.uci() for move in BOARD.legal_moves]


def scored(*scores):
    """Candidates from the starting position, one per score."""
    return [Candidate(uci, score) for uci, score in zip(MOVES, scores)]


def losses(level, candidates, style="composed", tries=400, board=BOARD):
    """How far below the best move the companion's choices fall."""
    rng = Random(5)
    found = []
    for _ in range(tries):
        choice = pick(board, candidates, LEVELS[level], style, rng)
        found.append(choice.best - choice.score)
    return found


def choices(level, candidates, style="composed", tries=400, board=BOARD):
    rng = Random(5)
    return Counter(pick(board, candidates, LEVELS[level], style, rng).uci for _ in range(tries))


# --- Levels -----------------------------------------------------------------------

SPREAD = scored(50, 45, 30, 10, -20, -60, -110, -180, -250, -290, -340, -500, -900)


def test_levels_make_smaller_mistakes_as_they_get_harder():
    average = {level: sum(found) / len(found) for level in LEVELS for found in [losses(level, SPREAD)]}
    assert average["easy"] > 70 > average["medium"] > 40 > average["hard"] > 15 > average["expert"]


@pytest.mark.parametrize("level", list(LEVELS))
def test_a_level_never_strays_past_its_limit(level):
    assert max(losses(level, SPREAD)) <= LEVELS[level].window


def test_easy_makes_mistakes_a_beginner_would_but_not_absurd_ones():
    found = losses("easy", SPREAD)
    assert any(loss > 250 for loss in found)
    assert sum(loss > 350 for loss in found) < len(found) / 5


@pytest.mark.parametrize("level", list(LEVELS))
def test_nobody_opens_wildly(level):
    opening = chess.Board()
    assert max(losses(level, SPREAD, board=opening)) <= LEVELS[level].window / 4
    assert max(losses(level, SPREAD)) > max(losses(level, SPREAD, board=opening)) or level == "expert"


def test_levels_look_harder_as_they_get_harder():
    nodes = [level.nodes for level in LEVELS.values()]
    assert nodes == sorted(nodes) and len(set(nodes)) == 4


@pytest.mark.parametrize("level", ["hard", "expert"])
@pytest.mark.parametrize("style", list(STYLES))
def test_strong_levels_take_a_forced_mate_whatever_their_style(level, style):
    mates = [Candidate("e2e4", MATE - 5), Candidate("d2d4", MATE - 9), Candidate("g1f3", 900)]
    assert set(choices(level, mates, style, tries=50)) == {"e2e4"}


@pytest.mark.parametrize("level", ["hard", "expert"])
def test_strong_levels_never_walk_into_mate(level):
    assert set(choices(level, [Candidate("e2e4", -300), Candidate("f2f3", 3 - MATE)])) == {"e2e4"}


def test_easy_sometimes_misses_a_mate_and_sometimes_allows_one():
    assert set(choices("easy", [Candidate("e2e4", MATE - 1), Candidate("d2d4", 500)])) == {"e2e4", "d2d4"}
    assert set(choices("easy", [Candidate("e2e4", -20), Candidate("f2f3", 1 - MATE)])) == {"e2e4", "f2f3"}


@pytest.mark.parametrize("level", list(LEVELS))
def test_a_lost_position_still_gets_a_move(level):
    assert choices(level, [Candidate("e2e4", 2 - MATE), Candidate("d2d4", 6 - MATE)], tries=20)


def test_being_mated_is_put_off_as_long_as_possible():
    doomed = [Candidate("e2e4", 2 - MATE), Candidate("d2d4", 9 - MATE)]
    assert set(choices("expert", doomed)) == {"d2d4"}


def test_choices_depend_only_on_the_seed():
    first = [pick(BOARD, SPREAD, LEVELS["easy"], "wildcard", Random(seed)).uci for seed in range(30)]
    again = [pick(BOARD, SPREAD, LEVELS["easy"], "wildcard", Random(seed)).uci for seed in range(30)]
    assert first == again and len(set(first)) > 3


# --- Styles -----------------------------------------------------------------------

def test_every_companion_has_a_style_of_its_own():
    assert {item.chess for item in PERSONALITIES.values()} == set(STYLES) and len(STYLES) == 9
    assert style_for("aarav", "chess") == "attacker" and style_for("maa", "chess") == "guardian"
    assert style_for("nobody", "chess") in STYLES
    assert style_for("aarav", "ludo") == "hunter" and style_for("aarav", "tic-tac-toe") == "attacking"


@pytest.mark.parametrize("style", [*STYLES, "unknown"])
@pytest.mark.parametrize("level", list(LEVELS))
def test_a_style_only_chooses_between_moves_the_engine_offered(style, level):
    offered = scored(20, 18, 12, 9)
    assert set(choices(level, offered, style, tries=60)) <= {candidate.uci for candidate in offered}


@pytest.mark.parametrize("style", list(STYLES))
def test_a_style_costs_almost_nothing_on_expert(style):
    found = losses("expert", scored(40, 34, 25, -10, -80), style)
    assert max(found) <= 12 and sum(found) / len(found) < 5


# A normal middlegame position with a check, a capture, castling and quiet moves to choose from.
MIDDLEGAME = chess.Board("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQK2R w KQkq - 0 6")


def favourite(style, *moves):
    """How often a style picks the first of these equally good moves."""
    found = choices("hard", [Candidate(uci, 30) for uci in moves], style, tries=600, board=MIDDLEGAME)
    return found[moves[0]] / 600


def test_styles_pull_towards_what_they_like():
    assert favourite("guardian", "e1g1", "a2a3") > 0.65             # castles
    assert favourite("classical", "c1e3", "h2h4") > 0.6             # develops
    assert favourite("attacker", "c4f7", "a2a3") > 0.6              # goes at the king
    assert favourite("guardian", "c4f7", "a2a3") < 0.45             # and Maa would rather not
    assert favourite("challenger", "c4f7", "a2a3") > favourite("strategist", "c4f7", "a2a3")


def test_personalities_play_the_same_position_differently():
    quiet = ("e1g1", "c1e3", "c1g5", "h2h3", "a2a3", "c3d5", "f3g5", "d1e2")
    picked = {style: choices("hard", [Candidate(uci, 30) for uci in quiet], style, board=MIDDLEGAME)
              for style in STYLES}
    assert len({counter.most_common(1)[0][0] for counter in picked.values()}) >= 3


def test_features_describe_a_move():
    move = chess.Move.from_uci
    assert features(MIDDLEGAME, move("e1g1"))["castle"] == 1 and features(MIDDLEGAME, move("e1g1"))["shelter"] == 1
    assert features(MIDDLEGAME, move("e1f1"))["shelter"] == -1
    sacrifice = features(MIDDLEGAME, move("c4f7"))
    assert sacrifice["check"] == 1 and sacrifice["capture"] > 0 and sacrifice["offer"] == 1
    assert features(MIDDLEGAME, move("c1e3"))["develop"] == 1 and "offer" not in features(MIDDLEGAME, move("c1e3"))
    assert features(MIDDLEGAME, move("f2f3"))["shelter"] < 0        # a pawn leaves the king
    passed = chess.Board("7k/8/8/P7/8/8/6pp/K7 w - - 0 1")
    assert features(passed, move("a5a6"))["pawns"] == 1
    assert features(passed, move("a1b2"))["king"] > features(passed, move("a1a2"))["king"]
    doubled = chess.Board("7k/5p2/8/8/8/4n3/4PP2/K7 w - - 0 1")
    assert features(doubled, move("f2e3"))["pawns"] < 0


@pytest.mark.parametrize("fen", [MIDDLEGAME.fen(), "8/P6k/8/3pP3/8/8/6p1/K7 w - d6 0 1",
                                 "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"])
def test_every_legal_move_can_be_described(fen):
    board = chess.Board(fen)
    before = board.fen()
    for move in board.legal_moves:
        assert all(-1 <= value <= 1 for value in features(board, move).values()), move
    assert board.fen() == before


# --- The engine's part ------------------------------------------------------------

def after(*moves, white=0):
    state = rules.new_state(white)
    for uci in moves:
        state = game.play(state, game.seat_to_move(state), Move(uci)).state
    return state


def test_the_search_covers_the_whole_game():
    state = after("e2e4", "e7e5", "g1f3")
    search = game.search_for(state, 1, "hard")
    assert search.moves == ("e2e4", "e7e5", "g1f3") and search.initial_fen == chess.STARTING_FEN
    assert (search.nodes, search.lines) == (LEVELS["hard"].nodes, LEVELS["hard"].lines)
    with pytest.raises(IllegalMove):
        game.search_for(state, 0, "hard")          # not their turn
    with pytest.raises(IllegalMove):
        game.search_for(state, 1, "impossible")


def test_only_legal_answers_are_used():
    state = after("e2e4")
    answers = [Candidate("e2e4", 900), Candidate("e8e1", 800), Candidate("e7e5", 0)]
    assert game.choose(state, 1, "expert", "composed", answers, Random(1)).uci == "e7e5"
    with pytest.raises(IllegalMove) as error:
        game.choose(state, 1, "expert", "composed", answers[:2], Random(1))
    assert error.value.code == "no_engine_move"
    with pytest.raises(IllegalMove):
        game.choose_move(state, 1, "expert", "composed", Random(1))      # never a guess


def test_a_forced_move_asks_nothing():
    state = rules.new_state(0, "k6R/8/8/8/8/8/1R6/6K1 b - - 1 1")
    assert game.search_for(state, 1, "expert") is None
    move = game.choose(state, 1, "expert", "attacker", [], Random(1))
    assert (move.uci, move.pace, move.analysis) == ("a8a7", "forced", None)


def test_the_companion_remembers_what_it_thought():
    move = game.choose(after("e2e4"), 1, "expert", "composed", [Candidate("e7e5", -15)], Random(1))
    assert move.analysis == {"ply": 1, "score": -15, "agrees": True} and move.swing == 0
    state = game.play(after("e2e4"), 1, move).state
    assert state["analysis"] == move.analysis


@pytest.mark.parametrize("before, now, fact", [(-20, 400, "user_slipped"), (100, -350, "user_shone"),
                                               (0, 120, None), (1500, 3000, None)])
def test_a_big_change_is_noticed_at_the_companions_next_turn(before, now, fact):
    state = after("e2e4", "e7e5", "d2d4")
    state = {**state, "analysis": {"ply": 1, "score": before, "agrees": True}}
    move = game.choose(state, 1, "expert", "composed", [Candidate("e5d4", now)], Random(1))
    facts = game.play(state, 1, move).facts & {"user_slipped", "user_shone"}
    assert facts == ({fact} if fact else set())


def test_companions_differ_in_when_they_agree_to_a_draw():
    assert strategies.would_draw(40, "guardian") and not strategies.would_draw(40, "attacker")
    assert strategies.would_draw(-100, "challenger") and not strategies.would_draw(-50, "challenger")
    assert not any(strategies.would_draw(200, style) for style in STYLES)
    assert all(strategies.would_draw(-100, style) for style in STYLES)


def test_a_hard_choice_takes_longer():
    assert strategies.pace(chess.Board("k6R/8/8/8/8/8/1R6/6K1 b - - 1 1"), []) == "forced"
    assert strategies.pace(chess.Board(), scored(30, 20)) == "simple"          # opening moves come quickly
    board = chess.Board("r1bq1rk1/pp2bppp/2n1pn2/3p4/3P1B2/2NBPN2/PP3PPP/R2Q1RK1 w - - 0 10")
    board.move_stack.extend([chess.Move.null()] * 20)      # well into the game
    near, clear = [Candidate("a2a3", 30), Candidate("h2h3", 25)], [Candidate("a2a3", 300), Candidate("h2h3", 25)]
    assert strategies.pace(board, near) == "complex" and strategies.pace(board, clear) == "simple"
    assert strategies.pace(board, [Candidate("a2a3", 100), Candidate("h2h3", 30)]) == "normal"
