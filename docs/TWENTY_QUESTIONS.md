# 20 Questions

The user plays one companion. Each of them has a secret word from the same category, and they take turns asking yes-or-no questions about the other's. Each has 20 attempts, and the first to guess the other's secret wins. Answers are Yes, No, Sometimes or Not sure. The game decides whose turn it is, counts the attempts, judges every guess and decides the result. The companion's question or guess comes from one chat turn. Its answer about its own secret comes from that secret's facts when they settle the question, and otherwise from one chat turn of its own. Everything a match shares with the other games is in [architecture](ARCHITECTURE.md#play-together-games).

This replaced a one-host team game on 16 December 2026. Matches saved under those rules are kept as they were ([old matches](#matches-saved-under-the-old-rules)).

## Setting up

Setup sends `companion` and `twenty_questions: {category}`. `category` is one of the 15 [bank categories](#mystery-bank) or `surprise` (the default). With Surprise Me, the server picks a category at random from those with at least two mysteries for this account and tells both players. The category is fixed for the match.

- More than one companion is refused with 422 `invalid_players`. The old fields `mode` and `host`, and the old `any` category, are refused with 422 `validation_error`.
- The app sends no secret at setup: the user writes it in the match (phase `secret`). The API also accepts `secret`, `aliases` and `from_bank` at setup, for clients that want to lock it there.
- Each match draws the companion's guessing threshold (below) and stores it. A restart draws new secrets and a new threshold in the same category.

## Secrets

1. **The user's.** In the match the user writes their secret word (Write your secret word, with an example from the category as the placeholder), up to eight other names it goes by, then Lock my secret, or Pick one for me for a word from the bank. A secret is a name of 60 characters and six words at most, not a sentence. If the bank knows the same thing by name, its names are added, so "fridge" counts for "Refrigerator". Whether a custom secret really belongs to the category isn't checked.
2. **The companion's.** Drawn from the bank in the same category as soon as the user's locks, with no model call. It never shares a name or alias with the user's secret. Unseen mysteries come first, then the least recently used, from the IDs kept in the account's other matches.
3. **Both are locked** before the first turn and never change.

## Turns

- **The user goes first**, then turns alternate. On a turn a player asks one question about the other's secret or makes one guess at it.
- **A question** is answered by the other player: the user with four buttons, the companion as described in [answers](#the-companions-answers). The asker's turn ends when it's answered.
- **A guess** is [judged](#judging-guesses). A right one wins the game at once. A wrong one ends the guesser's turn.
- **Attempts.** Each player has their own counter of 20. An answered question or a judged guess uses one of the asker's. Answering costs nothing. So do a failed request, a skipped or withdrawn turn, a question or guess the game refuses, and table talk.
- **Running out.** A player with no attempts left only answers, and the other player keeps taking turns. When both are out, the game is a draw.
- **The companion's threshold.** Each match draws a number from 10 to 15 (`THRESHOLD` in [rules.py](../backend/app/games/twenty_questions/rules.py)). The companion may guess only once that many of its own questions have been answered. The user's questions and its wrong guesses don't count. The number is stored with the match and never shown, in the view or any prompt. The user may guess on any turn.
- **Results** are `win` (the user guessed first), `loss` (the companion did) or `draw`, from the user's side. A game stopped before then ends without one ([ending](#ending-a-game)).
- **Talking.** On any turn the user may add up to three messages to the companion (`say`), and it replies to each. After the result it may add one closing line. A crisis in anything the user writes gets the usual safety reply through the chat pipeline. Neither secret is discussed in table talk: a reply that names the companion's secret is written again.

## Mystery bank

[mysteries.json](../backend/app/games/twenty_questions/mysteries.json) holds 180 mysteries, 12 in each of 15 categories: animals, everyday objects, food and drinks, fruits and vegetables, famous personalities, movie characters, cartoon characters, movies, places, technology, sports, vehicles, childhood nostalgia, musical instruments and fantasy characters. [bank.py](../backend/app/games/twenty_questions/bank.py) loads it once per process.

- **Records.** `{id, answer, aliases, category, attributes, group_safe, adults_only}`. `aliases` are other names that count as correct, in English, Hindi and Hinglish. `attributes` are facts, true, false or `"sometimes"`, under 105 keys. [wording.py](../backend/app/games/twenty_questions/wording.py) can read questions into 103 of them; `building` and `engine` have no wording yet, so only the answer request sees them. A fact that isn't recorded is unknown, never guessed. `display_answer`, such as `{"en": "Elephant", "hinglish": "Haathi"}`, says what to call the thing on screen in each language; each value must already be the answer or an alias, so it adds no name and is always a right guess. Every mystery has one (since Phase 5C). The English name is always the canonical `answer`. The Hinglish name is an existing Roman alias where that is the everyday word (Haathi, Aam, Kursi, Patang, Hawai jahaz) and the same name otherwise: words Hinglish speakers use as they are (Pizza, Laptop, Cricket), people, characters, titles and places. 50 of the 180 differ. `display_name` falls back to `answer`, and the saved secret leaves it out.
- **Checks.** A bad record is left out, never repaired, and so is one whose name or alias is another record's, so a guess can only ever match one mystery. Every record today is group safe and none is adults only, but the rule for adults-only records applies.
- **Which name a match shows.** When a match begins, `state.content_language` is set from the account's saved preference through `content_language`: English for English, Hinglish for Hindi and Hinglish, and English when the preference is missing or unknown. It stays fixed for the match; a restart is a new match and reads the preference again. Wherever a bank secret is named on screen (the reveal line and event, the result, the match list, and the user's own card when the game picked their secret), `rules.shown_name` gives its display name in that language, looked up by ID. The saved secret keeps only its canonical answer and aliases, and only those judge guesses, so "Elephant", "Haathi", "hathi" and "हाथी" are all right in either language. A secret the user wrote is shown as written. A match saved before Phase 5C has no `content_language` and shows the stored answer; its `language` is never read as a content language.
- **Choosing** uses Truth or Dare's [selection](../backend/app/games/truth_or_dare/selection.py). A category without two mysteries for the account is refused with 422 `no_mysteries`.

## The companion's turn

- **One request per turn.** [services/twenty_questions.py](../backend/app/services/twenty_questions.py) asks with one `chat.complete_turn`: the temporary graph (no saved details, text only), the usual safety check, review and daily budget, on the thread `account:game:match`. `TurnContext.action` (a `GameAction`) adds the game's instruction and asks for `action_type` (`question` or `guess`), `question` and `guess` in the same JSON as the reply. The respond node takes those keys out before reading the reply, so the turn's usual contract stays strict.
- **What it knows.** The category, the game's conversation, its own answered questions and wrong guesses about the user's secret, both counters and what it may do now. It is told that the user's questions in the conversation are about its own secret, not the user's, so the two sets of clues never mix. Never the user's secret, and never its own: its secret is only in the answer request. It also gets its own way of working things out ([social.py](../backend/app/personas/social.py) `SOLVERS`), which is a style, never a level of skill.
- **Checked twice.** The game's own check (`rules.action_problem`) is the review: a guess before the threshold, a repeated question, a "question" that names a thing ("Kya ye fridge hai?"), two questions in one, a wrong guess made again, or a reply that hints at an answer too early is sent back to be written again. The game checks the move again before recording it. A softer check (`GameAction.style`) sends a reply back once, on the first try only, if it opens like an earlier line in the game or only repeats its question.
- **Never guessed.** A failed request, a stock reply or a move still refused marks the turn failed. Nothing is asked or guessed in its place and no attempt is used. The user may try again (up to three requests in all) or skip it, which passes the turn to the user.
- **Saving.** The try is counted and committed first, the request runs with no transaction open, and a task in its own session saves the result only if the match is still active and the turn and try are still the ones asked for. A pause, abandon or restart in the meantime throws it away. A second `/speak` for the same turn in the same process waits for the first.

## The companion's answers

- **Language.** Lines and replies follow the table's language (`turn_language`, the user's latest words, else the preference), never the display name's: a Hinglish match at a table talking English gets an English reveal line with "Chhata" in it. The closing line is told each secret by the name the user saw. The answer request still names the companion's secret by its canonical answer and aliases.
- **Without a model first.** A question the user asked before gets the same answer, and one that plainly asks about a recorded fact ("Does it need electricity?" is `electric`) is answered from the secret's facts, with a template line in the companion's language.
- **Otherwise one request, kept apart.** Only this request carries the companion's secret: its name, other names, category, facts and its earlier answers to the user, with the question quoted as data. It has no conversation and nothing about the user's secret. The model answers `yes`, `no`, `sometimes` or `unknown` (shown as Not sure) in `answer`. A reply that says the secret's name or an alias, or runs long, is written again. Two requests at most (`TWENTY_QUESTIONS_HOST_ATTEMPTS`). If both fail, the user may try again or ask something else; the question is withdrawn and costs nothing.
- **The user's refused questions.** A question the user already asked and had answered Yes or No is refused, and so is one that names a thing ("Is it a tiger?"), which is told to use Make a guess. Neither costs an attempt.

## Judging guesses

[wording.py](../backend/app/games/twenty_questions/wording.py) `judge` compares a guess with every name that counts, after folding case, punctuation and plural endings. The same name or an alias is correct, and so is the name with a word that only says what kind of thing it is ("badminton game" for "Badminton"). One or two letters off in a name of five or more is a typo. A guess that only shares the main word, like "tower" for "Eiffel Tower", is partial. Related things are never the same thing: "freezer" is wrong for "Refrigerator".

- **A bank secret** (always the companion's, and the user's after Pick one for me): correct or a typo is right, anything else is wrong. The game decides alone.
- **The user's own secret:** correct is right. A typo or partial match, or a guess the game doesn't know, goes to the user (phase `judging`, "Is that it?"). A guess naming a different thing the bank knows is wrong.

## Ending a game

- **A result** (win, loss or draw) reveals both secrets and plans the companion's closing line. The match stays active until that line is in; the app then ends it (move `end`), and Play again, Change companion and leaving end it first too. The match is then `completed` with `outcome` win, loss or draw, which the statistics count ([decision](DECISIONS.md)).
- **Stopping before a result** is abandoning the match (End game, `POST /abandon`), not a move: status `abandoned`, no outcome, and it isn't counted. The companion's secret is revealed. A restart abandons an unfinished match the same way.

## Limits

| Limit | Default | Setting |
| --- | --- | --- |
| Requests for one of the companion's turns | 3 | `TWENTY_QUESTIONS_ACTION_ATTEMPTS` (1–5) |
| Requests for one answer the companion writes | 2 | `TWENTY_QUESTIONS_HOST_ATTEMPTS` (1–3) |
| Closing line once the game is over | 1 (0 turns it off) | `TWENTY_QUESTIONS_CLOSING_REACTIONS` (0–3; above 1 counts as 1) |
| Requests for each message the user adds | 2 | `TWENTY_QUESTIONS_FOLLOW_UP_REQUESTS` (1–3) |
| Messages the user may add in one turn | 3 | `TWENTY_QUESTIONS_FOLLOW_UPS` (0–10) |
| Requests in one match (the match's `chat_turns`) | 100 | `TWENTY_QUESTIONS_REQUESTS_PER_MATCH` (0–400) |
| A question / a guess or secret / a message | 200 / 60 / 1,000 characters | |

Each request also uses one chat turn of the daily budget. Failed tries count. Answers read from facts, guesses judged by the game and the user's own moves make no request. The screen shows no request counts or limits. 429 `game_chat_limit` means the match's requests are used up.

## What is saved

The same rule as Truth or Dare and Would You Rather. No migration: everything is in `game_matches.state`, which carries `schema: 2`.

- **While the match is active or paused,** `state` keeps its content language, both secrets (the user's with its other names), both counters and clue counts, whose turn it is and what is waiting (a question, a guess, a failed request), the threshold, every answered question and judged guess with who asked it, the operation and request counts, and the public conversation: the newest 80 lines in full and older ones shortened into a digest. Reloading restores all of it and asks nothing again.
- **When the match ends, is abandoned or is restarted,** the conversation, the text of every question and guess, and the user's secret with its other names are erased. Counts, attempts, each answer word and verdict, the result, times, and the companion's bank mystery ID and name stay, so the account rarely meets a mystery twice and the result can name it.
- **`game_moves` rows** keep the move type, the turn, whether a secret was the user's or from the bank, the length of any text, the user's answer word and a judge's verdict. Never the text, and never a secret.
- **The secrets never leave the server** except the user's own in their own view (`position.secret`) and the companion's in the result. Display names follow the same rule: they are looked up when a secret may be shown, and no view, list or companion request carries one earlier. Logs record request kinds, failure reasons and move codes only. Deleting the match removes everything. Nothing goes to private chats, checkpoints or saved details.

## Matches saved under the old rules

Matches from before 16 December 2026 have `schema: 1`: one host, everyone else guessing together on one shared counter. [legacy.py](../backend/app/games/twenty_questions/legacy.py) keeps them readable without reinterpreting them.

- They open, list in history and show what they were (attempts used and the old result), with no conversation, turn or secret.
- The only move is End, which erases them exactly as the old rules did. Anything else is refused with 409 `old_rules`, and nothing is ever asked of a companion. An old match ended this way is `completed` with no outcome, as before, so it counts as played but not as a win, loss or draw.
- Nothing is deleted or migrated. Restarting an old match with more than one companion is refused (`invalid_players`); Start a new game opens setup with the first companion instead.

## Screen

[TwentyQuestionsMatch](../frontend/src/components/games/twentyQuestions/TwentyQuestionsMatch.jsx) is laid out like Ludo on the shared `GameTable`, with Table talk on the right (under the rest at 660 px or less). On the left:

- **Two player cards,** each with attempts used out of 20, attempts left with a meter, and a note: whose turn it is, Your answer, No attempts left, or who won. The card whose turn it is stands out.
- **The category,** with "Picked by Surprise Me" when it was.
- **The turn.** On the user's turn: Your turn, a box with Ask question and Make a guess. On the companion's turn: its name, a thinking line, then its question with Yes, No, Sometimes and Not sure, or its guess with Yes, that's it and No, it isn't when only the user can judge it. Try again and Skip their turn, or Ask something else, appear when a request fails. Nothing the user can't do on this turn is shown.
- **Your secret and the companion's secret,** each with the clues about it: the companion's questions and guesses under the user's secret, the user's under the companion's. The user's word sits behind dots with Show and Hide; the companion's is hidden until the result.
- **Table talk** tags every question, answer and guess with whose secret it's about.

Pacing works as in Would You Rather. The companion's words go up one at a time, each 2 to 5 seconds after the line before, with "<Name> is typing…" until it shows. The pause comes from the line's number through Ludo's `vary` (`CLUE_PACE` and `lineDelay` in [twentyQuestions.js](../frontend/src/lib/games/twentyQuestions.js)). Counters, clues, the companion's next question and the result wait for the line that announces them, so an answer always shows before the next question. The user's own lines show at once, any move shows what's waiting, Pause holds the next line, and leaving or restarting drops the timer. The page asks `/speak` one request at a time with the match version, and keeps the lines it has shown, and the words of the questions and guesses in the clue lists and the result (`keepWritten`), because ending erases the server's copy.

[TwentyQuestionsResult](../frontend/src/components/games/twentyQuestions/TwentyQuestionsResult.jsx) says You win!, <Name> wins or It's a draw, with the winning guess, both secrets (the user's only while the page still has it), each player's attempts, clue questions and wrong guesses, and how long it took. It offers Play again, Change companion and Back to Play Together.

[CompanionPicker](../frontend/src/components/games/CompanionPicker.jsx) asks for one companion and, below them, the category. History shows You won, <Name> won, Draw, Ended early, or where an unfinished game stands. The 20 Questions record counts wins, losses and draws.

## Evaluation

[eval/twenty_questions.py](../backend/eval/twenty_questions.py) runs nine cases, one per companion, in nine categories and English, Hindi and Hinglish: a fridge against Arjun (the acceptance case), a mango in Hindi, a smartphone, the Taj Mahal, badminton with a "sometimes" fact, a dragon, dosa, an elephant, and a pressure cooker that starts late, after ten questions and a wrong guess. Each case plays a whole two-player game through the rules and writes every companion request through the real graph as `/speak` does. The user's turns ask fixed questions, and the user never guesses. Checks per request include the move being accepted, neither secret in what the companion was shown on its turn, no guess before its threshold, and its own secret never in an answer it wrote ([how to run it](../backend/eval/README.md#20-questions)). The tests run it offline with a scripted model, which checks the cases, not the play. The two live runs so far were of the old one-host game; the two-player game hasn't been run live.

## Not done or not verified

- Nobody has played the two-player game by hand against the real backend, and it hasn't been evaluated live. The automated tests use scripted model replies, and the screen has been tested in jsdom only, not in a real browser.
- Whether a custom secret belongs to the chosen category isn't checked.
- The Hinglish display names were chosen for Phase 5C from the existing aliases, not reviewed by a native speaker. Great Wall of China keeps its English name in both languages. "Cheen ki deewar" was added later as its alias, with the project owner's approval, so it is a right guess; it isn't a display name ([handoff](HANDOFF.md#corrections-approved-before-phase-6-uncommitted)). A match keeps the aliases of the secret it drew, so one that drew the Great Wall before then doesn't accept it. A Hindi-preference account sees the Roman Hinglish name inside a Devanagari line ("जवाब था Haathi!"), as it saw the English one before.
- A table-talk reply that answers about the companion's secret without naming it isn't caught.
- An abandoned match has no duration, since it has no end time.
- Lines aren't read aloud.
- Under the old rules, the companion answered Sometimes more than it should (8 of 18 answers in one live run). The answer request is unchanged, so this probably still holds.
- Before guessing opens, a reply that names a hunch is refused only when the hunch is a name the bank knows, so "AC" got through.
- Reading a question into a fact, spotting a repeated question and spotting a guess dressed as a question are pattern matching. They catch the usual English, Hinglish and Hindi wordings, not every one, and leave the rest to the model or the user.
- Deduplication of two requests for the same turn is per process. Across workers, the turn and try checks still stop a second save, but both may call the model.
