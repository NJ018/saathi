# 20 Questions

One player hosts a mystery and everyone else guesses it together, as one team with 20 shared attempts. The user plays with one to three companions. Each clue question gets Yes, No, Sometimes or Not sure. Nobody plays against anyone else, there are no levels or scores, and the game decides the turns, the attempt count, whether a guess is right and when it's over. A companion's question or guess comes from one chat turn of its own, and a companion host answers from its mystery's facts when it can. Everything a match shares with the other games is in [architecture](ARCHITECTURE.md#play-together-games).

## Ways to play

| Mode (`mode`) | On screen | Who hosts | The mystery |
| --- | --- | --- | --- |
| `companions_guess` (default) | They guess | The user | The user's own secret, or one the game picks for them |
| `guess_companion` | You guess | A companion at the table, or one drawn at random | From the bank |
| `group` | Group mystery | The user, a companion or a random draw from everyone | The user's secret if they host, otherwise from the bank |

Setup sends `twenty_questions: {mode, host, category}` with the match. `host` is `"user"`, a companion at the table or `"random"`. `category` is one of the 15 below or `any`, which leaves it undisclosed. The app sends no secret at setup: a user who hosts writes it in the match (phase `secret`). The API also accepts `secret`, `aliases` and `from_bank` at setup for clients that want to lock it there. The host never guesses.

## How a turn works

1. **The secret.** A user who hosts writes what they're thinking of (60 characters and six words at most, and a name, not a sentence), up to eight other names it goes by, and whether to tell the guessers its category. Pick one for me locks a bank mystery instead. If the bank knows the same thing by name, its names are added, so "fridge" counts for "Refrigerator". The mystery is then locked for the whole game. Companions never see it.
2. **Turns in a fixed order.** The user first when they guess, then the companions in an order drawn at the start. On their turn a guesser asks one clue question or makes one final guess.
3. **The host answers.** A user who hosts answers with Yes, No, Sometimes or Not sure. A companion host answers on its own (see [the host](#the-host)).
4. **Attempts.** An answered question uses one attempt, and so does a judged guess. A correct guess solves the mystery at once. If the 20th attempt goes without one, the answer is revealed and the game is over. Skipping a turn, a request that fails, a question the game refuses and table talk cost nothing.
5. **When companions may guess.** Each match draws a number from 10 to 15 (`THRESHOLD` in [rules.py](../backend/app/games/twenty_questions/rules.py)). Companions may make a final guess only once the team has that many answered questions. The number is stored with the match and never shown, in the view or in any prompt. The user may guess on any turn of theirs.
6. **Talking.** The user may add up to three messages a turn (`say`). One companion answers each, and perhaps a second. After a wrong guess, a teammate may react (never the host, who doesn't hint), and once the game is over up to two companions react. A crisis in anything the user writes gets the usual safety reply through the chat pipeline.

The game is over when the mystery is solved, the attempts run out or the user ends it. The match stays active until the closing lines are said; the app then ends it, and Play again, Change companions, Change mode and leaving end it first too, so a finished game counts as played, not abandoned. A rematch keeps the mode, host choice and category, draws a surprise host again, and asks the user for a new secret.

## Mystery bank

[mysteries.json](../backend/app/games/twenty_questions/mysteries.json) holds 180 mysteries, 12 in each of 15 categories: animals, everyday objects, food and drinks, fruits and vegetables, famous personalities, movie characters, cartoon characters, movies, places, technology, sports, vehicles, childhood nostalgia, musical instruments and fantasy characters. [bank.py](../backend/app/games/twenty_questions/bank.py) loads it once per process.

- **Records.** `{id, answer, aliases, category, attributes, group_safe, adults_only}`. `aliases` are other names that count as correct, in English, Hindi and Hinglish. `attributes` are facts, true, false or `"sometimes"`, under 105 keys. [wording.py](../backend/app/games/twenty_questions/wording.py) can read questions into 103 of them; `building` and `engine` have no wording yet, so only the host's model request sees them. A fact that isn't recorded is unknown, never guessed.
- **Checks.** A bad record is left out, never repaired, and so is one whose name or alias is another record's, so a guess can only ever match one mystery. Every record today is group safe and none is adults only, but the rules for both apply.
- **Choosing.** Truth or Dare's [selection](../backend/app/games/truth_or_dare/selection.py) is reused: unseen mysteries first, from the IDs kept in the account's other matches, then the least recently used, avoiding the last two categories when possible. A table that could never get a mystery is refused with 422 `no_mysteries`.

## Companions' turns

- **One request per turn.** [services/twenty_questions.py](../backend/app/services/twenty_questions.py) asks the guesser whose turn it is with one `chat.complete_turn`: the temporary graph (no saved details, text only), the usual safety check, review and daily budget, on the thread `account:game:match`. `TurnContext.action` (a `GameAction`) adds the game's instruction and asks for `action_type` (`question` or `guess`), `question` and `guess` in the same JSON as the reply. The respond node takes those keys out before reading the reply, so the turn's usual contract stays strict.
- **Checked twice.** The game's own check (`rules.action_problem`) is the review: a guess before the threshold, a repeated question, a "question" that names a thing ("Kya ye fridge hai?"), two questions in one, a wrong guess made again, or a reply that hints at an answer too early is sent back to be written again, as the checker does with any reply it rejects. The game checks the move again before recording it. A softer check (`GameAction.style`) sends a reply back once if it opens with the same three words as an earlier line in the game, or only repeats its question. It is checked on the first try only, so it never refuses a move itself, but it uses the turn's one retry.
- **Never guessed.** A failed request, a stock reply or a move still refused marks the turn failed. Nothing is asked or guessed in its place and no attempt is used. The user may try again (up to three requests in all) or skip the turn.
- **What a guesser knows.** Only what anyone at the table knows: the game's conversation, the answered questions in order, the wrong guesses, who hosts and guesses, the category if told, the attempts used and what it may do now. It also gets its own way of working out a mystery ([social.py](../backend/app/personas/social.py) `SOLVERS`), which is a style, never a level of skill. Each turn is written only after the answer before it is in, so every question uses the latest clues.
- **Saving.** As in Would You Rather: the try is counted and committed first, the request runs with no transaction open, and a task in its own session saves the result only if the match is active and the turn and try are still the ones asked for. A skip, pause, end or restart in the meantime throws it away. A second `/speak` for the same turn in the same process waits for the first.

## The host

- **The user** answers with four buttons. A guess the game can't settle is theirs to judge (below).
- **A companion** answers without a model first. A question asked before gets the same answer, and one that plainly asks about a recorded fact ("Does it need electricity?" is `electric`) is answered from the mystery's facts, with a template line in the host's language.
- **Otherwise one request, kept apart.** Only this request carries the mystery: its name, other names, category, facts and the host's earlier answers, plus the question quoted as data. It has no conversation and no other companion's words. The model answers `yes`, `no`, `sometimes` or `unknown` (shown as Not sure) in `answer`. A reply that says the mystery's name or one of its aliases, or runs long, is refused and written again. Two requests at most (`TWENTY_QUESTIONS_HOST_ATTEMPTS`); after that the turn is failed like a guesser's.

## Judging guesses

[wording.py](../backend/app/games/twenty_questions/wording.py) `judge` compares a guess with every name that counts, after folding case, punctuation and plural endings. The same name or an alias is correct, and so is the name with a word that only says what kind of thing it is ("badminton game" for "Badminton"). One or two letters off in a name of five or more is a typo. A guess that only shares the main word, like "tower" for "Eiffel Tower", is partial. Related things are never the same thing: "freezer" is wrong for "Refrigerator".

- **Bank mysteries.** Correct or a typo is right, anything else is wrong. The game decides alone.
- **The user's own secret.** Correct is right. A typo or partial match, or a guess the game doesn't know, goes to the user (phase `judging`, "Is that it?"). A guess naming a different thing the bank knows is wrong.

## Limits

| Limit | Default | Setting |
| --- | --- | --- |
| Requests for one companion's turn | 3 | `TWENTY_QUESTIONS_ACTION_ATTEMPTS` (1–5) |
| Requests for one answer a companion host writes | 2 | `TWENTY_QUESTIONS_HOST_ATTEMPTS` (1–3) |
| Reactions after a wrong guess | 1 | `TWENTY_QUESTIONS_GUESS_REACTIONS` (0–1) |
| Reactions once the game is over | 2 | `TWENTY_QUESTIONS_CLOSING_REACTIONS` (0–3) |
| Requests for each message the user adds | 2 | `TWENTY_QUESTIONS_FOLLOW_UP_REQUESTS` (1–3) |
| Messages the user may add in one turn | 3 | `TWENTY_QUESTIONS_FOLLOW_UPS` (0–10) |
| Requests in one match (the match's `chat_turns`) | 100 | `TWENTY_QUESTIONS_REQUESTS_PER_MATCH` (0–400) |
| A question / a guess or secret / a message | 200 / 60 / 1,000 characters | |

Each request also uses one chat turn of the daily budget. Failed tries count. Answers read from facts, guesses judged by the game and the user's own moves make no request. The screen shows no counts or limits. 429 `game_chat_limit` means the match's requests are used up.

## What is saved

The same rule as Truth or Dare and Would You Rather. No migration: everything is in `game_matches.state`.

- **While the match is active or paused,** `state` keeps the mystery (the user's secret too), the threshold, the answered questions and judged guesses, and the public conversation: the newest 80 lines in full and older ones shortened into a digest. Reloading restores it without asking a companion again.
- **When the match ends, is abandoned or is restarted,** the conversation, the text of every question and guess, and the user's secret with its other names are erased. Counts, attempts, each answer word and verdict, times, and the bank mystery's ID and name stay, so the account rarely meets a mystery twice and the history can name it.
- **`game_moves` rows** keep the move type, the turn, whether a secret was the user's or from the bank, the length of any text, a host's answer word and a judge's verdict. Never the text, and never the secret.
- **The secret never leaves the server** except in the hosting user's own view (`position.secret`). Logs record request kinds, failure reasons and move codes only. Deleting the match removes everything. Nothing goes to private chats, checkpoints or saved details.

## Screen

[TwentyQuestionsMatch](../frontend/src/components/games/twentyQuestions/TwentyQuestionsMatch.jsx) is laid out like Ludo on the shared `GameTable`: seats, the turn's status and the card on the left, Table talk on the right (under the card at 660 px or less). The card shows the category or "Category not shared", who hosts, the user's secret behind dots with Show and Hide (only when they host), the attempt count with a progress bar, and what the user can do now: the four answer buttons, Yes, that's it / No, it isn't to judge a guess, or one box with Ask question and Make final guess. Try again and Skip this turn appear when a companion's turn fails. Clues so far lists every answered question.

- **Pacing.** Companions' words go up one at a time, each 2 to 5 seconds after the line before, with "<Name> is typing…" and their seat lit until it shows. The pause comes from the line's number through Ludo's `vary` (`CLUE_PACE` and `lineDelay` in [twentyQuestions.js](../frontend/src/lib/games/twentyQuestions.js)). The card waits too: an answer, a verdict or the result shows only once the line that announces it is up. The user's own lines show at once, any move shows what's waiting, Pause holds the next line, and leaving or restarting drops the timer. The page only holds back lines it already has; requests and the server are unchanged.
- **Requests.** While a companion owes a turn, an answer or a line, the page asks `/speak` with the match version, one request at a time. Moves are retried once after 409 `version_conflict` if still allowed. The page keeps the lines it has shown, because ending erases the server's copy.
- **Result.** [TwentyQuestionsResult](../frontend/src/components/games/twentyQuestions/TwentyQuestionsResult.jsx) says whether the team solved it, names the answer (a user's own secret only while the page still has it), who solved it, attempts used and left, clue questions, wrong guesses and how long it took, and offers Play again, Change companions, Change mode and Back to games.
- **Setup and history.** [CompanionPicker](../frontend/src/components/games/CompanionPicker.jsx) adds How to play, Who hosts and, when someone else hosts, the mystery's category. The games history shows Solved, Not solved or Ended early, or where an unfinished game stands. Statistics count finished games as played, with no wins or losses.

## Evaluation

[eval/twenty_questions.py](../backend/eval/twenty_questions.py) runs eight cases that cover all nine companions, both kinds of host, English, Hindi and Hinglish, and at least seven categories: a fridge with three guessers (the specification's acceptance case), a mango in Hindi, a smartphone, the Taj Mahal hosted by Kabir in a group, badminton with a "sometimes" fact, a dragon hosted by Meera, dosa, and a pressure cooker that starts at attempt 12, after ten questions and a wrong guess. Each plays real moves through the rules and writes every companion request through the real graph as `/speak` does. The user's answers come from the mystery's facts, and a question they don't settle is answered Not sure and counted as unread. Checks per request: no stock reply, the speaker's own words, Latin script for Hinglish, no mystery in a guesser's prompt, no guess before the threshold, no repeated question, the move accepted, a valid host answer and no name leaked by the host. The tests run it offline with a scripted model, which checks the cases, not the quality of play. Live, a question the facts don't settle goes to the model as the user's stand-in, with the brief a companion host gets. The live run needs `--live` and Groq budget. One case has been run twice ([results](../backend/eval/README.md#20-questions)). The second time, the team solved it on attempt 19 by reasoning from the clues, but two companions named a hunch before guessing opened, one turn failed on a two-in-one question, and some replies were cut short at a dash.

## Not done or not verified

- Nobody has played it by hand against the real backend, and the live evaluation has run one case of eight. The automated tests use scripted model replies, and the screen has been tested in jsdom only, not in a real browser.
- Lines aren't read aloud.
- A companion host, like the evaluation's stand-in for the user, may answer Sometimes more than it should; the one live run gave 8 Sometimes in 18 answers, some doubtful.
- Before guessing opens, a reply that names a hunch is refused only when the hunch is a name the bank knows, so "AC" got through.
- Reading a question into a fact, spotting a repeated question and spotting a guess dressed as a question are pattern matching. A question that asks whether something is mainly or only so is left to the model. They catch the usual English, Hinglish and Hindi wordings, not every one, and leave the rest to the model or the user.
- Deduplication of two requests for the same turn is per process. Across workers, the turn and try checks still stop a second save, but both may call the model.
- The model proposes each companion's question or guess and, when the facts don't cover a question, a companion host's answer. The game checks and records every move and decides every result ([decision](DECISIONS.md)).
