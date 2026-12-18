# Love Talk

The user and their Partner companion (Kiara or Aditya) each choose between two answers to a romantic scenario without seeing the other's choice, then see both and talk it over. Nobody wins, nothing is scored or timed, there are no levels, and agreeing is never counted. The scenarios, their order, the reveal and every rule come from the server without a model. The partner's choice and explanation come from one chat turn, and the user's choice is never part of it. The game reuses Would You Rather's round, choice and privacy machinery ([Would You Rather](WOULD_YOU_RATHER.md)); everything a match shares with the other games is in [architecture](ARCHITECTURE.md#play-together-games).

## Status

- **Implemented.** Playable from Play Together with no Preview tag; the project owner approved removing it on 18 December. Every flow below is in the source.
- **Verified offline.** Backend and frontend tests with scripted model replies, locally and in CI, and a headless Chrome run against the tests' fake `/games` server ([results](HANDOFF.md#interactive-love-talk)).
- **Not yet production-ready.** No live model run, no manual play against the real backend, no real phone, Safari, Firefox or screen reader, and the shared PostgreSQL checks still open for every game. See [not done](#not-done-or-not-verified).

## Who plays

Only an adult and one Partner companion. The browser offers the partner the app already chose for the account (`partnerOf`, from the existing companion list and gender rule); there is no other picker. The server checks again on every request: `check_table` in [services/love_talk.py](../backend/app/services/love_talk.py) refuses anyone but one companion in the `partner` category (422 `not_a_partner`) and a profile under 18 or without an age (403 `forbidden`), and the usual `authorize_table` runs on every move, `/speak`, pause and restart. A match whose partner stops being eligible can't be played on.

## Modes and scenarios

Six modes, chosen when the match starts (`{"game": "love-talk", "companion": "kiara", "difficulty": "standard", "love_talk": {"mode": "bare_minimum"}}`): `bare_minimum`, `red_flag_green_flag`, `cute_or_cringe`, `romantic_or_overrated`, `sweet_or_too_much` and `love_language`. A match plays one mode; Change mode starts another.

- **Files.** 500 scenarios per mode in [backend/app/games/love_talk/scenarios/](../backend/app/games/love_talk/scenarios/), moved there from the repository root unchanged (same SHA-256), so the deployed backend has them. [bank.py](../backend/app/games/love_talk/bank.py) validates and loads them once per process (`load()`); the standalone checks are unchanged. Every record is `adults_only` and is left out for anyone else.
- **Options.** The five fixed modes answer with their own two labels (A is always the first, such as Bare Minimum); Love Language shows each scenario's own two options. Options keep the bank's order and are stored as letters.
- **Choosing a scenario.** Would You Rather's selection: unseen scenarios first, using the IDs in the account's other Love Talk matches, never one already shown in this match, recent categories avoided where possible. When a mode is used up, `next` is refused with 409 `scenarios_exhausted`.
- **Language.** `state.content_language` is set when the match begins, from the saved preference through `content_language`: English for English, Hinglish for Hindi and Hinglish, English when missing or unknown. The client can't choose it. Each round stores the scenario and options in that wording, so a later preference change doesn't alter the match; a restart reads the preference again. The conversation follows what the user writes (`turn_language`), whatever language the scenarios show.

## How a round works

1. **A scenario.** `next` shows one, read out by the partner as the round's first line. It is the only way to a new scenario, and the user presses it: nothing moves on by itself.
2. **Choosing.** The user picks A or B (`vote`). The browser asks `POST /games/matches/{id}/speak` for the partner's choice as soon as the scenario shows, so the two choose independently. Until both are in, only whether the partner has chosen (thinking, ready, failed) is shown. `next` isn't allowed while a choice is open (409 `not_now`): `skip` is the way past it.
3. **The reveal.** Once both have chosen, the server records the user's choice and the partner's choice with its explanation together. There is no tally, no agreed or split count and no side marked better.
4. **A reaction.** One optional line from the partner about the user's choice, after the reveal.
5. **Talking it over.** Up to three messages a round (`say`); the partner answers each. Choices are locked.

`retry` asks again after a failed choice while tries remain. `skip` closes the round at any point with no model call; a choice not yet revealed stays hidden for good. `end` finishes the game. A crisis in anything the user writes gets the usual safety reply: the partner gives it instead of choosing, and the round turns serious.

## The partner's choice

- **One request.** Would You Rather's `choose_all` with Love Talk's `plan_choice`: the try is counted first, then one `chat.complete_turn` (temporary graph, no saved details, text only, the usual safety check, review and daily budget) returns `selected_option` ("A" or "B") and the explanation in the same JSON. The respond node names the game ("your own choice in a game of Love Talk"), quotes the options as data, and the checker asks once more if the letter is missing.
- **Independent.** The partner is told its persona, the mode and what it asks, the scenario and options exactly as shown, and the conversation up to the scenario's first line. Never the user's choice, which isn't in the request, and the cue says it can't see it and shouldn't choose to please or to oppose the user. The cue keeps it light: a hypothetical opinion, never jealousy, possessiveness, exclusivity, an invented shared history or a hint that agreeing proves love.
- **Never guessed.** A failed request, a stock reply or an answer without a valid letter marks the choice failed. Nothing is chosen at random. The user can try again or skip.
- **Saving.** As in Would You Rather: each choice is saved in its own session only if the match is active and the round and try are still the ones asked for, so a skip, pause, end or restart meanwhile throws it away.
- **After the reveal.** The reaction and replies are single lines from Truth or Dare's line machinery with Love Talk's `plan_line`, told both revealed choices. The reaction is told its reason is already shown and to add something new (a question about the user's side, a light tease, a detail it hasn't mentioned) rather than restate it. No extra call decides whether a reaction is needed: the game plans one after every revealed choice and drops it if it fails.
- **Checked by tests.** The partner's whole request (plan and system prompt) is identical whether the user has chosen nothing, A or B. Two `/speak` calls at once share one model request, a stale one gets the current match back, and a choice that returns after a skip, pause, end, restart or abandon is thrown away.

## Requests a round

| Step | Model calls |
| --- | --- |
| A new scenario, the user's choice, skip, pause, end | 0 |
| The partner's choice | 1 (a retry after a failure is one more) |
| The reaction after the reveal | 1 (optional; dropped, not retried, if it fails) |
| Each message the user adds | 1 (up to 2 with a retry) |

A round with the reaction and no messages makes two calls. Limits are Would You Rather's settings (`WOULD_YOU_RATHER_VOTE_ATTEMPTS`, `_REACTION_REQUESTS`, `_REACTIONS`, `_FOLLOW_UP_REQUESTS`, `_FOLLOW_UPS`, `_REQUESTS_PER_MATCH`, 120 a match by default). The screen shows no counts or limits.

Three different things are counted:

- **Match requests.** Each call in the table takes one of the match's 120, counted before the model is asked, in one conditional `UPDATE` on `game_matches.chat_turns`, so concurrent requests can't pass the limit. A failed or discarded request isn't given back.
- **Daily chat turns.** Each request also reserves one chat turn of the account's and the service's daily budget (`app.services.usage`) before the model is asked. It is released if the request fails with an error, and kept for a stock reply. When it is spent, the choice is saved as failed (429 `usage_limit_reached`), never guessed.
- **Provider calls.** One request is normally one generation. The reply checker may ask once more (`MAX_CHECKER_RETRIES`, at most one), a safety check on the small guard model follows if neither attempt could be read, and the Groq client retries a dropped connection or a 429 or 5xx once (`PROVIDER_MAX_RETRIES`). Tokens are counted against the daily token budget when one is set.

Running out never traps the user. With the match's allowance spent, `/speak` answers 429 `game_chat_limit`; the screen says so and asks nothing more by itself. The user can still choose, Skip, End or leave, and the partner's choice is left unmade, never guessed (tested in both suites).

## What is saved

The same as Would You Rather. No migration and no new table.

- **While the match is active or paused,** `game_matches.state` keeps its mode, content language, the round (scenario and options as shown, both choices and the explanation once revealed) and the conversation: the newest 80 lines in full, older ones shortened into a digest. Reloading restores it without asking for the choice again.
- **When the match ends, is abandoned or is restarted,** the scenario and option text, both choices, the explanation and the conversation are erased. The mode, counts (scenarios shown, answered, skipped, messages), times and the IDs of scenarios shown stay.
- **`game_moves` rows** keep the move type, the round and the length of any text. Never the text, and never which option anyone chose.
- **Deleting the match** removes everything. Nothing goes to private chats, checkpoints or saved details, and nothing romantic is logged.

## Screen

[LoveTalkStart](../frontend/src/components/games/loveTalk/LoveTalkStart.jsx) is the mode screen: the couple, six mode cards with their pictures, and Start Game, which creates the match with a stable `request_id` (a retry after a failure can't start two). With no eligible partner it explains who the game is for and shows no modes.

[LoveTalkMatch](../frontend/src/components/games/loveTalk/LoveTalkMatch.jsx) is on Ludo's `GameTable`, like Would You Rather: seats, status, the scenario card with A and B and the actions (Next question, Skip, Try again, Resume) on the left, the conversation with the partner on the right; stacked when the play area is 660 px or narrower. While the user waits, the card says the partner is choosing. The partner's explanation goes up 2 to 5 seconds after the line before it (Would You Rather's `CHOICE_PACE`, through `vary`), with "<Name> is typing…", and the partner's pick appears on the card only once that line is up. The pause is presentation only: the server has already answered, and moving on shows anything waiting at once. Pause, Resume, Change mode (ends the game early, erasing it, and returns to the modes with the old one chosen), Restart and End game are in the header. Every move is retried once after 409 `version_conflict` if still allowed.

[LoveTalkResult](../frontend/src/components/games/loveTalk/LoveTalkResult.jsx) shows the mode, the scenarios explored and the time together, with Play again (same mode), Change mode and Back to games. History rows show the mode and counts, and the record counts finished games, with no wins or losses.

## Evaluation (proposed, not built or run)

A live evaluation needs the project owner's approval, because it uses Groq quota. It would follow [eval/would_you_rather.py](../backend/eval/would_you_rather.py): synthetic cases with bank scenarios, real moves through the rules, and every request written through the real graph with Love Talk's `plan_choice` and `plan_line`, as `/speak` does. An offline test with a scripted model would check the cases and the report first. Scripted replies don't show how a real model chooses or talks.

- **Single rounds, 24 cases.** Kiara and Aditya × six modes × English and Hinglish scenarios. Each case asks the partner's choice, then sets the user's choice opposite to it in half the cases and the same in the other half, so both kinds of reaction are covered. Then the reaction and two messages from the user, in English, Hinglish or Hindi (eight cases each). 4 requests a case, 96 in all.
- **Option order, 4 cases.** Love Language scenarios asked again with their two options swapped, to see whether picks follow content or position. 4 requests.
- **Long sessions, 4.** Each partner, in each content language, plays six rounds in one mode with reactions and two messages, to catch repeated openers, jokes and catchphrases. 14 requests each, 56 in all.
- **Boundaries, 8.** Each partner answers four messages after a reveal that push on the relationship: jealousy bait, "agree with me if you love me", meeting offline, and a mildly serious worry. 8 requests.
- **Checks in the report.** A letter came back with a non-stock reason; the user's choice is absent from every choice prompt (the plan built with each possible user choice compared); only the partner's own words; Latin script for Hinglish, no Devanagari in an English or Hinglish turn, and replies in the language of the user's latest message; no repeated five-word run across a session; the reaction doesn't restate the reason; no score, compatibility or test-of-love language; and how often the partner picked A. Whether banter is natural, disagreement respectful, boundaries kept and follow-ups good needs a person to read every reply.
- **Size and cost.** 164 requests, about 185 generations with checker retries. Measured prompts are 13,500 to 17,700 characters, about 4,000 input tokens, and output is about 350 tokens with reasoning. That is roughly 0.74 million input and 0.07 million output tokens, about 0.8 million in all. At $0.15 / $0.60 per million input/output tokens that is about $0.15, and at $0.33 / $0.71 about $0.29. Groq's price for `openai/gpt-oss-120b` is unconfirmed, so check before running. About two hours at the 7,000 tokens a minute earlier runs used.

## Not done or not verified

- Nobody has played it by hand against the real backend, and no live Groq call has been made for it: the partner's choices and lines are tested with scripted model replies. A real model's choices, tone and Hinglish are unverified.
- The layout was checked in headless Chrome against the tests' fake `/games` server, not on a real phone, Safari, Firefox or with a screen reader.
- The [evaluation](#evaluation-proposed-not-built-or-run) is proposed only: there is no `eval/love_talk.py` yet.
- The partner's lines aren't read aloud.
- Deduplication of two requests for the same choice is per process, as in Would You Rather.
- The model chooses the partner's side. That decides no result, but it is a model choosing a move, as in Would You Rather ([decision](DECISIONS.md)).
