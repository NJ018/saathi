# Quiz Battle

The user and one to three companions answer the same multiple-choice questions at the same time. Everything runs on the server without a model: the question banks, the clock, companions' answers, scoring and reactions. A match makes no provider call unless the user writes in table talk. Everything a quiz shares with the other games is in [architecture](ARCHITECTURE.md#play-together-games).

## How a match works

1. **Setup.** The user picks one to three companions, a category and a length. There is no difficulty: everyone gets the same questions and the same time. Categories are Surprise Me (the default), Movie Trivia, Guess the Movie, Guess the Object, Back to Childhood and Brain Teasers. Lengths are Quick (5), Classic (10, the default) and Extended (20).
2. **Ready.** The server picks the questions when it creates the match, and saves a copy of each one with its choices already shuffled. The match waits for the user to start.
3. **Question.** The user's `next` action opens a question and starts its clock. The deadline is kept on the server. The browser gets the question, its choices and the time left, but not the answer or anyone else's choice.
4. **Answers.** Everyone answers once. Companions' answers are planned when the question opens, and the screen shows only whether each companion has locked in.
5. **Reveal.** The question closes at its deadline, or as soon as everyone has answered. The reveal shows the answer, each player's choice and the scores.
6. **Over.** After the last question, the result screen shows places, scores, right answers, best run and average time, plus a review of every question. It offers Play again, Change category, Change companions and Back to games.

Pause works only between questions. Restart, End match, reload, a second tab and a server restart all go through the shared match rules.

## Time and scoring

- **Time.** 30 seconds a question, more for long ones, never over 45. The time is 18 seconds plus one for every 15 characters, rounded up to 5 seconds. Only length counts, so no question is labelled hard.
- **Late answers.** An answer up to one second late still counts, to cover the trip from the browser (`GRACE_MS`). Until that second has passed, a refresh from another tab can't close the question on the user.
- **Points.** 100 for a right answer, and nothing for a wrong answer or no answer. Equal scores share a place. The user's `outcome` is `win` for sole first place, `draw` for a shared first place, and `loss` otherwise.
- **The clock on screen.** The countdown runs from the time left when the server last answered, and asks for news when `refresh_in_ms` says a companion is due or the time is up. The browser's clock never decides anything.

## Question banks

Five JSON files in [quiz/questions/](../backend/app/games/quiz/questions/) hold 1,207 questions. [bank.py](../backend/app/games/quiz/bank.py) reads them once per process and never sends them to the browser.

- **Checks.** A question is playable when it is well formed and its answer is exactly one of two or four distinct choices. Problems are collected by file and position, never by text, so one bad record can't stop the game.
- **Identity.** A question's ID is a hash of its category and normalized text. It stays the same across processes, and when the file is reordered or reformatted, or its choices change.
- **Duplicates.** Exact duplicates keep one copy. Duplicates whose answers or choices disagree are all dropped. Near-duplicates (the same answer and at least half the same words) share a `group`, and a match asks at most one question from a group. Questions about the same film, object or game share a `topic`. All of this is plain Python, with no embeddings or model.
- **Review.** [review.json](../backend/app/games/quiz/review.json) excludes questions by ID, with the reason, and never edits the source files. On 13 December `brain-teasers.json` was read in full and 26 of its questions excluded as wrong, doubtful or ambiguous. The other four files have only had structural checks, so their facts aren't verified.
- **Today.** 1,172 playable questions: 200 each in the four files first written in Hinglish and 372 Brain Teasers, first written in English. 26 are excluded on review and 9 are duplicate copies. 35 Brain Teasers have two choices; the rest have four. Every record holds both languages since Phase 5D. The bank's `version` changes when playable content changes (`bbb3cfc008217` since 5D, `b8b12beeac56c` before). A saved match keeps its own copies, so a change never affects a match already started.
- **Choices.** Choices are shuffled for each match. Choices about the whole set ("All of these", "None of these") stay at the end. A question whose choices name another by position ("both A and B", "option C") can't be shuffled, so it is left out as `order_sensitive`. None of today's questions are.
- **Two languages.** A record holds its question, answer and every choice in English and Hinglish. It names the language it was first written in and carries its ID, which must be `question_id` of that wording, so a translation keeps the question's ID, review exclusion and history:

  ```json
  {"id": "q810bd6e27547629f", "category": "brain-teasers", "language": "english",
   "question": {"en": "Which planet is known as the Red Planet?", "hinglish": "Kaunsa planet Red Planet kehlaata hai?"},
   "answer": {"en": "Mars", "hinglish": "Mangal"},
   "choices": [{"en": "Venus", "hinglish": "Shukra"}, {"en": "Mars", "hinglish": "Mangal"},
               {"en": "Jupiter", "hinglish": "Brihaspati"}, {"en": "None of these", "hinglish": "Inme se koi nahi"}]}
  ```

  Each language is checked as a record of its own, the answer must be the same choice at the same position in both, and a whole-set choice stays last in both. Failures are `unknown_language`, `bad_translation`, `partly_translated`, `missing_id`, `id_mismatch` and `answer_mismatch`, besides the usual codes. A plain record may carry `id` and `language` too, and its `id` must then match. The loaded question keeps its original wording, and `in_language` gives either with each choice in its place; a match uses the one for its [content language](#languages). Copies of a duplicate must agree on their translation, and a translated copy is kept over an untranslated one. The version of an untranslated bank is computed as before. See [Phase 4](HANDOFF.md#bilingual-bank-loaders-phase-4-b0ea903).

## Languages

Since Phase 5D a match shows its questions in one content language, set from the account's saved preference when the match is created (`content_language`): English for English, Roman Hinglish for Hindi and Hinglish, and English when the preference is missing or unknown. `rules.new_state` copies each question in that language, as plain strings, and saves `content_language` in the state. It stays fixed for the match, so a preference changed mid-match takes effect at the next match or Play again.

- **Letters and answers.** The answer is the same choice at the same position in both languages, and the shuffle depends only on the number of choices, so the same seed gives the same letters, the same right letter and the same companions' answers in either language. Whole-set choices ("None of these", "Inmein se koi nahi") stay last in both.
- **Time.** The time allowed and companions' reading time come from the length of the text shown, by the same rule as before. In the language a question was written in, its time is unchanged. Shown in the other language, 25 Brain Teasers gain 5 seconds and 11 lose 5; no time in the four Hinglish categories changes.
- **History.** Questions are chosen and remembered by ID, so a question seen in one language counts as seen in the other.
- **Saved matches.** A match saved before 5D has no `content_language` and keeps the text it copied, its letters and its old `bank` version; it plays and is reviewed as before. Play again starts a new match in the account's current content language.
- **Table talk** follows the language the user writes in, as at every table. The prompt names the last closed question in the match's language, so an English quiz can be talked over in Hinglish.
- **Translation.** Written by hand for Phase 5D, without a translation service. Hindi object, food and game names have one English name each (Tawa is Griddle, Kanche is Marbles); film titles, songs, people and characters keep their names. Where a brain teaser's trick lives in English words or letters (number words, letter riddles, puns, vocabulary questions, anagrams), the Hinglish keeps those words in English. One puzzle, "W-L-C-N-I-T-?", spells the initials of its own English question, so its Hinglish wording frames the whole English question ("Ek puzzle card par likha hai: 'Which letter comes next in this series: W-L-C-N-I-T-?' Iska jawaab kya hai?") instead of translating it, with the project owner's approval ([handoff](HANDOFF.md#corrections-approved-before-phase-6-uncommitted)).

## Choosing questions

[selection.py](../backend/app/games/quiz/selection.py) works like a shuffle bag for each account, with no new table:

1. History comes from the account's saved quiz matches. A question counts as seen once a match has shown it.
2. Questions an unfinished match has picked but not shown yet are held for that match. A finished, abandoned or restarted match frees them.
3. Unseen questions come first, in random order. Seen ones are used only when too few unseen ones are left: the fewest showings first, then the longest ago.
4. Surprise Me gives each category an even share, but gives up the share rather than pass over an unseen question for a seen one.
5. One question per near-duplicate group, and different films or objects where possible. The order avoids the same category or topic twice in a row where it can.

Two tabs could start matches at the same moment and pick the same questions. To prevent that, `setting_up` in [services/games.py](../backend/app/services/games.py) starts one quiz at a time per account: an asyncio lock in each process, plus a transaction-scoped PostgreSQL advisory lock across processes. If a category hasn't enough free questions, creation fails with 409 `not_enough_questions`, and the message says how many are free.

## Companions

[players.py](../backend/app/games/quiz/players.py) decides each companion's answer and timing locally when the question opens. The plan is saved with the match, and the user's answer never changes it.

- **Knowing.** A companion knows the answer with a 52% chance, adjusted by small strengths per category from their persona description (never from gender, age or relationship), and kept between 30% and 80%. Otherwise they guess among all the choices, so two-choice questions are easier for them too.
- **Timing.** Each character has a pace: quick (about 8 s), steady (11 s) or deliberate (14 s), plus reading time for long questions. 3% of answers never come, and one in ten of the rest comes late in the question. Once the user has answered, anyone still thinking answers within a few seconds, so nobody waits for the clock.

## Reactions and table talk

- **Reactions.** [commentary.py](../backend/app/games/quiz/commentary.py) has 432 local lines: 12 events × 9 characters × English, Hinglish and Hindi. A line comes only after a question closes. Streaks and comebacks always get one. A change of lead usually gets one. An ordinary result gets one only after a quiet question, about half the time. The last question uses the shared win, loss and draw lines. The user is never given gendered verbs, and only Papa and Maa use `{child}`.
- **Table talk.** The server refuses chat while a question is open (409 `question_open`), so nobody can hint at an answer. The screen holds a message written during a question and sends it when the question closes. If another tab has opened a question, the message waits until the match moves on, and the screen asks for the latest match. The companion's prompt describes the scores, the open question by number only, and the last closed question with its answer.

## What is saved

Quiz Battle uses the three game tables with no migration. `state` holds `schema`, `rules`, `bank` (version), `content_language` (since Phase 5D), `category`, `length`, `players`, `questions`, `index`, `phase`, `scores` and `behind`. Each question keeps its text and shuffled choices (in the match's language), answer letter, seconds, `shown_at`, `deadline`, `closed_at`, companions' plans and every seat's answer with its time. The user's actions and each companion's answer are saved as `game_moves`, each for its own seat.

## Tests

- **Backend.** 209 tests: `test_quiz_bank.py` (20), `test_quiz_selection.py` (16), `test_quiz_rules.py` (34), `test_quiz_players.py` (18), `test_quiz_commentary.py` (43, including a check for gendered verbs), `test_quiz_api.py` (47, with a fake clock) and `test_quiz_language.py` (31). They cover the bank, history and holds, two tabs at once, the grace second, pausing, restarting, conflicts, table talk and the companion's prompt. The two-tab test fails when the setup lock is removed. `test_quiz_language.py` covers both wordings of every question, IDs, exclusions and duplicates, each preference, letters, whole-set choices, two-choice questions, timers, scores and companions' answers in both languages, history across languages, pre-5D matches, a preference change, and Hinglish table talk about an English quiz. `test_bank_languages.py` pins the original wording and checks the migration kept every ID, review exclusion and count.
- **Frontend.** `quiz.test.js` covers the display helpers. `interactions.test.js` has six quiz tests: setup without a difficulty, a whole match through to the record and history, running out of time, held table talk (which fails without the guard against resending), Play again and Change category, and resuming a paused quiz. `fakeQuiz.js` adds the quiz to the fake `/games` server.

## Known limits

- Facts in `movie.json`, `movie-clue.json`, `nostalgia.json` and `object-guess.json` haven't been checked. Where the banks came from, and their licence, aren't recorded.
- The translations haven't been read by a native speaker, and the facts behind them are no more checked than before. Hindi-preference accounts get Roman Hinglish, not Devanagari. The interface around the questions (category names, buttons) is still English, and the local reactions still use the saved preference, so a Hindi account reads Devanagari reactions beside Roman Hinglish questions.
- History lasts as long as the matches. Deleting a match forgets what it showed.
- Each new quiz reads the state of every quiz match the account has saved. That is fine for hundreds of matches. With many more, a separate history table would be faster, and would need a migration.
- The PostgreSQL advisory lock hasn't been tested; the test suite runs on SQLite.
- Not yet played by hand in a browser, on a phone, with a screen reader, or in Safari or Firefox.
