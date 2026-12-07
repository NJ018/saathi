# Evaluation

Planned, not built yet.

1. **Strategy accuracy.** Run the `understand` node on ESConv conversations and compare its strategy label with the human one.
2. **Crisis recall.** A hand-written set of risky and safe messages in English, Hindi and Hinglish. Missing a real crisis is much worse than a false alarm, so track recall first.
3. **Checker catch rate.** Feed the checker known-bad replies (possessive, sexual, claims to be human) and known-good ones, and count how many it gets right.
4. **Dependency signals.** From `usage_events`: messages per day per persona and share of late-night use.
