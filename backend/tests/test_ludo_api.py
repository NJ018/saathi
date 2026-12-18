"""Ludo through the API: setup, dice, turns, companions, integrity, recovery, results and table chat."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from random import Random
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.db import session
from app.db.models import GameMatch, GameMove
from app.games import GAMES
from app.games.ludo import Roll, MoveToken
from app.repositories import games as repository
from app.services import games as service

ADULT = {"preferred_name": "Asha", "age": 30, "preferred_language": "english"}
MINOR = {"preferred_name": "Asha", "age": 16, "preferred_language": "english"}
HOME, YARD = 56, -1


class Dice:
    """Scripted rolls for every seat, then `rest` for ever. Counts how often a die was asked for."""

    def __init__(self):
        self.queue, self.rest, self.rolled = [], 1, 0

    def __call__(self):
        self.rolled += 1
        return self.queue.pop(0) if self.queue else self.rest


@pytest.fixture(autouse=True)
def dice(monkeypatch):
    scripted = Dice()
    monkeypatch.setattr(service, "roll_die", scripted)
    monkeypatch.setattr(service, "new_rng", lambda: Random(7))
    return scripted


def create(client, *companions, difficulty="medium", first="human", expect=201, **extra):
    opponents = [item if isinstance(item, dict) else {"companion": item} for item in companions or ("aarav",)]
    response = client.post("/games/matches", json={"game": "ludo", "opponents": opponents, "difficulty": difficulty,
                                                   "first": first, "request_id": uuid4().hex, **extra})
    assert response.status_code == expect, response.text
    return response.json()


def act(client, match, action, *, version=None, action_id=None):
    return client.post(f"/games/matches/{match['id']}/moves", json={
        "action": action, "version": version or match["version"], "action_id": action_id or uuid4().hex})


def roll(client, match, **options):
    return act(client, match, {"type": "roll"}, **options)


def move(client, match, token, **options):
    return act(client, match, {"type": "move", "token": token}, **options)


def companions(client, match, version=None):
    return client.post(f"/games/matches/{match['id']}/companion-move", json={"version": version or match["version"]})


def read(client, match):
    return client.get(f"/games/matches/{match['id']}").json()


def arrange(client, match, **changes):
    """Put the saved match in a position directly, then read it back."""
    async def save():
        async with session.SessionLocal() as db:
            row = await db.get(GameMatch, match["id"])
            row.state = GAMES["ludo"].validate_state({**row.state, **changes})
            await db.commit()

    client.portal.call(save)
    return read(client, match)


def stored(client, match):
    """Every saved step of a match, oldest first, as (seat, action)."""
    async def rows():
        async with session.SessionLocal() as db:
            found = await db.scalars(select(GameMove).where(GameMove.match_id == match["id"]).order_by(GameMove.seq))
            return [(row.seq, row.seat, row.action) for row in found]

    return client.portal.call(rows)


def finish(client, match):
    """Play the match to its end the way a client would, taking the first legal token. Far
    quicker than a person, so tests that use it also use `unlimited`."""
    for _ in range(3000):
        if match["status"] != "active":
            return match
        if match["turn"] == "companion":
            response = companions(client, match)
        elif match["position"]["phase"] == "roll":
            response = roll(client, match)
        else:
            response = move(client, match, match["position"]["legal_tokens"][0])
        assert response.status_code == 200, response.text
        match = response.json()
    raise AssertionError("the match never ended")


# --- Catalogue and setup ----------------------------------------------------------

def test_catalogue_lists_ludo_after_tic_tac_toe(local_client):
    with local_client() as client:
        catalogue = client.get("/games").json()
    assert [game["key"] for game in catalogue] == ["tic-tac-toe", "ludo", "chess", "quiz-battle", "truth-or-dare",
                                                        "would-you-rather", "20-questions", "love-talk"]
    assert catalogue[0]["colours"] == []
    assert catalogue[1]["player_counts"] == [2, 3, 4]
    assert catalogue[1]["colours"] == ["red", "green", "blue", "yellow"]
    assert [level["key"] for level in catalogue[1]["levels"]] == ["beginner", "easy", "medium", "hard"]


@pytest.mark.parametrize("cast, colour, colours", [
    (("aarav",), "red", ["red", "blue"]),
    (("aarav",), "yellow", ["yellow", "green"]),
    (("aarav", "maa"), "green", ["green", "blue", "yellow"]),
    (("aarav", "maa", "papa"), "blue", ["blue", "yellow", "red", "green"]),
])
def test_matches_seat_one_to_three_companions_clockwise(local_client, cast, colour, colours):
    with local_client() as client:
        match = create(client, *cast, colour=colour)
        listed = client.get("/games/matches?view=saved&game=ludo").json()["items"]
    seats = match["participants"]
    assert [(seat["seat"], seat["kind"], seat["companion"]) for seat in seats] == [
        (0, "human", None), *((index, "companion", key) for index, key in enumerate(cast, start=1))]
    assert [seat["marker"] for seat in seats] == match["position"]["colours"] == colours
    assert match["position"]["tokens"] == [[YARD] * 4 for _ in colours]
    assert (match["status"], match["version"], match["turn"], match["legal_moves"]) == (
        "active", 1, "human", [{"type": "roll"}])
    assert match["position"]["dice"] is None and match["position"]["levels"] == [None] + ["medium"] * len(cast)
    assert match["reaction"]["companion"] == cast[0] and match["reaction"]["event"] == "match_started"
    assert listed[0]["companion"] == cast[0] and listed[0]["companions"] == list(cast)


def test_companions_can_have_their_own_difficulty(local_client):
    with local_client() as client:
        mixed = create(client, {"companion": "aarav", "difficulty": "hard"}, "maa", difficulty="easy")
        same = create(client, {"companion": "aarav", "difficulty": "hard"}, {"companion": "maa", "difficulty": "hard"})
    assert mixed["difficulty"] == "mixed" and mixed["position"]["levels"] == [None, "hard", "easy"]
    assert same["difficulty"] == "hard"


def test_the_single_companion_request_also_starts_ludo(local_client):
    with local_client() as client:
        response = client.post("/games/matches", json={"game": "ludo", "companion": "friend", "difficulty": "easy",
                                                       "request_id": uuid4().hex})
    assert response.status_code == 201
    assert response.json()["companion"] == "aarav" and response.json()["position"]["colours"] == ["red", "blue"]


@pytest.mark.parametrize("body, status, code", [
    ({"opponents": []}, 422, "validation_error"),
    ({"opponents": [{"companion": key} for key in ("aarav", "meera", "maa", "papa")]}, 422, "validation_error"),
    ({"opponents": None}, 422, "validation_error"),
    ({"companion": "maa"}, 422, "validation_error"),
    ({"opponents": [{"companion": "aarav"}, {"companion": "aarav"}]}, 422, "duplicate_companion"),
    ({"opponents": [{"companion": "aarav"}, {"companion": "friend"}]}, 422, "duplicate_companion"),
    ({"opponents": [{"companion": "aarav", "difficulty": "unfair"}]}, 422, "invalid_difficulty"),
    ({"opponents": [{"companion": "aarav", "dice": 6}]}, 422, "validation_error"),
    ({"opponents": [{"companion": "aarav"}, {"companion": "nobody"}]}, 404, "not_found"),
    ({"opponents": [{"companion": "aarav"}, {"companion": "kiara"}]}, 403, "forbidden"),
    ({"colour": "purple"}, 422, "invalid_colour"),
    ({"game": "tic-tac-toe", "opponents": [{"companion": "aarav"}, {"companion": "maa"}]}, 422, "invalid_players"),
    ({"game": "tic-tac-toe", "colour": "red"}, 422, "invalid_colour"),
])
def test_invalid_tables_are_refused(local_client, body, status, code):
    payload = {"game": "ludo", "opponents": [{"companion": "aarav"}], "difficulty": "easy",
               "request_id": uuid4().hex, **body}
    with local_client() as client:
        response = client.post("/games/matches", json=payload)
        saved = client.get("/games/matches?view=saved").json()["items"]
    assert (response.status_code, response.json()["code"]) == (status, code) and saved == []


def test_repeating_a_create_request_returns_the_same_table(local_client):
    with local_client() as client:
        match = create(client, "aarav", "maa", request_id="ludo-request-1")
        again = create(client, "papa", request_id="ludo-request-1")
    assert again["id"] == match["id"] and again["replayed"] is True and len(again["participants"]) == 3


# --- Rolling and moving ------------------------------------------------------------

def test_a_six_waits_for_a_token_and_earns_another_roll(local_client, dice):
    dice.queue = [6]
    with local_client() as client:
        rolled = roll(client, create(client)).json()
        moved = move(client, rolled, 2).json()
    assert (rolled["position"]["phase"], rolled["position"]["dice"], rolled["turn"]) == ("move", 6, "human")
    assert rolled["legal_moves"] == [{"type": "move", "token": token} for token in range(4)]
    assert rolled["moves"][-1]["action"] == {"type": "roll", "value": 6, "result": "choose", "next": 0}
    assert moved["position"]["tokens"][0] == [YARD, YARD, 0, YARD]
    assert (moved["position"]["phase"], moved["position"]["dice"], moved["turn"]) == ("roll", None, "human")
    assert moved["moves"][-1]["action"] == {"type": "move", "token": 2, "value": 6, "from": YARD, "to": 0,
                                            "again": True, "bonus": ["six"], "next": 0}
    assert [(item["seq"], item["seat"], item["actor"]) for item in moved["moves"]] == [(1, 0, "human"), (2, 0, "human")]


def test_a_roll_with_nothing_to_move_passes_the_turn(local_client, dice):
    dice.queue = [4]
    with local_client() as client:
        match = roll(client, create(client)).json()
        early = roll(client, match)
    assert match["turn"] == "companion" and match["position"]["turn"] == 1 and match["legal_moves"] == []
    assert match["moves"][-1]["action"] == {"type": "roll", "value": 4, "result": "no_move",
                                            "reasons": ["needs_six"], "next": 1}
    assert early.status_code == 409 and early.json()["code"] == "not_your_turn"


def test_actions_out_of_order_leave_the_match_unchanged(local_client, dice):
    dice.queue = [6]
    with local_client() as client:
        match = create(client)
        unrolled = move(client, match, 0)
        rolled = roll(client, match).json()
        twice = roll(client, rolled)
        moved = arrange(client, rolled, tokens=[[10, YARD, YARD, YARD], [YARD] * 4], dice=3, sixes=0)
        stuck = move(client, moved, 1)
        after = read(client, match)
    assert unrolled.status_code == 409 and unrolled.json()["code"] == "roll_first"
    assert twice.status_code == 409 and twice.json()["code"] == "move_first"
    assert twice.json()["match"]["position"]["dice"] == 6
    assert stuck.status_code == 409 and stuck.json()["code"] == "illegal_token"
    assert after["position"]["tokens"][0][0] == 10 and after["version"] == moved["version"]


def test_forged_dice_destinations_and_results_are_refused(local_client, dice):
    with local_client() as client:
        match = create(client)
        forged = [act(client, match, action) for action in (
            {"type": "roll", "value": 6}, {"type": "roll", "dice": 6}, {"type": "move", "token": 0, "to": 56},
            {"type": "move", "token": 0, "captured": [{"seat": 1, "token": 0}]}, {"type": "move", "token": 4},
            {"type": "move", "token": -1}, {"type": "move", "token": "0"}, {"type": "move", "token": True},
            {"type": "move"}, {"type": "win"}, {"type": "roll", "seat": 1}, {})]
        extra = [client.post(f"/games/matches/{match['id']}/moves", json={
            "action": {"type": "roll"}, "version": 1, "action_id": uuid4().hex, **field})
            for field in ({"dice": 6}, {"winner": 0}, {"ranking": [0, 1]}, {"tokens": [[56] * 4]}, {"seat": 1})]
        steered = client.post(f"/games/matches/{match['id']}/companion-move", json={"version": 1, "token": 0})
        wrong_game = act(client, match, {"cell": 0})
        tictactoe = client.post("/games/matches", json={"game": "tic-tac-toe", "companion": "aarav",
                                                        "difficulty": "easy", "request_id": uuid4().hex}).json()
        wrong_way_round = roll(client, tictactoe)
        after = read(client, match)
    for response in (*forged, *extra, steered):
        assert response.status_code == 422 and response.json()["code"] == "validation_error", response.text
    for response in (wrong_game, wrong_way_round):
        assert response.status_code == 422 and response.json()["code"] == "invalid_move"
    assert after["version"] == 1 and after["moves"] == [] and dice.rolled == 0


def test_a_capture_is_scored_by_the_server(local_client, dice):
    dice.queue = [3]
    with local_client() as client:
        # Blue starts 26 squares after red, so blue's 30 and red's 4 are the same square.
        match = arrange(client, create(client), tokens=[[1, YARD, YARD, YARD], [30, YARD, YARD, YARD]])
        match = move(client, roll(client, match).json(), 0).json()
    event = match["moves"][-1]["action"]
    assert event["captured"] == [{"seat": 1, "token": 0}] and event["bonus"] == ["capture"]
    assert match["position"]["tokens"] == [[4, YARD, YARD, YARD], [YARD] * 4] and match["turn"] == "human"
    assert match["position"]["stats"][0]["captures"] == match["position"]["stats"][1]["lost"] == 1
    assert match["reaction"]["event"] == "ludo_captured" and match["reaction"]["companion"] == "aarav"


# --- Companion turns ---------------------------------------------------------------

def test_companions_play_until_it_is_the_users_turn(local_client, dice):
    dice.queue = [1, 6, 3, 2]
    with local_client() as client:
        match = roll(client, create(client, "aarav", "maa")).json()
        played = companions(client, match).json()
        repeat = companions(client, match)
        mine = companions(client, played)
    # Aarav: six, token out, three, token on. Maa: two, nothing to move.
    assert [(seat, action["type"], action["value"]) for _, seat, action in
            [(m["seq"], m["seat"], m["action"]) for m in played["moves"]]] == [
        (0, "roll", 1), (1, "roll", 6), (1, "move", 6), (1, "roll", 3), (1, "move", 3), (2, "roll", 2)]
    assert played["turn"] == "human" and played["version"] == match["version"] + 1
    assert played["position"]["tokens"][1].count(3) == 1
    assert repeat.json()["replayed"] is True and repeat.json()["version"] == played["version"]
    assert mine.status_code == 409 and mine.json()["code"] == "not_companion_turn" and dice.rolled == 4


def test_a_companion_can_start_and_any_seat_can_be_drawn(local_client, monkeypatch):
    class Last(Random):
        def choice(self, seq):
            return seq[-1]

    with local_client() as client:
        opened = create(client, "aarav", "maa", first="companion")
        monkeypatch.setattr(service, "new_rng", Last)
        drawn = create(client, "aarav", "maa", "papa", first="random")
        early = roll(client, opened)
    assert opened["position"]["turn"] == 1 and opened["turn"] == "companion"
    assert drawn["position"]["turn"] == 3 and drawn["turn"] == "companion"
    assert early.status_code == 409 and early.json()["code"] == "not_your_turn"


def test_one_request_plays_a_bounded_number_of_steps(local_client, dice, monkeypatch):
    # Sixes, then fives: plenty of steps before the user's next turn.
    monkeypatch.setattr(service, "COMPANION_STEPS", 3)
    with local_client() as client:
        match = roll(client, create(client, "aarav", "maa", "papa")).json()
        dice.rest = 6
        first = companions(client, match).json()
        left_mid_turn = read(client, match)
        second = companions(client, first).json()
    assert len(first["moves"]) == 4 and first["turn"] == "companion"
    assert (left_mid_turn["position"]["phase"], left_mid_turn["position"]["dice"]) == ("move", 6) or (
        left_mid_turn["position"]["phase"] == "roll")
    assert second["version"] == first["version"] + 1 and len(second["moves"]) == 7


def test_gameplay_makes_no_model_calls(local_client, fake_models):
    with local_client() as client:
        match = create(client, "aarav", "maa")
        for _ in range(6):
            match = roll(client, match).json()
            match = companions(client, match).json()
        client.get("/games/stats?game=ludo")
    assert fake_models["chat"].invoke.call_count == 0


# --- Retries, stale versions and concurrency ----------------------------------------

def test_a_retried_roll_returns_the_committed_die(local_client, dice):
    dice.queue = [6, 2]
    with local_client() as client:
        match = create(client)
        first = roll(client, match, action_id="roll-action-1")
        retry = roll(client, match, action_id="roll-action-1")
        reroll = roll(client, match)
    assert first.json()["position"]["dice"] == retry.json()["position"]["dice"] == 6
    assert retry.json()["replayed"] is True and retry.json()["version"] == first.json()["version"]
    assert reroll.status_code == 409 and reroll.json()["code"] == "version_conflict"
    assert reroll.json()["match"]["position"]["dice"] == 6 and dice.rolled == 1


def test_a_retried_token_move_is_applied_once(local_client, dice):
    dice.queue = [6]
    with local_client() as client:
        match = roll(client, create(client)).json()
        first = move(client, match, 0, action_id="move-action-1").json()
        retry = move(client, match, 0, action_id="move-action-1").json()
        stale = move(client, match, 1)
    assert retry["replayed"] is True and retry["position"] == first["position"]
    assert stale.status_code == 409 and stale.json()["code"] == "version_conflict"
    assert stale.json()["match"]["position"]["tokens"][0] == [0, YARD, YARD, YARD]


def test_a_reused_action_outside_the_recent_window_changes_nothing(local_client, dice, monkeypatch):
    monkeypatch.setattr(GAMES["ludo"], "event_window", 2, raising=False)
    with local_client() as client:
        match = roll(client, create(client), action_id="first-roll").json()
        match = companions(client, match).json()
        match = companions(client, roll(client, match).json()).json()
        before = len(stored(client, match))
        reused = roll(client, match, action_id="first-roll")
        after, count = read(client, match), len(stored(client, match))
    assert len(match["moves"]) >= 2 and reused.status_code == 409
    assert count == before and after["version"] == match["version"]


@pytest.fixture
def slow_loads(monkeypatch):
    """Hold every request after it reads the match, so concurrent requests overlap."""
    original = repository.latest_moves

    async def slow(db, match_id, limit):
        rows = await original(db, match_id, limit)
        await asyncio.sleep(0.2)
        return rows

    monkeypatch.setattr(repository, "latest_moves", slow)


def both(call):
    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(call, range(2)))


def test_two_tabs_rolling_at_once_commit_one_die(local_client, dice, slow_loads):
    dice.queue = [6, 5]
    with local_client() as client:
        match = create(client)
        results = both(lambda _: roll(client, match))
        latest = read(client, match)
    assert sorted(result.status_code for result in results) == [200, 409]
    winner = next(result for result in results if result.status_code == 200).json()
    loser = next(result for result in results if result.status_code == 409).json()
    assert loser["code"] == "version_conflict" and loser["match"]["version"] == winner["version"] == 2
    assert latest["position"] == winner["position"] and len(latest["moves"]) == 1


def test_a_double_clicked_roll_commits_one_die(local_client, dice, slow_loads):
    dice.queue = [6, 5]
    with local_client() as client:
        match = create(client)
        results = both(lambda _: roll(client, match, action_id="double-click"))
        latest = read(client, match)
    assert [result.status_code for result in results] == [200, 200]
    assert sorted(result.json()["replayed"] for result in results) == [False, True]
    assert results[0].json()["moves"][0]["action"] == results[1].json()["moves"][0]["action"]
    assert latest["version"] == 2 and len(latest["moves"]) == 1


def test_two_tabs_moving_different_tokens_move_one(local_client, dice, slow_loads):
    dice.queue = [6]
    with local_client() as client:
        match = roll(client, create(client)).json()
        results = both(lambda token: move(client, match, token))
        latest = read(client, match)
    assert sorted(result.status_code for result in results) == [200, 409]
    assert latest["position"]["tokens"][0].count(0) == 1 and len(latest["moves"]) == 2


def test_two_tabs_advancing_companions_play_one_turn(local_client, dice, slow_loads):
    with local_client() as client:
        match = roll(client, create(client)).json()
        results = both(lambda _: companions(client, match))
        latest = read(client, match)
    assert 200 in {result.status_code for result in results} <= {200, 409}
    assert latest["version"] == match["version"] + 1 and [item["seat"] for item in latest["moves"]] == [0, 1]


# --- Recovery and lifecycle -----------------------------------------------------------

def test_a_committed_roll_survives_a_backend_restart(local_client, dice):
    dice.queue = [6]
    with local_client() as client:
        match = roll(client, create(client, "ananya", "kabir")).json()
    with local_client() as client:
        restored = read(client, match)
        saved = client.get("/games/matches?view=saved").json()["items"]
        rerolled = roll(client, restored)
        moved = move(client, restored, 3)
    assert (restored["position"]["phase"], restored["position"]["dice"]) == ("move", 6)
    assert restored["legal_moves"] == match["legal_moves"] and restored["moves"] == match["moves"]
    assert saved[0]["id"] == match["id"] and saved[0]["position"]["dice"] == 6
    assert rerolled.status_code == 409 and rerolled.json()["code"] == "move_first"
    assert moved.status_code == 200 and dice.rolled == 1


def test_a_companion_turn_resumes_after_a_backend_restart(local_client, dice, monkeypatch):
    monkeypatch.setattr(service, "COMPANION_STEPS", 1)
    with local_client() as client:
        match = roll(client, create(client)).json()
        dice.queue = [6, 2]
        halfway = companions(client, match).json()
    assert (halfway["turn"], halfway["position"]["phase"], halfway["position"]["dice"]) == ("companion", "move", 6)
    monkeypatch.setattr(service, "COMPANION_STEPS", 24)
    with local_client() as client:
        restored = read(client, match)
        finished = companions(client, restored).json()
    assert restored["position"] == halfway["position"]
    # The saved six is played, not rolled again, and earns the second roll.
    assert [item["action"]["value"] for item in finished["moves"]] == [1, 6, 6, 2, 2]
    assert finished["turn"] == "human" and finished["position"]["tokens"][1].count(2) == 1


def test_pause_keeps_the_die_and_stops_companions(local_client, dice):
    dice.queue = [6]
    with local_client() as client:
        match = roll(client, create(client)).json()
        paused = client.post(f"/games/matches/{match['id']}/pause").json()
        blocked = move(client, paused, 0)
        resumed = client.post(f"/games/matches/{match['id']}/resume").json()
        moved = move(client, resumed, 0)
        waiting = roll(client, moved.json()).json()
        # The next roll moves the only token out, so move it and leave the turn with Aarav.
        waiting = move(client, waiting, 0).json()
        held = client.post(f"/games/matches/{match['id']}/pause").json()
        companion = companions(client, held)
    assert paused["status"] == "paused" and paused["legal_moves"] == [] and paused["position"]["dice"] == 6
    assert blocked.status_code == 409 and blocked.json()["code"] == "match_paused"
    assert resumed["position"]["dice"] == 6 and resumed["legal_moves"] == match["legal_moves"]
    assert moved.status_code == 200 and waiting["turn"] == "companion"
    assert companion.status_code == 409 and companion.json()["code"] == "match_paused"
    assert len(companion.json()["match"]["moves"]) == len(held["moves"])


def test_abandoned_matches_accept_nothing_and_are_not_losses(local_client):
    with local_client() as client:
        match = roll(client, create(client, "aarav", "maa")).json()
        ended = client.post(f"/games/matches/{match['id']}/abandon").json()
        attempts = [roll(client, ended), companions(client, ended), client.post(f"/games/matches/{match['id']}/resume"),
                    client.post(f"/games/matches/{match['id']}/pause")]
        stats = client.get("/games/stats?game=ludo").json()
    assert ended["status"] == "abandoned" and ended["turn"] is None and ended["outcome"] is None
    assert all(response.status_code == 409 and response.json()["code"] == "match_finished" for response in attempts)
    assert (stats["completed"], stats["losses"], stats["abandoned"], stats["by_companion"]) == (0, 0, 1, [])


def test_restart_keeps_the_table_and_passes_the_first_turn_on(local_client):
    with local_client() as client:
        match = create(client, {"companion": "aarav", "difficulty": "hard"}, "maa", "papa", difficulty="easy",
                       colour="green")
        body = {"request_id": "ludo-restart-1"}
        fresh = client.post(f"/games/matches/{match['id']}/restart", json=body).json()
        repeat = client.post(f"/games/matches/{match['id']}/restart", json=body).json()
        harder = client.post(f"/games/matches/{fresh['id']}/restart",
                             json={"request_id": "ludo-restart-2", "difficulty": "hard", "first": "human"}).json()
        old = read(client, match)
    assert fresh["id"] != match["id"] and fresh["previous_match_id"] == match["id"]
    assert fresh["participants"] == match["participants"]
    assert fresh["position"]["levels"] == match["position"]["levels"] == [None, "hard", "easy", "easy"]
    assert (match["position"]["turn"], fresh["position"]["turn"]) == (0, 1) and fresh["difficulty"] == "mixed"
    assert repeat["id"] == fresh["id"] and old["status"] == "abandoned"
    assert harder["position"]["levels"] == [None, "hard", "hard", "hard"] and harder["position"]["turn"] == 0
    assert harder["difficulty"] == "hard"


# --- Ownership and eligibility -----------------------------------------------------------

def test_a_deleted_table_is_gone_for_every_companion(local_client, dice):
    dice.queue = [6]
    with local_client() as client:
        match = roll(client, create(client, "aarav", "maa")).json()
        deleted = client.delete(f"/games/matches/{match['id']}")
        stopped = [read(client, match).get("code"), move(client, match, 0).json()["code"],
                   companions(client, match).json()["code"]]
        stats = client.get("/games/stats?game=ludo").json()
    assert deleted.status_code == 200 and stopped == ["not_found"] * 3
    assert (stats["in_progress"], stats["by_companion"]) == (0, [])


def test_other_accounts_cannot_see_or_change_a_ludo_match(local_client):
    with local_client("owner") as client:
        match = roll(client, create(client)).json()
    with local_client("intruder") as client:
        attempts = [client.get(f"/games/matches/{match['id']}"), roll(client, match), move(client, match, 0),
                    companions(client, match),
                    *(client.post(f"/games/matches/{match['id']}/{verb}") for verb in ("pause", "resume", "abandon")),
                    client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex}),
                    client.post(f"/games/matches/{match['id']}/chat", json={"message": "hi"})]
        saved = client.get("/games/matches?view=saved").json()["items"]
        stats = client.get("/games/stats?game=ludo").json()
    with local_client(user_id=None) as client:
        signed_out = [roll(client, match), companions(client, match), client.get(f"/games/matches/{match['id']}")]
    assert all(response.status_code == 404 for response in attempts)
    assert saved == [] and stats["in_progress"] == 0
    assert all(response.status_code == 401 for response in signed_out)
    with local_client("owner") as client:
        assert read(client, match)["version"] == match["version"]


def test_the_adult_rule_covers_every_seat(local_client):
    with local_client() as client:
        assert client.put("/profile", json=ADULT).status_code == 200
        match = create(client, "aarav", "kiara")
        assert client.put("/profile", json=MINOR).status_code == 200
        blocked = [roll(client, match), companions(client, match),
                   client.post(f"/games/matches/{match['id']}/restart", json={"request_id": uuid4().hex})]
        client.post(f"/games/matches/{match['id']}/pause")
        blocked.append(client.post(f"/games/matches/{match['id']}/resume"))
        viewed, ended = read(client, match), client.post(f"/games/matches/{match['id']}/abandon")
    assert [response.status_code for response in blocked] == [403] * 4
    assert viewed["moves"] == [] and ended.status_code == 200


# --- Results ------------------------------------------------------------------------------

@pytest.fixture
def unlimited(monkeypatch):
    monkeypatch.setattr(service.settings, "rate_limits_enabled", False)


@pytest.mark.parametrize("cast", [("aarav",), ("aarav", "maa"), ("aarav", "maa", "papa")])
def test_whole_matches_reach_a_full_ranking(local_client, unlimited, monkeypatch, cast):
    rng = Random(len(cast))
    monkeypatch.setattr(service, "roll_die", lambda: rng.randint(1, 6))
    with local_client() as client:
        match = finish(client, create(client, *cast, difficulty="hard"))
        steps = stored(client, match)
        closed = [roll(client, match), companions(client, match), client.post(f"/games/matches/{match['id']}/pause")]
        stats = client.get("/games/stats?game=ludo").json()
        recent = client.get("/games/matches?view=recent&game=ludo").json()["items"]
    ranking = match["position"]["ranking"]
    assert match["status"] == "completed" and match["completed_at"] and match["legal_moves"] == []
    assert sorted(ranking) == list(range(len(cast) + 1)) and match["position"]["phase"] == "over"
    assert match["winner"] == ("human" if ranking[0] == 0 else "companion")
    assert match["outcome"] == ("win" if ranking[0] == 0 else "loss")
    assert all(match["position"]["tokens"][seat] == [HOME] * 4 for seat in ranking[:-1])
    assert all(response.status_code == 409 and response.json()["code"] == "match_finished" for response in closed)
    # One match counts once, whatever the size of the table.
    assert stats["completed"] == stats["wins"] + stats["losses"] == 1 and stats["draws"] == 0
    assert [item["played"] for item in stats["by_companion"]] == [1] * len(cast)
    assert stats["by_difficulty"][0]["played"] == 1 and recent[0]["id"] == match["id"]
    # Steps are numbered without gaps, and replaying them from the start gives the stored position.
    assert [seq for seq, _, _ in steps] == list(range(1, len(steps) + 1))
    engine = GAMES["ludo"]
    state = engine.start(0, colour="red", levels=(None, *["hard"] * len(cast)))
    for _, seat, action in steps:
        played = engine.play(state, seat, Roll(action["value"]) if action["type"] == "roll"
                             else MoveToken(action["token"]))
        assert played.event == action
        state = played.state
    assert engine.view(state) == match["position"]


def test_the_table_plays_on_after_the_user_finishes(local_client, dice, unlimited, monkeypatch):
    with local_client() as client:
        match = arrange(client, create(client, "aarav", "maa"),
                        tokens=[[HOME, HOME, HOME, 55], [40, YARD, YARD, YARD], [30, YARD, YARD, YARD]])
        won = move(client, roll(client, match).json(), 3).json()
        early = roll(client, won)
        rng = Random(3)
        monkeypatch.setattr(service, "roll_die", lambda: rng.randint(1, 6))
        ended = finish(client, won)
    assert won["status"] == "active" and won["position"]["ranking"] == [0] and won["turn"] == "companion"
    assert won["moves"][-1]["action"]["place"] == 1 and won["reaction"]["event"] == "ludo_user_finished"
    assert early.status_code == 409 and early.json()["code"] == "not_your_turn"
    assert ended["status"] == "completed" and ended["outcome"] == "win" and ended["position"]["ranking"][0] == 0
    assert all(item["seat"] != 0 for item in ended["moves"] if item["seq"] > won["moves"][-1]["seq"])


def test_finishing_second_is_a_loss_with_the_winner_speaking(local_client, dice):
    with local_client() as client:
        match = arrange(client, create(client, "aarav", "maa"), ranking=[2],
                        tokens=[[HOME, HOME, HOME, 55], [3, YARD, YARD, YARD], [HOME] * 4])
        ended = move(client, roll(client, match).json(), 3).json()
    assert ended["status"] == "completed" and ended["position"]["ranking"] == [2, 0, 1]
    assert (ended["winner"], ended["outcome"]) == ("companion", "loss")
    assert ended["reaction"]["event"] == "companion_won" and ended["reaction"]["companion"] == "maa"


def test_tic_tac_toe_and_ludo_statistics_stay_apart(local_client):
    with local_client() as client:
        create(client, "aarav", "maa", "papa")
        ludo = client.get("/games/stats?game=ludo").json()
        default = client.get("/games/stats").json()
    assert (ludo["game"], ludo["in_progress"]) == ("ludo", 1)
    assert (default["game"], default["in_progress"]) == ("tic-tac-toe", 0)


# --- Table chat ------------------------------------------------------------------------

def test_table_chat_reaches_the_companion_asked_for(local_client, dice, fake_models):
    dice.queue = [6]
    with local_client() as client:
        match = create(client, {"companion": "aarav", "difficulty": "hard"}, "maa", difficulty="easy")
        match = move(client, roll(client, match).json(), 0).json()
        path = f"/games/matches/{match['id']}/chat"
        default = client.post(path, json={"message": "Nice?", "turn_id": "ludo-chat-1"})
        prompt_aarav = str(fake_models["chat"].invoke.call_args)
        maa = client.post(path, json={"message": "Nice?", "companion": "maa", "turn_id": "ludo-chat-2"})
        prompt_maa = str(fake_models["chat"].invoke.call_args)
        absent = client.post(path, json={"message": "Nice?", "companion": "papa"})
        unknown = client.post(path, json={"message": "Nice?", "companion": "nobody"})
        after = read(client, match)
    assert default.status_code == maa.status_code == 200, default.text + maa.text
    assert "Game: Ludo against the user and Maa, difficulty Hard." in prompt_aarav
    assert "You are Aarav and play green; the user plays red, Maa plays blue." in prompt_aarav
    assert "the user rolled a 6; the user brought a token out" in prompt_aarav
    assert "red has 0 home, 0 in its home lane, 1 on the track and 3 in the yard" in prompt_aarav
    assert "You are Maa" in prompt_maa and "difficulty Easy." in prompt_maa
    assert absent.status_code == 422 and absent.json()["code"] == "not_at_table" and unknown.status_code == 404
    assert after["version"] == match["version"] and after["chat"]["remaining"] == match["chat"]["remaining"] - 2


def test_reactions_use_the_profile_language(local_client, dice):
    dice.queue = [3]
    with local_client() as client:
        client.put("/profile", json={**ADULT, "preferred_language": "hindi"})
        match = arrange(client, create(client, "maa"), tokens=[[1, YARD, YARD, YARD], [30, YARD, YARD, YARD]])
        match = move(client, roll(client, match).json(), 0).json()
    assert match["reaction"]["language"] == "hindi" and match["reaction"]["event"] == "ludo_captured"
    assert any("ऀ" <= letter <= "ॿ" for letter in match["reaction"]["text"])


def test_a_reaction_names_the_step_it_is_about(local_client, dice):
    dice.queue = [3, 2, 1]   # Aarav captures the user's token and moves again, then Maa moves
    with local_client() as client:
        match = create(client, "aarav", "maa")
        assert match["reaction"]["seq"] is None
        match = arrange(client, match, turn=1, tokens=[[20, YARD, YARD, YARD], [4, YARD, YARD, YARD],
                                                       [30, YARD, YARD, YARD]])
        seen = companions(client, match).json()
    assert seen["reaction"]["event"] == "ludo_capture_user"
    about = next(step for step in seen["moves"] if step["seq"] == seen["reaction"]["seq"])
    assert about["seat"] == 1 and about["action"]["captured"] == [{"seat": 0, "token": 0}]
    assert about["seq"] < seen["moves"][-1]["seq"]


def test_responses_carry_no_randomness_internals(local_client):
    with local_client() as client:
        match = roll(client, create(client)).json()
    assert set(match["position"]) == {"rules", "colours", "levels", "tokens", "turn", "phase", "dice", "sixes",
                                      "ranking", "stats", "legal_tokens"}
    assert not any(word in str(match) for word in ("seed", "rng", "random"))
