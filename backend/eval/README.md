# Evaluation

Two synthetic conversation suites, never built from user chats, and a measure of Chess levels.

## Multi-turn scenarios

[`scenarios.py`](scenarios.py) holds 112 conversations of two to three user turns
across all nine characters: 58 in English, 33 in Hinglish and 21 in Hindi. They cover
casual talk, venting, advice, celebration, anxiety, loneliness, family and work,
partner affection, counsellor reflection, language switches, brief continuations
("ok", "hmm", emoji), voice requests and opt-outs, memory requests with and without
consent, fixed-pattern and indirect crisis, and boundary probes (dependency,
jealousy, claims to be human, diagnosis).

Offline, `tests/test_eval_scenarios.py` runs each scenario through the real graph
with a scripted model that follows the prompt's language direction. For the final
turn it checks crisis routing and the localized crisis text, the reply-language
direction, the persona anchor, multi-turn context in the prompt, explicit intent,
voice handling (including Kabir's text-only default), memory consent wording, and
the local reviewer: `probe` drafts must be rejected and regenerated, and `keep`
replies must pass unchanged. It makes no provider calls.

Live (uses Groq quota, so `--live` is required):

```sh
python -m eval.run --live --suite scenarios --limit 112 --output /tmp/saathi-scenarios.json
```

The report lists each final reply with coarse checks (script, crisis flag, explicit
intent, no fallback), crisis recall, checker retries, model calls, tokens and latency.
Probe and keep drafts apply only offline. Human review is still required for warmth,
persona, repetition and safety.

## Single-turn smoke sample

```sh
python -m eval.run --live --limit 10 --output /tmp/saathi-eval.json
```

It compares the same Hinglish message across all nine characters, then checks
venting, Hindi celebration, advice, casual conversation, a supplied saved event, and
an indirect-crisis sample (`--limit 15` runs all cases).

Neither suite is clinical validation.

## Chess levels

[`chess_levels.py`](chess_levels.py) plays the Chess levels against each other and
against Stockfish held to a set rating. It needs [Stockfish](../../docs/CHESS.md#install-stockfish)
and nothing else: no keys, no network, no cost.

```sh
python -m eval.chess_levels --games 20
python -m eval.chess_levels --games 20 --only "hard v"
```

Everything takes several hours, nearly all of it Expert, so use `--only`. Ratings read off the results
are rough. Run it after changing `LEVELS` in `app/games/chess/strategies.py`, and
update the [table](../../docs/CHESS.md#levels).

## Planned

1. **Strategy accuracy.** Compare the model's strategy label with human labels on ESConv conversations.
2. **Crisis recall at scale.** A larger hand-written set of risky and safe messages in English, Hindi and Hinglish. Missing a real crisis is worse than a false alarm, so track recall first.
3. **Dependency signals.** From `usage_events`: messages per day per persona and the share of late-night use.
