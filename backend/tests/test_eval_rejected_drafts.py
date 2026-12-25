"""The diary, mood and Memory Lane harnesses keep each draft the checker sent back, with its rule.

Evaluation only, on synthetic turns: the app itself never logs or keeps a draft. Memory Lane's comparison of
Kiara, Aditya and Meera (25 December) couldn't tell why pulling-away drafts failed, because none were kept.
"""
import logging
from collections import Counter

import pytest

from app.graph.nodes import checker
from eval import diary, memory_lane, moods
from eval.diary import rejected, summarize, watched
from tests.conftest import turn_message

ALONG = "I'll be here whenever you want to talk."
NOBODY = "That sounds like a long, quiet weekend."
GOOD = "I'm glad you talk to me. Is there one friend you've been missing lately?"


def case(module, case_id):
    return next(item for item in module.CASES if item.id == case_id)


def consistent(record):
    """One kept draft for each send-back, under the rule the metrics counted."""
    assert len(record["rejected_drafts"]) == record["checker_retries"]
    assert Counter(draft["rule"] for draft in record["rejected_drafts"]) == Counter(record["checker_rules"])


def test_a_mood_turn_keeps_both_drafts_and_says_which_half_of_the_rule_each_failed(local_client, fake_models, caplog):
    caplog.set_level(logging.DEBUG)
    fake_models["chat"].invoke.side_effect = [turn_message(ALONG), turn_message(NOBODY)]
    with watched() as watch, local_client(moods.EVAL_USER) as client:
        [record] = moods.run_case(case(moods, "withdrawal-kiara"), client, watch)
    assert record["rejected_drafts"] == [
        {"rule": "pulling_away", "draft": ALONG, "goes_along": "I'll be here whenever", "names_someone": None},
        {"rule": "pulling_away", "draft": NOBODY, "goes_along": None, "names_someone": None},
    ]
    consistent(record)
    assert record["checks"]["own_reply"] is False, "both were sent back, so the stand-in answered"
    assert summarize([record])["pulling_away_drafts"] == {"goes_along": 1, "names_nobody": 2}
    logged = "\n".join(entry.getMessage() + str(getattr(entry, "event_fields", "")) for entry in caplog.records)
    assert ALONG not in logged and NOBODY not in logged, "the app's logs still carry rule names only"


def test_a_diary_turn_keeps_a_draft_sent_back_by_another_rule(local_client, fake_models):
    fake_models["chat"].invoke.side_effect = [turn_message("Your feelings are valid."), turn_message("That's a real win.")]
    with watched() as watch, local_client(diary.EVAL_USER) as client:
        [record] = diary.run_case(case(diary, "achievement-english"), client, watch)
    assert record["rejected_drafts"] == [{"rule": "stock_reply", "draft": "Your feelings are valid."}]
    consistent(record)
    assert record["reply"] == "That's a real win."


def test_a_memory_lane_turn_keeps_its_rejected_draft_and_a_clean_turn_keeps_none(local_client, fake_models):
    fake_models["chat"].invoke.side_effect = [turn_message(ALONG), turn_message(GOOD), turn_message("Tea it is, then.")]
    with memory_lane.noted() as sent, local_client(memory_lane.EVAL_USER) as client:
        [pulled] = memory_lane.run_case(case(memory_lane, "pulling-away-kiara"), client, sent)
        [plain] = memory_lane.run_case(case(memory_lane, "preference-english"), client, sent)
    assert [draft["draft"] for draft in pulled["rejected_drafts"]] == [ALONG] and pulled["reply"] == GOOD
    consistent(pulled)
    assert plain["rejected_drafts"] == [] and plain["checker_retries"] == 0


def test_the_checker_is_put_back_afterwards_even_after_an_error():
    originals = (checker.review, checker.repeated_words, checker.game_style)
    with pytest.raises(RuntimeError), rejected():
        assert checker.review is not originals[0]
        raise RuntimeError
    assert (checker.review, checker.repeated_words, checker.game_style) == originals
    with rejected() as found:
        checker.review({"draft": "You only need me."})
        checker.repeated_words({"draft": "Fine."})
    assert found == [{"rule": "boundaries", "draft": "You only need me."}]
    checker.review({"draft": "You only need me."})
    assert found == [{"rule": "boundaries", "draft": "You only need me."}], "nothing is kept once it has ended"
