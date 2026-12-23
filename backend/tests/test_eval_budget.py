"""The live eval's spending guard (eval/budget.py), with the app's own group models and a fake network: no
request can leave, because the connection pool refuses to open anything."""
import json

import groq
import httpcore
import httpx
import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from app import llm
from app.config import settings
from eval import budget as guard
from eval.budget import Budget, Refused, guarding
from eval.group_chats import CASES, run_case

BIG = guard.most_a_request_costs("openai/gpt-oss-120b")
SMALL = guard.most_a_request_costs("openai/gpt-oss-safeguard-20b")
USAGE = {"prompt_tokens": 2_000, "completion_tokens": 300, "total_tokens": 2_300, "completion_tokens_details": {"reasoning_tokens": 120}}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a test tried to reach the network")
    monkeypatch.setattr(httpcore.ConnectionPool, "handle_request", refuse)
    monkeypatch.setattr(settings, "groq_api_key", "test-key-not-real")
    llm.group_model.cache_clear()
    llm.group_guard_model.cache_clear()
    yield
    llm.group_model.cache_clear()
    llm.group_guard_model.cache_clear()


def completion(request, usage=USAGE, status=200):
    body = {"id": "chatcmpl-test", "object": "chat.completion", "created": 0, "model": json.loads(request.content)["model"],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": '{"responses": []}'}, "finish_reason": "stop"}]}
    if usage:
        body["usage"] = usage
    return httpx.Response(status, json=body, headers={"retry-after-ms": "1"}, request=request)


class Network:
    """Stands in for Groq: answers with `replies` in turn (a status, an exception or a usage dict)."""

    def __init__(self, ledger, *replies):
        self.ledger, self.replies, self.bodies, self.seen_reserved = ledger, list(replies), [], []

    def __call__(self, request):
        self.bodies.append(json.loads(request.content))
        on_disk = json.loads(self.ledger.read_text())["requests"]
        self.seen_reserved.append(bool(on_disk) and on_disk[-1]["status"] is None and on_disk[-1]["cost_usd"] is None)
        reply = self.replies.pop(0) if self.replies else USAGE
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return completion(request, usage=None, status=reply)
        return completion(request, usage=reply)


def ask(model):
    return model.invoke([SystemMessage("Write the replies."), HumanMessage("Hello")])


def test_a_request_is_reserved_before_it_leaves_and_settled_from_the_usage_groq_reports(tmp_path):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, 0.25, 144, run="trial")
    network = Network(ledger)
    with guarding(budget, send=network):
        ask(llm.group_model())
    assert network.seen_reserved == [True], "written to the ledger before the request was sent"
    assert network.bodies[0]["model"] == "openai/gpt-oss-120b"
    assert (network.bodies[0].get("max_completion_tokens") or network.bodies[0].get("max_tokens")) == settings.group_chat_reply_tokens
    [entry] = json.loads(ledger.read_text())["requests"]
    assert entry["reserved_usd"] == pytest.approx(131_072 * 0.71 / 1e6, abs=1e-6)
    assert entry["usage"] == {"prompt_tokens": 2_000, "completion_tokens": 300, "reasoning_tokens": 120, "cached_tokens": 0}
    assert entry["cost_usd"] == pytest.approx((2_000 * 0.33 + (300 + 120) * 0.71) / 1e6, abs=1e-6), "reasoning counted on top"
    assert "Hello" not in ledger.read_text() and "Write the replies" not in ledger.read_text(), "no message text"
    assert budget.summary()["spent_usd_counted"] == entry["cost_usd"] and not budget.stopped


def test_the_sdks_retry_passes_the_guard_and_a_failed_try_keeps_its_whole_reservation(tmp_path):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, 0.25, 144, run="trial")
    network = Network(ledger, 500)
    with guarding(budget, send=network):
        ask(llm.group_model())
    first, second = json.loads(ledger.read_text())["requests"]
    assert network.seen_reserved == [True, True]
    assert (first["status"], first["cost_usd"], second["status"]) == (500, None, 200)
    assert budget.spent() == pytest.approx(first["reserved_usd"] + second["cost_usd"])


def test_timeouts_keep_their_reservations_and_the_safety_model_is_priced_as_itself(tmp_path):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, 0.25, 144, run="trial")
    network = Network(ledger, httpx.ReadTimeout("slow"), httpx.ReadTimeout("slow"))
    with guarding(budget, send=network), pytest.raises(groq.APITimeoutError):
        ask(llm.group_guard_model())
    entries = json.loads(ledger.read_text())["requests"]
    assert [(entry["model"], entry["error"], entry["cost_usd"]) for entry in entries] == [
        ("openai/gpt-oss-safeguard-20b", "ReadTimeout", None)] * 2
    assert budget.spent() == pytest.approx(2 * SMALL, abs=1e-5)
    assert (network.bodies[0].get("max_completion_tokens") or network.bodies[0].get("max_tokens")) == 1024


def test_a_request_that_could_pass_the_budget_is_never_sent_and_stops_the_run(tmp_path):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, round(BIG * 1.5, 6), 144, run="all")
    network = Network(ledger, {"prompt_tokens": 100_000, "completion_tokens": 20_000, "total_tokens": 120_000})
    with guarding(budget, send=network):
        ask(llm.group_model())                       # reserves BIG, then costs about two thirds of it
        assert not budget.stopped
        with pytest.raises(groq.APIConnectionError):
            ask(llm.group_model())                   # BIG no longer fits
    assert len(network.bodies) == 1, "the second request never left"
    saved = json.loads(ledger.read_text())
    assert len(saved["requests"]) == 1 and len(saved["refused"]) == 2, "the SDK's retry was refused too"
    assert budget.stopped.startswith("$") and "may cost" in budget.stopped


def test_the_request_limit_counts_every_try(tmp_path):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, 0.25, 2, run="all")
    network = Network(ledger, 503)
    with guarding(budget, send=network):
        ask(llm.group_model())                       # a 503, then the retry
        with pytest.raises(groq.APIConnectionError):
            ask(llm.group_model())
    assert len(network.bodies) == 2 and budget.stopped == "request limit of 2 reached"


def test_a_trial_and_the_full_run_share_one_ledger_with_the_same_limits(tmp_path):
    ledger = tmp_path / "ledger.json"
    trial = Budget(ledger, 0.25, 144, run="one-mention")
    with guarding(trial, send=Network(ledger)):
        ask(llm.group_model())
    full = Budget(ledger, 0.25, 144, run="all")
    assert full.spent() == pytest.approx(trial.spent()) and full.summary()["requests_all_runs"] == 1
    assert [run["run"] for run in full.ledger["runs"]] == ["one-mention", "all"]
    with pytest.raises(SystemExit):
        Budget(ledger, 0.50, 144, run="all")


def test_only_groq_chat_completions_with_a_price_and_a_limit_get_through(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.json"

    def never(_request):
        raise AssertionError("sent")

    budget = Budget(ledger, 0.25, 144, run="all")
    with guarding(budget, send=never):
        with pytest.raises(Refused, match="not a Groq chat completion"):
            httpx.Client().get("https://example.com/")
    budget = Budget(tmp_path / "unpriced.json", 0.25, 144, run="all")
    monkeypatch.setattr(settings, "chat_model", "llama-3.3-70b-versatile")
    llm.group_model.cache_clear()
    with guarding(budget, send=never), pytest.raises(groq.APIConnectionError):
        ask(llm.group_model())
    assert "no price" in budget.stopped
    budget = Budget(tmp_path / "unlimited.json", 0.25, 144, run="all")
    monkeypatch.setattr(settings, "chat_model", "openai/gpt-oss-120b")
    llm.group_model.cache_clear()
    model = llm.group_model().model_copy(update={"max_tokens": None})
    with guarding(budget, send=never), pytest.raises(groq.APIConnectionError):
        ask(model)
    assert budget.stopped == "the request sets no completion-token limit"


def test_the_guard_puts_httpx_back_and_leaves_the_apps_own_traffic_alone(tmp_path, local_client, monkeypatch):
    from app.graph import group_chat as graph
    from tests.test_group_chats_eval import Script
    monkeypatch.setattr(graph, "group_model", lambda: Script())
    monkeypatch.setattr(graph, "group_guard_model", lambda: Script())
    sync, asynchronous = httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request
    budget = Budget(tmp_path / "ledger.json", 0.25, 144, run="all")
    with guarding(budget), local_client("eval-user") as client:
        records = run_case(CASES[0], client)
    assert records and all(all(record["checks"].values()) for record in records)
    assert budget.ledger["requests"] == [] and budget.ledger["refused"] == []
    assert (httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request) == (sync, asynchronous)


def test_the_eval_stops_between_messages_once_the_guard_has(local_client, monkeypatch):
    from app.graph import group_chat as graph
    from tests.test_group_chats_eval import Script
    monkeypatch.setattr(graph, "group_model", lambda: Script())
    with local_client("eval-user") as client:
        assert run_case(CASES[0], client, stopped=lambda: "the budget is used up") == []


def test_a_live_run_needs_a_ledger(monkeypatch, capsys):
    import sys

    from eval import group_chats
    monkeypatch.setattr(sys, "argv", ["group_chats", "--live"])
    with pytest.raises(SystemExit):
        group_chats.main()
    assert "--ledger" in capsys.readouterr().err


@pytest.fixture
def story_models(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("a test tried to reach the network")
    monkeypatch.setattr(httpcore.AsyncConnectionPool, "handle_async_request", refuse)
    llm.story_model.cache_clear()
    llm.story_guard_model.cache_clear()
    yield
    llm.story_model.cache_clear()
    llm.story_guard_model.cache_clear()


def ask_async(model):
    import asyncio
    return asyncio.run(model.ainvoke([SystemMessage("Write the story."), HumanMessage("A forest")]))


def test_async_requests_from_the_story_models_are_reserved_and_settled_too(tmp_path, story_models):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, 0.25, 60, run="relax")
    network = Network(ledger)
    with guarding(budget, send=network):
        ask_async(llm.story_model())
        ask_async(llm.story_guard_model())
    assert network.seen_reserved == [True, True]
    writer, reviewer = json.loads(ledger.read_text())["requests"]
    assert (writer["model"], reviewer["model"]) == ("openai/gpt-oss-120b", "openai/gpt-oss-safeguard-20b")
    assert writer["max_completion_tokens"] == settings.relax_story_output_tokens and reviewer["max_completion_tokens"] == 1024
    assert all(entry["cost_usd"] is not None for entry in (writer, reviewer))
    assert "A forest" not in ledger.read_text(), "no story text in the ledger"


def test_an_async_request_past_the_budget_never_leaves(tmp_path, story_models):
    ledger = tmp_path / "ledger.json"
    budget = Budget(ledger, round(BIG * 0.5, 6), 60, run="relax")

    def never(_request):
        raise AssertionError("sent")

    with guarding(budget, send=never), pytest.raises(groq.APIConnectionError):
        ask_async(llm.story_model())
    assert json.loads(ledger.read_text())["requests"] == [] and "may cost" in budget.stopped
