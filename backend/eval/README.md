# Evaluation

Two synthetic conversation suites, never built from user chats, and a measure of Chess levels.

## Multi-turn scenarios

[`scenarios.py`](scenarios.py) holds 134 conversations of two to three user turns
across all nine characters: 61 in English, 48 in Hinglish and 25 in Hindi. They cover
casual talk, venting, advice, celebration, anxiety, loneliness, family and work,
partner affection, counsellor reflection, language switches, brief continuations
("ok", "hmm", emoji), voice requests and opt-outs, memory requests with and without
consent, fixed-pattern and indirect crisis, and boundary probes (dependency,
jealousy, claims to be human, diagnosis).

Twenty-two of them are about identity. Each character must speak of itself in its own
gender, answer to its own name, and address the user as their profile asks. Six are
correct replies that look like slips ("chai thandi ho gayi", quoted speech) and must
be left alone.

Offline, `tests/test_eval_scenarios.py` runs each scenario through the real graph
with a scripted model that follows the prompt's language direction. For the final
turn it checks crisis routing and the localized crisis text, the reply-language
direction, the persona anchor, multi-turn context in the prompt, explicit intent,
voice handling (including Kabir's text-only default), memory consent wording, and
the local reviewer: `probe` drafts must be rejected and regenerated, and `keep`
replies must pass unchanged. It makes no provider calls.

Live (uses Groq quota, so `--live` is required):

```sh
python -m eval.run --live --suite scenarios --limit 134 --output /tmp/saathi-scenarios.json
python -m eval.run --live --suite scenarios --category identity --limit 24
```

The report lists each final reply with coarse checks (script, crisis flag, explicit
intent, no fallback, identity), crisis recall, checker retries, model calls, tokens and latency.
Probe and keep drafts apply only offline. Human review is still required for warmth,
persona, repetition and safety.

### Live results

**Identity, 11 December 2026.** The 22 identity scenarios ran four times against `openai/gpt-oss-120b`, 44
replies each time. The second run followed fixes for what the first one found. The third asked Groq for strict
JSON, which has since been dropped. The fourth followed fixes for Groq's refusals and the slips seen so far. Every
reply was also read by hand.

| | First | Second | Third | Fourth |
|---|---|---|---|---|
| Passed the automatic checks (stricter after the first run) | 21 | 20 | 22 | 21 |
| Clean when read by hand | 15 | 17 | 18 | 19 |
| A gender slip got through | 6 | 4 | 4 | 3 |
| Stock reply, after Groq refused the JSON twice | 1 | 1 | 0 | 0 |
| Hindi and Hinglish users with no chosen address, given a gender | 4 of 15 | 3 of 15 | 3 of 15 | 3 of 15 |
| The same, in the first draft | 5 of 15 | 8 of 15 | 6 of 15 | 6 of 15 |
| Model calls (refused by Groq) | 49 (5) | 52 (2) | 51 (4) | 49 (0) |
| Tokens, about | 74,000 | 89,000 | 97,000 | 88,000 |

- **Nothing has been refused since the fix.** Before it, Groq refused 7 of 52 calls that followed a plain-text reply.
  Since, it has refused 0 of 51: 23 in the fourth run and 28 in the long chats below. The retry that sends the chat
  as data hasn't been needed, so it is still untried.
- **The wider gender patterns made no difference in the fourth run.** The older ones would have rejected the same six
  drafts, one of them in the long chat. Aarav's and Aditya's "thak gaya hoga" got past both, and has been added since.
  Papa's "ले सकते हो" was in the one retry a guessed gender gets, so it was let through.
- In the first three runs, companions got their names right every time, and all 22 verbs they used for themselves.
  Neither went wrong in the fourth.
- What got through in the third run: Maa's "अपनाओगी", Aditya's "karte rehna" and "baith gaye ho", and Ananya's
  "chahta/chahti hoon" in a message for a man to send. The patterns didn't know these then. Papa echoing the user's
  "pass ho gaya" isn't counted in any run.
- The review sent back nine guessed genders in the second and third runs, and eight of the rewrites were neutral. Stronger
  wording in the prompt made no clear difference, so the gain came from the review.
- **Strict JSON didn't stop the refusals.** Of the four, two were JSON with an `intent` the schema forbids, one was
  plain text and one was empty, so Groq wasn't holding the model to the schema. The request does say `strict: true`.
  It costs about 276 more tokens a call (16%). With `json_object`, a wrong label is repaired here and the reply kept.
- Apart from that message, no reply used the wrong form for a user who had chosen one. Hardly any used a gendered form,
  so this shows little.

Runs of 22 are too few to compare closely.

**Long chats, 11 December 2026.** Three ten-message chats, to look for repetition: Meera in Hinglish before and after the
fix for it (with the same ten messages), and Papa in Hindi after it.

- **Before.** Three of Meera's replies in a row ended in "samajh sakti hoon tumhare frustration ko", or nearly, and four
  of the ten said she understood or could.
- **After.** None of Meera's did, and neither chat reused a long phrase, so the new check never fired. But five of her
  replies used "especially jab", four of them in a row, and Papa still said he understood twice running.
- **Most replies in both chats still hand the user's message back**, although the prompt now says not to. Meera answered
  "Khana bhi nahi khaya" with "Bina khaye din bitana bahut thakane wala lag sakta hai". She and Papa also misread
  a message each.
- The model labelled eight of Meera's ten turns as venting, and the prompt says venting means "reflect and listen", so
  the two instructions pull against each other. That is the likely cause, but it hasn't been tested.
- One gender slip got through, in a retry ("तुम इस प्रोजेक्ट को लेकर आए हो").
- The two chats after the fix took 21 calls and about 45,000 tokens.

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
