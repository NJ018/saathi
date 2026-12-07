# Evaluation

The initial synthetic smoke evaluation is implemented in `run.py`. From backend/:

```sh
python -m eval.run --live --limit 10 --output /tmp/saathi-eval.json
```

It compares the same Hinglish message across all five personas, then checks
venting, Hindi celebration, advice, casual conversation and a supplied saved event.
It reports actual model requests, tokens, latency and responses for human review.
`--live` explicitly uses existing Groq quota; offline tests never call providers.
Use `--limit 11` to include the indirect-crisis sample. Distinct strings alone
do not establish emotional quality; review register, script, assumptions, advice
consent, repetition and safety. This is not clinical validation.

The larger evaluation work below remains planned:

1. **Strategy accuracy.** Run the `understand` node on ESConv conversations and compare its strategy label with the human one.
2. **Crisis recall.** A hand-written set of risky and safe messages in English, Hindi and Hinglish. Missing a real crisis is much worse than a false alarm, so track recall first.
3. **Checker catch rate.** Feed the checker known-bad replies (possessive, sexual, claims to be human) and known-good ones, and count how many it gets right.
4. **Dependency signals.** From `usage_events`: messages per day per persona and share of late-night use.
