# Would You Rather

The user and one to three companions choose between two options and explain why. Nobody wins, nothing is timed, there are no levels or scores, and skipping costs nothing. The questions, the order of the options, the reveal and every rule come from the server without a model. Each companion's choice and explanation come from one chat turn of its own, and nobody's choice is shown until everyone's is in. Everything a match shares with the other games is in [architecture](ARCHITECTURE.md#play-together-games).

## How a round works

1. **A question.** `next` shows one from the bank, from the match's category or from a new one (`{type: "next", category}`), with the two options in an order fixed for the round. `ask` is the user's own question with two options, for everyone or for one companion (Ask a Companion). A new question closes an unfinished round as skipped.
2. **Choosing.** Every companion asked owes a choice, shown only as thinking, ready or failed. The browser asks `POST /games/matches/{id}/speak`, which asks all of them at once. In Everyone Chooses the user also picks A or B, or passes; on their own question for one companion, only that companion chooses.
3. **The reveal.** Once the user and every companion are in, the server reveals all the choices together: counts, shares (rounded, with B as 100 minus A), who chose what and each explanation. No side is marked as the better one. A companion who failed can be tried again (`retry`, while tries remain), or the user can go on without them (`reveal`), and the reveal says they couldn't answer.
4. **A reaction.** At most one, and optional: in a split, a companion from the smaller side reacts to the other side (the user, if they're on it); when everyone agrees, one of them reacts; with one companion, it reacts to the user's choice. On the user's question for one companion, the companion the question brings in, or another at the table, reacts to the answer.
5. **Talking it over.** The user may add up to three messages a round (`say`, to one companion or everyone). One companion answers each, and perhaps a second, chosen by the shared [table talk](ARCHITECTURE.md#shared-table-talk) rules. Choices are locked: a companion may find an argument interesting but never claims to switch.

`skip` ends the round at any point with no model call, and choices not yet revealed stay hidden for good. `end` finishes the session. A crisis in anything the user writes gets the usual safety reply through the chat pipeline: the companion gives it instead of choosing, and the round has no banter.

## Question bank

[questions.json](../backend/app/games/would_you_rather/questions.json) holds 2,000 questions in Hinglish: 1,100 for any companion and 100 written for each of the nine. [bank.py](../backend/app/games/would_you_rather/bank.py) loads it once per process.

- **Checks.** A record needs exactly the nine fields, an ID of the form `wyr_<companion or universal>_<number>`, a known category and language, a question of at most 300 characters, two different options of at most 200 each, and true-or-false flags. Bad records and repeats (the same ID, or the same two options in either order) are left out, never repaired, and reported by ID and reason, never by text.
- **Two languages (not used yet).** `question`, `option_a` and `option_b` may each be written in English and Hinglish, all three or none. `language` names the wording the record was first written in (`english` or `hinglish`), and the loaded question keeps it, so play is unchanged; `in_language` gives the other. Each language passes the same checks, a repeat of the two options in either language is a duplicate, and option A stays option A:

  ```json
  {"id": "wyr_universal_9001", "persona": "universal", "category": "career_money", "language": "hinglish",
   "question": {"en": "What would you choose in your career?", "hinglish": "Career mein tum kya choose karoge?"},
   "option_a": {"en": "More money, less free time", "hinglish": "Zyada paise, kam free time"},
   "option_b": {"en": "Less money, more time", "hinglish": "Kam paise, zyada waqt"},
   "group_safe": true, "adults_only": false}
  ```
- **Who may be asked what.** Questions for any companion, or for one at the table. Only `group_safe` ones with two or more companions. Never `adults_only` for a profile under 18. Kiara's and Aditya's questions count as adults only whatever the record says.
- **Categories.** 14, plus Surprise Me (the default), which mixes all but `impossible_choices`: fictional rescue dilemmas that someone has to choose on purpose. Love & romance and Impossible choices are all adults only and not group safe, so they need an adult playing with one companion. A setup that could never be shown a question is refused with 422 `no_questions`.
- **Choosing.** Truth or Dare's [selection](../backend/app/games/truth_or_dare/selection.py) is reused: unseen questions first, using the IDs kept in the account's other matches, nothing repeated within a match, the last categories avoided when possible, and wording close to a recent question passed over. With nothing left, `next` is refused with 409 `questions_exhausted`.

## Companions' choices

- **One request each.** [services/would_you_rather.py](../backend/app/services/would_you_rather.py) plans every companion's choice from the same stored match before any is written, then asks for them all at once. Each is one `chat.complete_turn` with the temporary graph (no saved details, text only), through the usual safety check, review and daily budget, on the thread `account:game:match`. `TurnContext.choice` holds the two options: the respond node quotes them as data and asks for `selected_option` ("A" or "B") in the same JSON as the explanation, and the checker asks once more if it is missing, as it does for any reply it rejects.
- **Independent.** A companion sees the public conversation as it stood when the question was shown, its own way of deciding ([social.py](../backend/app/personas/social.py) `DECIDERS`: what it gives weight to, how it thinks things through, how it treats risk) and the options. Choices made this round, the user's included, are kept out of the conversation until the reveal, so nobody can see them, and a retry sees the same as the first try. A heavy fictional dilemma is framed as fiction, and a romantic question follows the relationship's boundaries.
- **Never guessed.** A failed request, a stock reply or an answer without a valid letter marks the choice failed. Nothing is chosen at random, and an earlier choice is never replaced.
- **Saving.** Every try is counted and committed first. Each choice is written by a task of its own and saved in a session of its own, only if the match is active and the round and try are still the ones it was asked for. A skip, new question, pause, end or restart meanwhile throws it away. Saves that cross on the match version are read again and retried. A second request in the same process waits for the tasks already running instead of asking again.
- **After the reveal.** The reaction and replies are single lines written one at a time by Truth or Dare's line machinery, with this game's plans: each companion is told everyone's revealed choice and that its own is locked.

## Limits

| Limit | Default | Setting |
| --- | --- | --- |
| Requests for each companion's choice (one, and one retry) | 2 | `WOULD_YOU_RATHER_VOTE_ATTEMPTS` (1–3) |
| Requests for lines after a reveal | 2 | `WOULD_YOU_RATHER_REACTION_REQUESTS` (0–3) |
| Reactions the game plans itself after a reveal | 1 | `WOULD_YOU_RATHER_REACTIONS` (0–1) |
| Requests for each message the user adds | 2 | `WOULD_YOU_RATHER_FOLLOW_UP_REQUESTS` (1–3) |
| Messages the user may add to one round | 3 | `WOULD_YOU_RATHER_FOLLOW_UPS` (0–10) |
| Requests in one match (the match's `chat_turns`) | 120 | `WOULD_YOU_RATHER_REQUESTS_PER_MATCH` (0–400) |
| A question / an option / a message | 300 / 200 / 1,000 characters | |

Each request also uses one chat turn of the daily budget, and lines are short (`GAMES_TALK_REPLY_TOKENS`). Failed tries count. The screen shows no counts or limits. 429 `game_chat_limit` means the match's requests are used up.

## What is saved

The same as Truth or Dare, approved by the project owner on 13 December 2026. No migration.

- **While the match is active or paused,** `game_matches.state` keeps the round (question, options in the order shown, everyone's choice and explanation once revealed) and the public conversation: the newest 80 lines in full and older ones shortened into a digest. Reloading restores it without asking for any choice again.
- **When the match ends, is abandoned or is restarted,** the question and option text, the user's choice, every companion's choice and explanation, and the conversation are erased. Counts (questions, answered, skipped, the user's own questions, messages, rounds everyone agreed on and rounds that split), times and the IDs of questions shown stay, so the account rarely sees a question twice.
- **`game_moves` rows** keep the move type, the round, a category, the length of any text and whether a question went to everyone or one companion. Never the text, and never which option anyone chose.
- **Deleting the match** removes everything. Nothing goes to private chats, checkpoints or saved details.

## Screen

[WouldYouRatherMatch](../frontend/src/components/games/wouldYouRather/WouldYouRatherMatch.jsx) shows only what the server returned. While any companion is thinking, or a line is due after the reveal, it asks `/speak` with the match version, one request at a time. It is laid out like Ludo, on the same `GameTable`: seats, the round's status, the question card and every action for the question (pass, Try again, Go on without them, Next question with its category, Ask your own, Skip, Resume) on the left, and a Table talk panel on the right. The question card has two option buttons; after the reveal it shows counts, shares and each chooser's portrait under their side, with a short animation that can be skipped and is off with reduced motion. The panel keeps every question, choice, explanation and reply of the unfinished game. Companions' words that arrive together, such as everyone's explanations at a reveal or a reaction landing meanwhile, go up one at a time in Table talk: each waits 2 to 5 seconds after the line before it, with "<Name> is typing…" and their seat lit until it appears. The wait counts from the line before, so a reply the server took a while to write isn't held back twice. The pause comes from the line's number through Ludo's `vary` (`CHOICE_PACE` and `lineDelay` in [wouldYouRather.js](../frontend/src/lib/games/wouldYouRather.js)), so lines differ without any randomness in the browser. Questions, the user's own lines and a companion who couldn't choose show at once. The question card still reveals everyone's choice together. Any move the user makes, and every new question, shows whatever is still waiting at once; a paused game holds the next line, which gets its whole wait again on Resume; leaving or restarting drops the timer with the screen. The page only holds back lines it already has: requests, choices and the server are unchanged. It scrolls on its own, follows new lines only when the reader is already at the end, keeps the recipients and message box at its bottom, and never grows past the window. When the play area is 660 px wide or less, it moves under the question and its actions. The user can ask their own question (checked for two different options before sending), pick another category for the next question, pass, skip, pause, restart or end. Every move is retried once after 409 `version_conflict` if it is still allowed, because a choice landing meanwhile doesn't change what the user meant. [WouldYouRatherResult](../frontend/src/components/games/wouldYouRather/WouldYouRatherResult.jsx) says how many questions were played, answered and skipped, how long it lasted and how often everyone agreed or split, as plain statistics, and offers Play again, Change companions and Back to games. The panel shows the game's own conversation (`say` moves and `/speak`); the general table chat endpoint stays closed during a match (409 `talk_in_game`). A finished game shows only the summary, because its conversation is erased. Statistics count finished games as played, with no wins or losses.

## Evaluation

[eval/would_you_rather.py](../backend/eval/would_you_rather.py) runs 14 cases covering all nine companions: funny, friendship, family, emotional, logical, career, romantic (with Kiara and Aditya), moral and a heavy fictional dilemma from the bank, Ask Papa, a question for everyone, and two similar job questions with different trade-offs. Each runs with the options in both orders, through the real graph, and reports each choice and reaction with checks (a letter, no stock reply, the speaker's own words, Latin script for Hinglish, nothing chosen by others in the prompt), plus how often each companion took the first option and whether a choice followed the option or its position. The tests run it offline with a scripted model, which checks the cases, not the quality of a choice. The live run needs `--live` and Groq budget, and hasn't been run.

## Not done or not verified

- Nobody has played it by hand against the real backend, and no live Groq call has been made for it. The automated tests use scripted model replies, and the headless Chrome check of the layout used the tests' fake `/games` server.
- Explanations aren't read aloud: the optional voice playback the specification asks for isn't built.
- Deduplication of two requests for the same choices is per process. Across workers, the round and try checks still stop a second save, but both may call the model.
- The model chooses each companion's side. That decides no result, but it is the one place a model chooses a move ([decision](DECISIONS.md)).
