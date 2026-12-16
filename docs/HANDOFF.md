# Development handoff

**Last updated 16 December 2026.** Code baseline: `6b8b1ae` ([Word Games removed](#word-games-removed-6b8b1ae) from Play Together) on `main`, one commit ahead of `origin/main`, so CI hasn't run on it yet. Before it, `588b577` added the [one game record panel](#one-game-record-panel-588b577) on Play Together, where all three CI jobs [passed](https://github.com/NJ018/saathi/actions/runs/49790152040), as they did for its documentation commit `b173109`. Before that, `0db5625` made [20 Questions for two](#20-questions-for-two-0db5625) (CI [passed](https://github.com/NJ018/saathi/actions/runs/49746224448)), `b212862` fixed what 20 Questions' first live evaluation found, and `5fe6f87` made [20 Questions](#20-questions-5fe6f87) playable, and all three CI jobs [passed](https://github.com/NJ018/saathi/actions/runs/49642521460) for it. Before it, `0ecde61` recorded the pacing rule, `7b903cd` paced Would You Rather's explanations, `f912616` laid Would You Rather out like Ludo, `774faed` made Would You Rather playable, `c223858` moved the Would You Rather questions beside their engine, `afb136b` made [Truth or Dare](#truth-or-dare-afb136b) playable (CI [passed](https://github.com/NJ018/saathi/actions/runs/49110968368)), and `a16dac3` Quiz Battle. Between `a16dac3` and the previous code change, `4c137a7` (Carrom removed), the commits add or move only data, images and documentation: Quiz Battle's question banks (`ab214db`) and their move to `backend/app/games/quiz/questions/` (`f358d80`), and the move of the portrait originals from `persona_image/` to `frontend/art/personas/` (`e432d5d`, docs `98da683`). The project owner commits and pushes. `c4c1418` added `truthordare.json` at the repository root. `d842eef` moved the bank to `backend/app/games/truth_or_dare/prompts.json`, where the latest refinement is recorded below. The main gaps: nobody has played 20 Questions, Truth or Dare or Would You Rather by hand or with the live model (20 Questions has been tested in jsdom only) (Would You Rather has run in headless Chrome against the tests' fake API), nor Quiz Battle in a browser, a hinted crisis can still [go without the helpline](#known-bugs-and-unresolved-issues), long chats are formulaic, shared table talk has never been tried with Groq, nobody has played Chess by hand, and `main` isn't protected.

## Start here

1. Read [AGENTS.md](../AGENTS.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md), then run `git status --short --branch` and `git log -5 --oneline`.
2. Use `frontend/` and `backend/`. Find the route or data flow in [ARCHITECTURE.md](ARCHITECTURE.md) or [API.md](API.md), and check [FEATURES.md](FEATURES.md) before assuming a screen is real.
3. Read [DATABASE.md](DATABASE.md) before changing browser keys, account scoping, history keys or retention. Keep environment values and user records out of inspection output.
4. **Check which database the local backend is using** (see [unresolved issues](#known-bugs-and-unresolved-issues)). Starting the backend applies pending migrations, so use a scratch `DATABASE_URL` and `CHECKPOINT_PATH` for schema experiments.
5. For a new backend feature, follow the [layout](API.md#response-conventions). Get approval before adding an Alembic revision ([workflow](DATABASE.md#migrations)), and reserve budget through `app.services.usage` before any new Groq or ElevenLabs call.
6. Pushes to `main` and pull requests into it run [CI](CI.md). Check that it passed for the commit you start from.

## Word Games removed (`6b8b1ae`)

Done on 16 December from a pasted request and committed as `6b8b1ae`, which isn't pushed yet, so CI hasn't run on it. Word Games was a setup preview with no backend engine. Removed: its entry in `lib/games.js`, its row in Recommended games (`PlayTogether.jsx`, which now lists only Would You Rather), the "More games in preview" tag beside the Play Together heading, the All games line that called it a setup preview (now "Every game here is ready to play."), and `public/images/games/word-games.jpg`, which nothing else referred to. Home's Play together shortcut now reads "Ludo, chess, quizzes and more" with no Preview badge, and still goes to `/play-together`.

- **Kept.** Setup's preview path (the Preview tag in `GameCard.jsx`, Preview match in `CompanionPicker.jsx`, `MatchPreview.jsx` and `showPreview`), which no game reaches now ([decision](DECISIONS.md)); `.game-tone-honey` and `.play-heading > .game-tag` in the CSS, now unused; the three-column grid, whose last row on wide screens now holds one card; routes, the record panel and every API contract. The Recommended button's label still says "Preview Would You Rather setup", as before.
- **Backend.** Unchanged. It never registered `word-games`, so a request for it gets 404 `not_found` like any unknown game (the Carrom cases in `test_games_api.py` cover that), and no saved match can be a Word Games one.
- **Tests.** In `tests/interactions.test.js`, the catalogue test expects exactly the seven playable games, none tagged Preview, Recommended games holding only Would You Rather, and the same seven in the record dropdown. The Carrom test also checks that Word Games has no card, button, picture, recommendation, dropdown option or copy on the page, then opens Would You Rather from its recommendation and checks its 2, 3 and 4 player counts where it used to check Word Games' setup. The Home test expects one Preview badge and the shortcut's new text and link. Two tests that recognised Play Together by "More games in preview" now use its subtitle.
- **Validation.** Frontend 300 passed; build passed (583.4 kB, 166.8 kB gzipped, the same size warning, and no Word Games picture in the output); backend 2,120 passed with `-W error`. Not checked in a browser.

## One game record panel (`588b577`)

Built on 16 December from a pasted request and committed as `588b577`, where CI [passed](https://github.com/NJ018/saathi/actions/runs/49790152040). Play Together's seven record cards, which sat above All games, are now one panel after the game grid and before Recently played: a "Your game record" heading, a Game dropdown listing every playable game in catalogue order (Ludo first), and that game's record only. Choosing another game swaps the record in place from the stats the page already loads, with no request. The choice is kept while a match is open and resets to Ludo on reload. Each game's rules for its record are unchanged; an empty record is a dashed box with a one-line note, the size of a row of numbers.

- **Files.** `PlayTogether.jsx` (placement and the chosen game), `PlayHistory.jsx` (`PlayRecords` is the panel, `PlayRecord` its body), `tictactoe.css` (panel styles, dark theme, three tiles a row and a full-width dropdown at 490 px and under), `ludo.css` (the old card grid's rules removed), `tests/interactions.test.js`.
- **Tests.** A helper chooses a game before every record check. The catalogue test checks the panel comes after All games and before Recently played, that it is the only record, the options and the default, and each game's empty record. The Tic-Tac-Toe test chooses its game before playing and finds it still chosen afterwards.
- **Validation.** Frontend 300 passed; build passed (583.7 kB, 166.9 kB gzipped, the same size warning). In headless Chrome against the tests' fake API, at 1280, 1024, 390 and 360 px: the panel is below All games and above Recently played, shows one record, is 160 px tall on desktop with or without numbers (221 to 266 px on phones, where the dropdown and the tiles wrap), nothing overflows, and changing the game leaves the scroll position where it was. Tab reaches the dropdown, which shows a 2 px focus ring, and the arrow keys change the game. Dark mode was checked on a phone and the desktop. CI passed the same tests and build. Not checked: Safari, Firefox and a screen reader.

## 20 Questions for two (`0db5625`)

Built on 16 December from a second pasted specification ("Correct 20 Questions Gameplay — Competitive Two-Player Alternating Turns", not kept in the repository), which replaces the one-host team game below where they conflict. Committed as `0db5625`, where CI [passed](https://github.com/NJ018/saathi/actions/runs/49746224448). How it works now is in [TWENTY_QUESTIONS.md](TWENTY_QUESTIONS.md).

- **Rules.** The user and one companion each keep a secret word from one category (or Surprise Me, picked by the server and shown to both). The companion's is drawn from the bank when the user's locks, never the same thing by any name. The user goes first and turns alternate; each player has 20 attempts, spent only by their own answered questions and judged guesses. A player who runs out only answers; both out is a draw. The companion may guess after 10 to 15 of its own answered questions. Result: `win`, `loss` or `draw`, recorded as the match outcome. Stopping early is abandoning.
- **Backend.** [rules.py](../backend/app/games/twenty_questions/rules.py) rewritten (`schema: 2`); new [legacy.py](../backend/app/games/twenty_questions/legacy.py) for matches saved before (`schema` 1: view, preview and End only, erased as before); [engine.py](../backend/app/games/twenty_questions/engine.py) dispatches between them and adds `result`. [services/twenty_questions.py](../backend/app/services/twenty_questions.py): the turn prompt lists only the companion's own clues and says the user's questions are about its own secret; only the answer request carries its secret; the closing lines are for win, loss and draw. `schemas/games.py`: setup is `{category, secret?, aliases?, from_bank?}`, `category` `surprise` by default. `config.py`, `.env.example`, `backend/README.md`: `TWENTY_QUESTIONS_GUESS_REACTIONS` removed. The evaluation has nine two-player cases.
- **Shared code touched.** One line in `services/games.py` `save_moves`: a talking engine with a `result` sets `match.outcome`. Truth or Dare and Would You Rather have none and are unchanged; their suites pass.
- **Frontend.** `lib/games.js` (two players only), `CompanionPicker.jsx` (one companion, a category section below the companions), `TwentyQuestionsMatch.jsx`, `TwentyQuestionsResult.jsx`, `lib/games/twentyQuestions.js` and `twenty-questions.css` rewritten, `PlayHistory.jsx` (20 Questions now has a won, lost and drawn record). Tests: `tests/fakeTwentyQuestions.js` and `tests/twentyQuestions.test.js` rewritten, the 20 Questions section of `tests/interactions.test.js` replaced, and `tests/fakeGames.js` updated.
- **Persistence.** No table, column or migration. The project owner approved the new `state` shape without a migration on 16 December. Old matches are kept, not migrated.
- **A test bug found on the way.** The first version of the restart test read the match after its client had closed, which opened a database connection nobody closed and failed a later test under `-W error` depending on garbage collection. The read now happens inside the client block.
- **Validation.** Backend 2,120 passed with `-W error` (rules 105, API 45, evaluation 18 for 20 Questions). Frontend 300 passed (14 helper and 14 interaction tests for 20 Questions); build passed (583.5 kB, 166.8 kB gzipped, the same size warning), and the same in CI. Not run: a real browser, the live evaluation.
- **Not done:** play in a real browser and by hand, any live run of the two-player game, a check that a custom secret belongs to its category, and catching a table-talk reply that describes the companion's secret without naming it. An abandoned match shows no duration.

## 20 Questions (`5fe6f87`)

Built on 16 December from a pasted specification ("Implement Complete Multi-Companion 20 Questions Game in Saathi", not kept in the repository) in its seven phases. Committed as `5fe6f87`, where CI [passed](https://github.com/NJ018/saathi/actions/runs/49642521460). The fixes from the live evaluation, below, came after it. How it works is in [TWENTY_QUESTIONS.md](TWENTY_QUESTIONS.md).

| Phase | State |
| --- | --- |
| 1. Inspection, baseline | Done. Baseline: backend 1,952 passed, frontend 272 passed, build passed. No 20 Questions data existed, so the mystery bank was written for the game. |
| 2. Engine: hosts, locked mystery, counter, rotation, threshold, results | Done. `app/games/twenty_questions/` (`rules.py`, `engine.py`, `lines.py`, `__init__.py`). |
| 3. Mystery bank and host logic | Done. `mysteries.json` (180, 12 in each of 15 categories), `bank.py`, `selection.py` (Truth or Dare's), `wording.py` (judging, repeats, reading a question into one of 103 facts). `tests/test_twenty_questions_rules.py`, 92 passed. |
| 4. Companions' turns through the chat pipeline | Done. `GameAction` on `TurnContext`, split off in the respond node, reviewed by the checker; `services/twenty_questions.py` (`plan_action`, `plan_answer`, `request`, `write_request`); `social.SOLVERS`. |
| 5. Shared clues, rotation, reactions, isolation | Done. Lines through Truth or Dare's `speak_next`. `tests/test_twenty_questions_api.py`, 40 passed. Evaluation in `backend/eval/twenty_questions.py`, run offline by `tests/test_twenty_questions_eval.py` (12). |
| 6. Frontend | Done. `components/games/twentyQuestions/` (`TwentyQuestionsMatch.jsx`, `TwentyQuestionsResult.jsx`), `lib/games/twentyQuestions.js`, `twenty-questions.css`; setup in `CompanionPicker.jsx`, the history line, the catalogue entry made playable. `tests/twentyQuestions.test.js` (12) and 10 interaction tests with `tests/fakeTwentyQuestions.js`. |
| 7. Docs, final regression | Done, except most of the live evaluation (one case run on 16 December, [results](../backend/eval/README.md#20-questions)) and a real browser. Backend 2,112 passed with `-W error` (after the fixes from the live evaluation), frontend 294 passed, build passed (583 kB, 166 kB gzipped, with the existing size warning). |

To know before changing it:

- **Retention:** the rule approved for Truth or Dare and Would You Rather, reused, so no new approval was sought. The mystery (the user's secret too), threshold, clues and conversation are in `state` while the match is unfinished; ending, abandoning or restarting erases the secret and every written word, keeping counts, answer words, verdicts and the bank mystery's ID and name. No migration.
- **Engine.** A third `TalkingEngine`. Phases `secret`, `acting`, `answering`, `judging`, `over`. `owed` says what a companion owes next (`line`, `action` or `answer`), and `/speak` does that one thing. Every request is counted on the turn (`tries`) and the match (`chat_turns`) before it is made, and saved only if `owes(turn_id, kind, tries)` still holds. A finished game stays `over` on an active match until the app ends it after the closing lines.
- **The secret never reaches a guesser.** `rules.view` shows it only to a user who hosts (`secret`), and never shows the threshold or a bank mystery's ID or facts. `guesser_cue` and `line_cue` are built from the public log. Only `host_cue` reads the mystery. The API tests check prompts, state and logs for the secret.
- **AGENTS.md exception.** The model proposes companions' questions and guesses and, when facts don't cover a question, a companion host's answer. The rules accept or refuse; the engine counts and judges. AGENTS.md and [DECISIONS.md](DECISIONS.md) record it.
- **Shared code touched**, each kept backward compatible and covered by the existing suites: the chat graph (`context.py` `GameAction` with `style`, `state.py` `game_action`, `nodes/respond.py` `split_action` and the extra keys, `nodes/checker.py` the review, `asks` and the first-try-only `game_style`; nothing changes without `TurnContext.action`), `api/chat.py` (`complete_turn(action=)`), `api/games.py` (`/speak` returns the proposed move), `services/games.py` (`talk_service`, an optional `prepare` at create and restart, a setup the rules refuse is 422), `schemas/games.py` (setup and five moves), `personas/social.py` (`SOLVERS`, `solves`), `games/__init__.py`, `config.py` and `.env.example`. `test_ludo_api.py` and `test_ludo_engine.py` list `20-questions` among the games; nothing was loosened. On the frontend, `CompanionPicker.jsx`, `MatchRoom.jsx`, `PlayTogether.jsx`, `PlayHistory.jsx`, `lib/games.js` and `main.jsx`.
- **Frontend.** The page merges events by `seq` and keeps them, because ending erases the server's copy, and remembers the answer for the result. Lines are paced by `upTo` as in Would You Rather (`CLUE_PACE.gap`, `[0, 0]` in tests except the pacing test), and the card's attempt count, clues and result wait for the line that announces them. In jsdom tests, compare `Boolean(query…)` rather than `assert.equal(element, null)` inside `waitFor`: printing a jsdom node on every failed poll exhausted memory and killed the test process.
- **Live evaluation, one case, twice.** `fridge-acceptance` ran against Groq on 16 December. First run: the rules held (no early guess, no mystery in a guesser's prompt, a refused move became a failed turn with no attempt used), but the script answered 16 of 18 questions Not sure, "cord ya power cable" failed two turns, and replies were the question behind a fixed opener that another companion copied. Three fixes followed: the eval's user answers through the model when facts don't settle a question (`model_answer`); `wording.read` reads more storage questions, no longer reads "paani garam karna" as `served_hot`, and leaves "mainly"/"only" questions to the model; the two-in-one refusal says to drop the "ya"; and `GameAction.style` (checked first try only, in `checker.game_style`) sends back a reply that opens like an earlier line or only repeats its question. Second run: solved by Meera on attempt 19, 52 calls. Still open: a two-in-one question failed one turn; hunches like "AC" named before guessing opens get through, since they aren't bank names; the stand-in, and so a companion host, says Sometimes too readily; retries aren't re-checked, so openers still repeat; and telling guessers not to repeat the question left four replies cut off at a dash. Next, ask for a complete sentence that may include the question, and consider giving a style retry its own try so it can't cost the turn. [Results](../backend/eval/README.md#20-questions)
- **Not done:** play in a real browser and by hand, seven of the eight live evaluation cases, a read of the 180 mysteries' facts by a person, and reading lines aloud. Deduplicating two requests for the same turn is per process.

## Would You Rather (`774faed`)

Built from `would_you_rather_prompt.md` (repository root, committed with it) in its seven phases. Committed as `774faed`, where CI passed. How it works is in [WOULD_YOU_RATHER.md](WOULD_YOU_RATHER.md).

| Phase | State |
| --- | --- |
| 1. Inspection, dataset check, baseline | Done. Baseline: backend 1,800 passed, frontend 249 passed, build passed. Dataset: 2,000 questions, all Hinglish, 1,100 universal and 100 per companion, 14 categories as specified, unique IDs, no repeated question or option pair (either order). The 100 `impossible_choices` (fictional rescue dilemmas) are all adults only and not group safe. |
| 2. Engine: rounds, selection, option order, hidden votes, reveal, skip, end | Done. `app/games/would_you_rather/` (`bank.py`, `selection.py` reusing Truth or Dare's, `rules.py`, `engine.py`); `tests/test_would_you_rather_{bank,rules}.py`, 67 passed. |
| 3. Decision contract through the chat pipeline | Done. `TurnContext.choice`, `selected_option` in the respond node, parser, checker and graph state; `complete_turn(choice=)`; `social.DECIDERS`, `decides()` and `CHOICE_SCENARIOS`. `tests/test_would_you_rather_choice.py`. |
| 4. Parallel votes, partial failure, reveal | Done. `app/services/would_you_rather.py` (`choose_all`, `choose`); `/speak` dispatches through `games.talk`. `tests/test_would_you_rather_api.py`. |
| 5. Reactions, follow-ups, custom questions through the service | Done. Lines after a reveal use Truth or Dare's `speak_next` with `plan_line` and this game's limit. Evaluation cases in `backend/eval/would_you_rather.py`, run offline by `tests/test_would_you_rather_eval.py`. Backend 1,952 passed. |
| 6. Frontend | Done. `components/games/wouldYouRather/` (`WouldYouRatherMatch.jsx`, `WouldYouRatherResult.jsx`), `lib/games/wouldYouRather.js`, `would-you-rather.css`; a Category choice in setup, the history line. `tests/wouldYouRather.test.js` (9) and 8 interaction tests with `tests/fakeWouldYouRather.js`. |
| 7. Docs, final regression | Done, except the live evaluation (needs approval and Groq budget). Backend 1,952 passed with `-W error`, frontend 266 passed, build passed (553 kB, 159 kB gzipped, with the existing size warning). |

To know before changing it:

- **Retention, approved by the project owner on 13 December:** the same as Truth or Dare. Questions, revealed choices, explanations and talk are kept in `state` while the match is unfinished; ending, abandoning or restarting erases the text and every individual choice, keeping counts, agreement totals and question IDs. No migration.
- **Engine.** A second `TalkingEngine` (`talks = True`). The round lives in `state["turn"]` so Truth or Dare's line writing can be reused for the lines after a reveal. Moves (no model): `next {category?}`, `ask {question, option_a, option_b, to: companion|everyone}`, `vote {option: A|B}`, `pass`, `retry`, `reveal` (go on without a companion who failed), `say`, `skip`, `end`. Options are shown in an order fixed when the round starts (`flipped`), and votes are kept as the letters shown. Companions' choices are hidden in `turn.votes` until everyone expected is in; the view shows only thinking/ready/failed. Surprise Me leaves out `impossible_choices`.
- **Protocol change:** `TalkingEngine.begin` takes `options`, and `options_of` returns them for a restart; Truth or Dare's engine accepts and ignores them.
- **Backend.** `TurnContext.choice` (the two options) makes the respond node ask for `selected_option` in the same JSON as `reply`, and the checker require it. `services/would_you_rather.py` runs every due companion's choice at once in background tasks (each saved in its own session, retried on a version clash, only if the round and try still match) and hands lines after the reveal to Truth or Dare's `speak_next`. `/speak` dispatches by game through `games.talk`; `games.talk_service` picks the service, with per-game match limits. Settings `WOULD_YOU_RATHER_*`; the schema has the moves and `would_you_rather: {category}` on create.
- **Frontend.** Choices are hidden until the reveal, which animates the bars for 2.4 seconds (skippable, off with reduced motion) and labels each portrait "Chosen by …". A failed companion can be tried again or left out. **Ask your own** sends a question to one companion or everyone; **Talk it over** sends a message after the reveal. Every move is tried once more on `version_conflict` if it is still legal. The summary shows questions played and how often everyone agreed, with no winner.
- **Shared code touched**, each kept backward compatible: `base.py` and Truth or Dare's engine (`begin(options)`, `options_of`), `services/games.py` (`talk` and `talk_service`; the old `speak` name shadowed the commentary function), `services/truth_or_dare.py` (`speak_next` takes `plan` and `per_match`), `api/games.py` and `api/chat.py`, the chat graph (`context.py`, `state.py`, `nodes/understand.py`, `respond.py`, `checker.py`; nothing changes without `TurnContext.choice`), `personas/social.py`, `schemas/games.py`, `config.py` and `.env.example`. On the frontend, `CompanionPicker.jsx`, `PlayTogether.jsx`, `PlayHistory.jsx`, `MatchRoom.jsx`, `lib/games.js` and `main.jsx`. Ludo's two catalogue tests now list `would-you-rather`, and two interaction tests that used it as the preview example or listed playable games were updated; nothing was loosened. Every other game's tests pass.
- **AGENTS.md exception.** The model chooses each companion's side, the one place a model picks a move. It decides no result, and the choice is accepted only as A or B for the round and try asked for. AGENTS.md and [DECISIONS.md](DECISIONS.md) record it.
- **Paced explanations (`7b903cd`).** Companion lines that arrive together go up one at a time, each 2 to 5 seconds after the line before it (from the line's number through Ludo's `vary`, not `Math.random`), with "<Name> is typing…" first. The card's reveal stays simultaneous. `act()` and a new round show everything waiting at once, a pause holds playback, and unmounting drops the timer. The page filters `position.events` by `upTo` (a seq), so nothing is fetched, duplicated or reordered. Tests set `CHOICE_PACE.gap` to `[0, 0]` except the three pacing tests.
- **Layout like Ludo (`f912616`).** A follow-up request moved the match onto Ludo's `GameTable`: seats, status, the question card and every action for the question in the left column, and the conversation in a Table talk panel on the right that scrolls on its own, follows new lines only when the reader is at the end, and keeps the recipients and message box at its bottom. The panel reuses Ludo's classes (`game-conversation-tall`, `ttt-talk-form`, `table-talk-cast`), not `TableTalk`, which can't show question lines, round dividers or the choosing indicator. A finished game still shows only the summary, because its conversation is erased. Presentation only: handlers, state, requests and retention are unchanged, and no shared component or other game's file changed.
- **Not done:** play by hand against the real backend, the live evaluation, whether 2 to 5 seconds between explanations feels right, and reading explanations aloud (the spec's optional voice playback). Deduplicating two requests for the same choices is per process.

## Truth or Dare (`afb136b`)

Built from `Saathi_Truth_or_Dare_Complete_Implementation_Prompt.md` (repository root, committed in `afb136b`, deleted in `774faed`) in its seven phases, with its "Mandatory Architecture Refinements" taking precedence. Committed as `afb136b`, where CI passed. How it works is in [TRUTH_OR_DARE.md](TRUTH_OR_DARE.md).

| Phase | State |
| --- | --- |
| 1. Inspection, plan, dataset check, baseline | Done. Baseline: backend 1,655 passed, frontend 234 passed. Dataset: 1,000 prompts, all `target: user`, 600 truths and 400 dares, unique IDs, no duplicate text, boolean flags. All 250 Kiara and Aditya prompts are `adults_only` and not `group_safe`. |
| 2. Engine, rotation, prompt choice, anti-repetition, skip, lifecycle | Done. `tests/test_truth_or_dare_{bank,selection,rules}.py`. |
| 3. One companion: custom truths and dares through the chat pipeline | Done. `app/services/truth_or_dare.py`, `POST /games/matches/{id}/speak`. |
| 4. Several companions: shared context, routing, sequential replies | Done. `tests/test_truth_or_dare_api.py`. |
| 5. Behaviour profiles, pair matrix, scenarios, follow-ups | Done. `tests/test_truth_or_dare_social.py`; evaluation cases in `backend/eval/truth_or_dare.py`, run offline by `tests/test_truth_or_dare_eval.py`. |
| 6. Frontend, persistence, restoration, failure recovery | Done. `components/games/truthOrDare/`, `lib/games/truthOrDare.js`, `truth-or-dare.css`; `tests/truthOrDare.test.js` and 7 interaction tests. |
| 7. Security tests, evaluation cases, regression, build, docs | Done, except the live evaluation (needs approval and Groq budget). Backend 1,800 passed, frontend 249 passed, build passed. |

To know before changing it:

- **Retention, approved by the project owner on 13 December.** The public conversation of an unfinished match is kept in `state.events` and erased when the match ends, is abandoned or is restarted. Nothing goes to private chats, checkpoints or saved details. No migration.
- **The spec's acceptance tests (§11)** are covered with a scripted model: Aarav about Kiara and about Ananya, Papa's dare involving Maa and Maa answering Papa's actual words, a callback to an earlier line, two companions meeting the same answer in their own way, a tender answer, an opinion question, Skip, pause, end and restart while a line is being written, a failed second line retried alone, no saved details or other games' text in the prompt, no line from an absent companion, an unreadable bank, no use of companion-targeted records, one model call for a repeated or concurrent request, and every limit. The illustrative lines in the spec appear nowhere in `app/` (a test checks).
- **Shared code touched**, each kept backward compatible: `base.py` (`TalkingEngine`, `is_talking`), `services/games.py` (hooks behind `is_talking`), `graph/context.py` (`GroupContext.cue`, empty by default), `graph/group.py` (uses the cue when set), `schemas/games.py` (new actions), `config.py` and `.env.example` (`TRUTH_OR_DARE_*`). Ludo's two catalogue tests now list `truth-or-dare`; nothing was loosened. The other games' tests all pass.
- **Not done:** a browser session and the live evaluation. Deduplicating two requests for one line is per process.

## Completed this session

**Word Games removed** (`6b8b1ae`). Play Together lists only its seven playable games, and Home's shortcut no longer calls it a preview ([notes](#word-games-removed-6b8b1ae)).

**One game record panel** (`588b577`). Play Together shows one game's record at a time, chosen from a Game dropdown, below All games ([notes](#one-game-record-panel-588b577)).

**20 Questions for two** (`0db5625`). The user and one companion each guess the other's secret word, taking turns with 20 attempts each. The build notes are [above](#20-questions-for-two-0db5625). The rest of this section describes the one-host game it replaced.

**Playable 20 Questions** (`5fe6f87`). Everything is in [TWENTY_QUESTIONS.md](TWENTY_QUESTIONS.md), and the build notes [above](#20-questions-5fe6f87).

- The user and one to three companions: companions guess the user's secret, the user guesses a companion's mystery, or a group mystery anyone can host. 20 shared attempts, a hidden threshold of 10 to 15 answered questions before companions may guess, and a correct guess ends the game.
- Each companion's question or guess is one chat turn, checked by the rules; a companion host answers from facts first. Nothing is guessed in place of a failed turn.
- No migration. The secret and every written word are erased when the match ends; counts and the bank mystery's ID stay.

**Would You Rather's explanations paced** (`7b903cd`). Companions' explanations go up one at a time with a typing indicator, 2 to 5 seconds apart, in the browser only ([notes](#would-you-rather-774faed)). Frontend tests 272 passed (five new), the build passed, and in headless Chrome with the real pacing three explanations and a reaction went up 4.6, 3.4, 2.3 and 4.1 seconds apart with one request after the vote, as before. CI passed.

**Would You Rather laid out like Ludo** (`f912616`). The question and its actions sit beside a Table talk panel, as in Ludo ([notes](#would-you-rather-774faed)). Frontend tests 267 passed (one new), the build passed, and a headless Chrome run covered every state at four sizes ([validation](#validation-baseline)).

**Playable Would You Rather** (`774faed`). Everything is in [WOULD_YOU_RATHER.md](WOULD_YOU_RATHER.md), and the build notes [above](#would-you-rather-774faed).

- The user and one to three companions answer the same two-option question. Companions choose at once, through the chat pipeline, and nobody's choice shows until every choice is in. No winner, score or timer. Questions come from the bank (unseen first, by category) or from the user, to one companion or to everyone.
- A companion whose reply has no valid `selected_option` is never given a guessed one: the user tries again or goes on without them.
- No migration. Text and individual choices are erased when the match ends, is abandoned or restarts; counts, agreement totals and question IDs stay.

**Would You Rather questions moved** (`c223858`). `wouldyourather.json`, then untracked at the repository root, is now [would_you_rather/questions.json](../backend/app/games/would_you_rather/questions.json), byte for byte. At the time no code read it. [Decision](DECISIONS.md)

- 2,000 records, all Hinglish, each with `id`, `persona`, `category`, `language`, `question`, `option_a`, `option_b`, `group_safe` and `adults_only`. 1,100 are `universal` and 100 belong to each of the nine companions. 14 categories, from `love_romance` (250) to `superpowers_fantasy` (50).
- Checked locally: valid JSON, unique IDs that start with `wyr_<persona>_`, no repeated question, no question with two identical options, and true-or-false flags everywhere. 415 are adults only and 1,587 group safe. Nobody has read the content for quality or facts.
- For the engine to come: all 200 of Kiara's and Aditya's are adults only, but unlike their Truth or Dare prompts, 61 of them (33 and 28) are also marked group safe. None is in `love_romance`. Decide whether a partner asks these at a table before using the flag as it stands. Where the file came from, and its licence, aren't recorded.

**Truth or Dare prompts refined.** [prompts.json](../backend/app/games/truth_or_dare/prompts.json) now holds 1,000 user prompts for the nine companions. The rewrite kept all user prompt IDs and removed 1,000 companion entries. JSON, counts, IDs, duplicate text and eligibility flags were checked locally. The frontend tests (234), production build and backend tests (1,655) passed. [Decision](DECISIONS.md)

**Playable Quiz Battle** (`a16dac3`). Everything is in [QUIZ.md](QUIZ.md).

- The user and one to three companions answer the same questions at once. Setup has a category (Surprise Me by default) and a length (5, 10 or 20), and no difficulty. The server picks the questions, keeps a 30–45 second clock, plans companions' answers locally, marks every answer and decides places. No model call and no migration.
- Questions come from the account's own saved quiz matches: unseen first, near-duplicates once, Surprise Me shared evenly between categories, and questions held by unfinished matches kept back. Two tabs can't start quizzes at once (`setting_up`).
- The banks load with checks, stable IDs, duplicate handling and `review.json`, which excludes 26 Brain Teasers on review. 1,172 of the 1,207 questions are playable.
- Pausing and table talk wait while a question is open. The screen holds a message written during a question and sends it after.
- Results show places, points, right answers, best run, average time and a review, with Play again, Change category, Change companions and Back to games. History rows show the category and progress.
- Found and fixed while writing the frontend tests: if another tab opened a question, a held message would have been resent at once, over and over. It now waits for a newer match.

**Quiz Battle question banks** (`ab214db`, then moved). Data at the time: nothing read them until the engine above.

- Five JSON files in [quiz/questions/](../backend/app/games/quiz/questions/), each an array of `{question, category, answer, choices}` whose `category` is the file name. In Hinglish, 200 each: `movie.json` (Indian film trivia), `movie-clue.json` (a film from its plot), `nostalgia.json` (childhood games, toys and TV) and `object-guess.json` (everyday objects). In English: `brain-teasers.json`, 407. All parse, and every answer is one of its choices.
- They were committed as `quiz_questions/` at the repository root, then moved beside the engines, because answers decide results and must stay on the server. [Decision](DECISIONS.md)
- Found then, and now handled by the loader and `review.json`: `brain-teasers.json` has five questions twice (the W-L-C-N-I-T series, the 15 delegates, the two children and the day of the week, Diophantus, and the woman with seven children), and 46 of its questions have two choices where every other has four. Where it came from, and its licence, aren't recorded. Saathi is GPL-3.0.
- `130aff7` stopped tracking three `.DS_Store` files (macOS Finder data), and `ab214db` added `.DS_Store` to `.gitignore`.

**Portrait originals moved.** `persona_image/` held the full-size PNGs of the five category portraits. The app serves smaller copies from `frontend/public/images/personas/` and never loaded the folder; only `ARCHITECTURE.md` mentioned it. It's now [frontend/art/personas/](../frontend/art/personas/), with the same file names. It must stay out of `public/`, which Vite copies whole into the build. Both test suites and the build pass, and the build has no PNG from it.

**Carrom removed** (`4c137a7`)

- Carrom was a setup preview with no engine. Its entry in [lib/games.js](../frontend/src/lib/games.js) and `public/images/games/carrom.jpg` are gone. Nothing else in the app referred to it.
- The backend never had a Carrom engine, so it's unchanged: a Carrom match, game, list or stats request already gets a 404, and the game tests that use `carrom` as an unknown game still pass. No saved match can be a Carrom one, and the local database has none.
- `.game-tone-sage` and the "2 or 4 players" form of `playerCountLabel` stay. The saved-matches section uses the first, and the second is shared code.
- On wide screens the grid's last row now has two cards and an empty place, where nine cards used to fill three rows. On narrow screens the eight cards now fill four rows. The project owner chose to keep the gap rather than change the layout.
- Removing a game that has saved matches would take more than this. [PlayHistory.jsx](../frontend/src/components/games/PlayHistory.jsx) looks up each saved match's game in the catalogue and would fail on its `name`, and [MatchRoom.jsx](../frontend/src/components/games/MatchRoom.jsx) would show "Loading your match…" for good. Nothing can trigger this today, because the backend only saves Tic-Tac-Toe, Ludo and Chess matches.
- The commit missed one count: the frontend README still said "six labelled previews". A later documentation commit changed it to five.

The frontend, database schema and API contract didn't change in the work below.

**Groq's refusals** (`72b282e`)

- The model is reminded to answer in JSON after the user's latest message. If Groq refuses a reply, the retry sends the chat as data, so there is no plain reply to copy.
- Today's model hasn't been refused since. [Results](../backend/eval/README.md#live-results)

**Missed gender slips** (`72b282e`, `0ffce5b`)

- The review now recognizes 17 of the 18 slips found by hand in the live runs, and many more everyday wordings. The other is garbled. One of the 17 still got through, because a guessed gender gets only one retry.
- Fixed: a Hindi sentence containing "कहाँ" (where) was never reviewed, because it looked like "कहा" (said). Nor was whatever followed "Bolo", so "Bolo, kya karna chahte ho?" reached even someone who chose feminine forms.
- Slips barely changed in a fourth live run: 19 of the 22 scenarios were clean, up from 18.

**Repetition in long chats** (`72b282e`, `d4115c5`, only partly fixed)

- The model is shown how its last three replies ended and told not to hand the user's message back. Its grammar examples are now verb endings, because it copies whole phrases. The review sends back, once, a reply that borrows a phrase from one of the last three.
- The repeated phrase went away, but most replies still reword the user's message. Live tests looked for the cause, and [shorter rules](#pending-tasks) helped most on today's model.

**Crisis guardrail** (`0ffce5b`)

- The crisis flag comes in the same JSON as the reply, so when both attempts failed, someone hinting at suicide got a stock line. A safety model now checks the message first, and anything but a clear "OK" gets the crisis reply. [How it works](ARCHITECTURE.md#companion-response-pipeline)
- In a live test it caught all six hidden-crisis messages and cleared all ten others. [Results](../backend/eval/README.md#live-results)

## Earlier work

| Commit | Work |
| --- | --- |
| `1ace40a` | Backend foundation: Alembic (revisions 0001 and 0002), error envelope and request IDs, metadata-only logging, size and rate limits, provider timeouts, persistent daily budgets, `GET /usage`. |
| `5a4d501` | Conversation hardening: `turn_id` retries with server replay, one turn per thread, Retry/Remove/Stop waiting in Chats, temporary-chat context, multi-turn prompt context, 18+ rule on Partner saved details, turn metrics, 112 evaluation scenarios. |
| `43dcfc9` | Play Together game foundation and playable Tic-Tac-Toe: engine, Minimax opponent, saved matches (revision 0003), `/games` API, local reactions, optional table chat, real record and history. |
| `fe7a9f2` | Fix: the companion never made the opening move in a new match or rematch. |
| `475f74c` | Playable Ludo for the user and one to three companions, replacing the scripted preview. Deleting matches, paging through match history, and the Tic-Tac-Toe thumbnail fix. No migration. |
| `1eba474` | A die for each Ludo player, companions' turns shown one at a time at their own pace, a speed setting, and reactions timed to the move. No migration. |
| `ea651cc` | Continuous integration on GitHub Actions, and backend tests that can't reach real services. |
| `d0fbb7a` | Table talk allows 50 messages a match, and the app no longer shows the count. |
| `cafea1a` | A simpler Ludo screen: only table talk in the sidebar, and tokens chosen on the board. |
| `3f3b1b3` | Companions at a Ludo table hear and answer each other. No migration. |
| `8ac19ed` | Game setup shows only the names of the difficulty levels. |
| `cc3890e` | Playable Chess with python-chess and Stockfish, a GPL-3.0 licence, and a third CI job. No migration. |
| `0c2608b` | Companions keep their identity and gender straight: every request says who the companion and the user are, a local review catches slips, and 22 new evaluation scenarios. No migration. |

The [changelog](CHANGELOG.md) has the detail.

## Files created or modified

**Word Games removed** (`6b8b1ae`). Frontend: `lib/games.js`, `PlayTogether.jsx`, `HomeScreen.jsx` and `tests/interactions.test.js`; deleted `public/images/games/word-games.jpg`. Docs: `README.md`, `frontend/README.md`, and in `docs/` `ARCHITECTURE.md`, `CHANGELOG.md`, `DECISIONS.md`, `FEATURES.md`, `PROJECT_STATUS.md` and this file. The commit also added `love talk.png` (2.3 MB) at the repository root, which nothing refers to.

**One game record panel** (`588b577`): listed in [its notes](#one-game-record-panel-588b577).

**20 Questions for two** (`0db5625`). No migration. New: `backend/app/games/twenty_questions/legacy.py`. Modified, backend: the game's `rules.py` and `engine.py`, `services/games.py`, `services/twenty_questions.py`, `schemas/games.py`, `config.py`, `.env.example`, `README.md`, `eval/twenty_questions.py`, `eval/README.md` and the three `test_twenty_questions_*.py` files. Frontend: `lib/games.js`, `lib/games/twentyQuestions.js`, `CompanionPicker.jsx`, `PlayHistory.jsx`, `TwentyQuestionsMatch.jsx`, `TwentyQuestionsResult.jsx`, `twenty-questions.css`, `README.md`, and in `tests/` `fakeGames.js`, `fakeTwentyQuestions.js`, `twentyQuestions.test.js` and `interactions.test.js`. Docs: `README.md`, `AGENTS.md` (the 20 Questions rule), and in `docs/` `API.md`, `ARCHITECTURE.md`, `CHANGELOG.md`, `DATABASE.md`, `DECISIONS.md`, `FEATURES.md`, `HANDOFF.md`, `PROJECT_STATUS.md` and `TWENTY_QUESTIONS.md`. `git status` lists them.

**Playable 20 Questions** (`5fe6f87`). No migration. `git show --stat 5fe6f87` lists it all. The fixes after the live evaluation touched `wording.py`, `graph/context.py`, `graph/nodes/checker.py`, `services/twenty_questions.py`, `eval/twenty_questions.py`, the three `test_twenty_questions_*.py` files and the docs.

- Backend, new: [twenty_questions/](../backend/app/games/twenty_questions/) `__init__.py`, `bank.py`, `mysteries.json`, `wording.py`, `lines.py`, `rules.py`, `selection.py`, `engine.py`; [services/twenty_questions.py](../backend/app/services/twenty_questions.py); [eval/twenty_questions.py](../backend/eval/twenty_questions.py); `tests/test_twenty_questions_{rules,api,eval}.py`. Modified: the shared files listed [above](#20-questions-5fe6f87), `test_ludo_api.py` and `test_ludo_engine.py`.
- Frontend, new: [components/games/twentyQuestions/](../frontend/src/components/games/twentyQuestions/), [lib/games/twentyQuestions.js](../frontend/src/lib/games/twentyQuestions.js), [twenty-questions.css](../frontend/src/twenty-questions.css), `tests/twentyQuestions.test.js` and `tests/fakeTwentyQuestions.js`. Modified: `lib/games.js`, `CompanionPicker.jsx`, `MatchRoom.jsx`, `PlayTogether.jsx`, `PlayHistory.jsx`, `main.jsx`, `tests/fakeGames.js` and `tests/interactions.test.js` (10 new tests; the two catalogue tests now expect only Word Games as a preview).
- Docs: new [TWENTY_QUESTIONS.md](TWENTY_QUESTIONS.md); modified `AGENTS.md`, `README.md`, `frontend/README.md`, `backend/README.md`, `eval/README.md`, `API.md`, `ARCHITECTURE.md`, `DATABASE.md`, `DECISIONS.md`, `FEATURES.md`, `CHANGELOG.md`, `PROJECT_STATUS.md` and this file.

**Would You Rather's explanations paced** (`7b903cd`). [WouldYouRatherMatch.jsx](../frontend/src/components/games/wouldYouRather/WouldYouRatherMatch.jsx), [lib/games/wouldYouRather.js](../frontend/src/lib/games/wouldYouRather.js) (`CHOICE_PACE`, `paced`, `lineDelay`), `tests/interactions.test.js` (three tests and `choicePace`) and `tests/wouldYouRather.test.js` (two); docs `WOULD_YOU_RATHER.md`, `DECISIONS.md`, `CHANGELOG.md`, `PROJECT_STATUS.md` and this file.

**Would You Rather laid out like Ludo** (`f912616`). [WouldYouRatherMatch.jsx](../frontend/src/components/games/wouldYouRather/WouldYouRatherMatch.jsx), [would-you-rather.css](../frontend/src/would-you-rather.css) and one new test in `tests/interactions.test.js`; docs `WOULD_YOU_RATHER.md`, `ARCHITECTURE.md`, `FEATURES.md`, `DECISIONS.md`, `CHANGELOG.md`, `PROJECT_STATUS.md` and this file.

**Playable Would You Rather** (`774faed`). No migration. `git show --stat 774faed` lists it all.

- Backend, new: [would_you_rather/](../backend/app/games/would_you_rather/) `__init__.py`, `bank.py`, `selection.py`, `rules.py`, `engine.py`; [services/would_you_rather.py](../backend/app/services/would_you_rather.py); [eval/would_you_rather.py](../backend/eval/would_you_rather.py); five `tests/test_would_you_rather_*.py`. Modified: the shared files listed [above](#would-you-rather-774faed), and the catalogue lists in `test_ludo_api.py` and `test_ludo_engine.py`. `questions.json` is unchanged.
- Frontend, new: [components/games/wouldYouRather/](../frontend/src/components/games/wouldYouRather/), [lib/games/wouldYouRather.js](../frontend/src/lib/games/wouldYouRather.js), [would-you-rather.css](../frontend/src/would-you-rather.css), `tests/wouldYouRather.test.js` and `tests/fakeWouldYouRather.js`. Modified: `lib/games.js`, `CompanionPicker.jsx`, `MatchRoom.jsx`, `PlayTogether.jsx`, `PlayHistory.jsx`, `main.jsx`, `tests/fakeGames.js` and `tests/interactions.test.js`.
- Docs: new [WOULD_YOU_RATHER.md](WOULD_YOU_RATHER.md); modified `AGENTS.md`, `README.md`, `frontend/README.md`, `backend/README.md`, `eval/README.md`, `API.md`, `ARCHITECTURE.md`, `DATABASE.md`, `DECISIONS.md`, `FEATURES.md`, `CHANGELOG.md`, `PROJECT_STATUS.md` and this file.

**Playable Truth or Dare** (`afb136b`). No migration. `git show --stat afb136b` lists it all.

- Backend, new: [truth_or_dare/](../backend/app/games/truth_or_dare/) `__init__.py`, `bank.py`, `selection.py`, `rules.py`, `lines.py`, `engine.py`; [services/truth_or_dare.py](../backend/app/services/truth_or_dare.py); [personas/social.py](../backend/app/personas/social.py); [eval/truth_or_dare.py](../backend/eval/truth_or_dare.py); six `tests/test_truth_or_dare_*.py`. Modified: `api/games.py` (`/speak`), `games/__init__.py`, `games/base.py`, `services/games.py`, `schemas/games.py`, `graph/context.py`, `graph/group.py`, `config.py`, `.env.example`, and the catalogue lists in `test_ludo_api.py` and `test_ludo_engine.py`. `prompts.json` holds the project owner's refined bank, unchanged by the game.
- Frontend, new: [components/games/truthOrDare/](../frontend/src/components/games/truthOrDare/) (`TruthOrDareMatch.jsx`, `TruthOrDareResult.jsx`), [lib/games/truthOrDare.js](../frontend/src/lib/games/truthOrDare.js), [truth-or-dare.css](../frontend/src/truth-or-dare.css), `tests/truthOrDare.test.js` and `tests/fakeTruth.js`. Modified: `api/client.js` (`speakMatch`), `lib/games.js` (playable), `CompanionPicker.jsx`, `MatchRoom.jsx`, `PlayTogether.jsx`, `PlayHistory.jsx`, `main.jsx`, `tests/fakeGames.js` and `tests/interactions.test.js`.
- Docs: new [TRUTH_OR_DARE.md](TRUTH_OR_DARE.md); modified `API.md`, `ARCHITECTURE.md`, `DATABASE.md`, `DECISIONS.md`, `FEATURES.md`, `CHANGELOG.md`, `PROJECT_STATUS.md`, [eval/README.md](../backend/eval/README.md) and this file.

`git diff --name-status 5a648f2..a16dac3` gives the full list, and `git diff --stat 4c137a7..a16dac3` this session's (26 files added, 30 modified, 5 renamed and 3 `.DS_Store` files no longer tracked). Quiz Battle alone, `git show --stat a16dac3`, added 21 files and modified 29. The parts to know, newest first:

**Playable Quiz Battle** (`a16dac3`). No migration.

- Backend, new: [app/games/quiz/](../backend/app/games/quiz/) (`__init__.py`, `bank.py`, `review.json`, `selection.py`, `players.py`, `rules.py`, `commentary.py`, `engine.py`) and six `test_quiz_*.py` files. Modified: [base.py](../backend/app/games/base.py) (`TimedEngine`, `is_timed`), `games/__init__.py`, the games router (`ensure_talk_open` before table chat), schema (`QuizSetup`, `quiz` on `MatchCreate`, the `next` and `answer` actions), service (`setting_up`, `timed_setup`, `play_timed`, `settle_timed`, pausing, restarting and the companion's prompt for timed games) and repository (`game_states`).
- Three existing backend tests listed every game or took the first one, and now include `quiz-battle`: `test_chess_api.py`, `test_ludo_api.py` and `test_ludo_engine.py`. Nothing was loosened.
- Frontend, new: [components/games/quiz/](../frontend/src/components/games/quiz/) (`QuizMatch.jsx`, `QuizResult.jsx`), [lib/games/quiz.js](../frontend/src/lib/games/quiz.js), [quiz.css](../frontend/src/quiz.css), `tests/quiz.test.js` and `tests/fakeQuiz.js`. Modified: `CompanionPicker.jsx` (category and length instead of difficulty), `MatchRoom.jsx`, `PlayHistory.jsx`, `PlayTogether.jsx` (`setUpAgain`), `TableTalk.jsx` (`hint`, waiting messages), `lib/games.js` (`playable`), `lib/games/tictactoe.js` (passes on the `not_enough_questions` message), `main.jsx`, `fakeGames.js` and `interactions.test.js` (the catalogue test now expects Quiz Battle to be playable and has a fourth record).

**Quiz Battle question banks** (`130aff7`, `ab214db` and the move). No code changed.

- New: the five files in [quiz/questions/](../backend/app/games/quiz/questions/). Modified: `.gitignore`. No longer tracked, but still on disk: `.DS_Store`, `frontend/.DS_Store` and `frontend/src/.DS_Store`.

**Portrait originals moved.** No code changed. Renamed: `persona_image/*.png` to [frontend/art/personas/](../frontend/art/personas/). Modified: `ARCHITECTURE.md`, [frontend/README.md](../frontend/README.md) (Character portraits), `CHANGELOG.md`, `PROJECT_STATUS.md` and this file.

**Carrom removed** (`4c137a7`). Frontend and docs only.

- Modified: [lib/games.js](../frontend/src/lib/games.js), [interactions.test.js](../frontend/tests/interactions.test.js) (the catalogue test and the old Carrom setup test), [frontend/README.md](../frontend/README.md), `ARCHITECTURE.md`, `FEATURES.md`, `CHANGELOG.md`, `PROJECT_STATUS.md` and this file. Deleted: `frontend/public/images/games/carrom.jpg`.
- The commit also changed the two tracked `.DS_Store` files (macOS Finder data), which have nothing to do with the app.

**Replies and the crisis guardrail** (`72b282e`, `d4115c5`, `0ffce5b`). Backend only. How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#companion-response-pipeline).

- Guardrail: [safety.py](../backend/app/graph/nodes/safety.py) (`guard`), [builder.py](../backend/app/graph/builder.py) and [checker.py](../backend/app/graph/nodes/checker.py) (when it runs), [llm.py](../backend/app/llm.py) (`guard_model`), [crisis_classifier.md](../backend/app/personas/prompts/crisis_classifier.md) (its prompt), and `GUARD_MODEL` in `config.py` and `.env.example`.
- Refusals: `conversation` in [respond.py](../backend/app/graph/nodes/respond.py). Repetition: `repeated_words` in `checker.py`, the prompt in `respond.py`, `personas/identity.py` and [turn_contract.md](../backend/app/personas/prompts/turn_contract.md). Gender patterns: [graph/identity.py](../backend/app/graph/identity.py).
- Tests: `test_safety.py`, `test_identity.py`, `test_conversation_quality.py` and `test_graph.py`. `fake_models` in `conftest.py` now scripts the guardrail too.

**Identity and gender** (`0c2608b`). How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#who-is-who).

- New: [personas/identity.py](../backend/app/personas/identity.py) (what the model is told), [graph/identity.py](../backend/app/graph/identity.py) (the review) and [test_identity.py](../backend/tests/test_identity.py).
- Modified: [registry.py](../backend/app/personas/registry.py) (`pronouns`, `grammar`, `hindi_name`), `respond.py` (`conversation` arranges the chat so the model answers in JSON), `checker.py`, `context.py`, `group.py`, `chat.py` (passes the profile's gender), `group_talk.py`, the two Hindi crisis replies, the reaction lines of all three games, and `services/games.py` (`Listener` carries the language and form of address). Also `eval/scenarios.py` and `eval/run.py`.
- Game lines can contain `{child}`, filled in by `child_word`. Only Papa's and Maa's do.
- The scripted model in `test_eval_scenarios.py` had two lines in which every companion, women included, said "main sun raha hoon". They are now neutral. No test was loosened.

**Chess** (`cc3890e`). Everything is in [CHESS.md](CHESS.md).

- Backend, new: [app/games/chess/](../backend/app/games/chess/), [services/stockfish.py](../backend/app/services/stockfish.py), [install_stockfish.sh](../backend/scripts/install_stockfish.sh), [eval/chess_levels.py](../backend/eval/chess_levels.py), four `test_chess_*.py` files, `test_stockfish.py` and [smoke_chess.py](../backend/tests/smoke_chess.py). Modified: `base.py` (`ThinkingEngine`), `personalities.py`, the games router, schema and service (`think_and_move`, `read_pgn`), `config.py`, `main.py`, `requirements.txt`, `pyproject.toml`, `uv.lock`, `conftest.py`, and the game tests that listed every game.
- Frontend, new: [components/games/chess/](../frontend/src/components/games/chess/), [chess.js](../frontend/src/lib/games/chess.js), [chessPlayback.js](../frontend/src/lib/games/chessPlayback.js), [useTableTalk.js](../frontend/src/components/games/useTableTalk.js), `chess.css`, `chess.test.js`, `fakeChess.js` and `chessGames.json` (example games that the backend tests check too). Modified: `client.js`, `Ui.jsx`, `CompanionPicker.jsx`, `MatchRoom.jsx`, `PlayHistory.jsx`, `PlayTogether.jsx`, `useTurnPlayer.js` (takes a timing function), `lib/games.js`, `ludoPace.js`, `tictactoe.js` (engine error messages), `main.jsx`, `fakeGames.js` and `interactions.test.js`.
- Three interaction tests expected Chess to be a preview, and now expect a game.
- Repository: [LICENSE](../LICENSE), `.gitignore` (`backend/.engines/`), and the "Chess Engine" job in [ci.yml](../.github/workflows/ci.yml).
- Tic-Tac-Toe keeps its own table talk code. Moving it to `useTableTalk` would remove a copy, but changes a working game.

**Shared table talk** (`3f3b1b3`). How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#shared-table-talk).

- Backend, new: [group_talk.py](../backend/app/services/group_talk.py) (who speaks), [graph/group.py](../backend/app/graph/group.py) (prompt and review), `test_group_talk.py` and `test_table_talk.py`. Modified: [api/games.py](../backend/app/api/games.py) (`shared_table_chat`), [api/chat.py](../backend/app/api/chat.py) (`complete_turn` also returns the graph's state), `context.py`, `respond.py`, `checker.py`, [turns.py](../backend/app/services/turns.py) (`RecentAnswers`), the games schema and service, `config.py` and `.env.example`.
- Frontend, new: [tableTalk.js](../frontend/src/lib/games/tableTalk.js) and its test. Modified: [LudoMatch.jsx](../frontend/src/components/games/ludo/LudoMatch.jsx), [TableTalk.jsx](../frontend/src/components/games/TableTalk.jsx), `ludo.css`, `fakeGames.js` and `interactions.test.js`.
- The interaction test that expected each companion to see only its own side now expects the whole conversation. That was the behaviour being replaced.

**Simpler Ludo screen** (`cafea1a`). Frontend only. How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#ludo), under "Layout" and "Choosing a token".

- Modified: [LudoMatch.jsx](../frontend/src/components/games/ludo/LudoMatch.jsx), [LudoBoard.jsx](../frontend/src/components/games/ludo/LudoBoard.jsx) (`targets` replaces `aim`), [TableTalk.jsx](../frontend/src/components/games/TableTalk.jsx) (`tall`), [GameTable.jsx](../frontend/src/components/games/GameTable.jsx) (`controls` is optional), [GameDice.jsx](../frontend/src/components/games/GameDice.jsx) (`GameLog` is for screen readers), [ludo.css](../frontend/src/ludo.css) and [interactions.test.js](../frontend/tests/interactions.test.js).
- Tic-Tac-Toe shares `GameTable`, `TableTalk` and part of `ludo.css`. Keep Ludo's own layout under `.ludo-page` or `tall`.

**Table talk allowance** (`d0fbb7a`). [TableTalk.jsx](../frontend/src/components/games/TableTalk.jsx) no longer shows a count, and the default is `games_chat_per_match` in [config.py](../backend/app/config.py). The API still returns `remaining`, which the app uses only to close the message box.

**Continuous integration** (`ea651cc`). Everything is in [CI.md](CI.md).

- New: [ci.yml](../.github/workflows/ci.yml), [CI.md](CI.md) and [test_isolation.py](../backend/tests/test_isolation.py). Modified: [conftest.py](../backend/tests/conftest.py), [interactions.test.js](../frontend/tests/interactions.test.js) and documentation. No application code changed.

**Ludo dice and pacing** (`1eba474`). How it fits together is in [ARCHITECTURE.md](ARCHITECTURE.md#ludo), under "Turn playback".

- Frontend, new: [ludoPace.js](../frontend/src/lib/games/ludoPace.js) (all timing), [ludoPlayback.js](../frontend/src/lib/games/ludoPlayback.js) (saved steps to frames), [turnPlayer.js](../frontend/src/lib/games/turnPlayer.js) and [useTurnPlayer.js](../frontend/src/components/games/ludo/useTurnPlayer.js).
- Frontend, modified: `LudoMatch.jsx`, `LudoBoard.jsx`, [GameDice.jsx](../frontend/src/components/games/GameDice.jsx) (now one player's die), [GameTable.jsx](../frontend/src/components/games/GameTable.jsx) (`renderDie`), `lib/games/ludo.js`, `lib/state.js` (`gameSpeed`), `App.jsx`, `PlayTogether.jsx`, `ludo.css` and `appearance.css`.
- Backend, modified: Ludo's `rules.py` (`choices` on a roll), `commentary.py` (three new moments, no repeats, which step a line is about) and `engine.py`; `base.py`, the games schema and service (`reaction.seq`).
- Interaction tests shorten every duration through `ludoPace(scale)`, which changes `SPEEDS.normal`. Reduced motion no longer skips companions' turns.

**Ludo** (`475f74c`). Rules, levels and styles are in [ARCHITECTURE.md](ARCHITECTURE.md#ludo).

- Backend, new: [app/games/ludo/](../backend/app/games/ludo/), `test_ludo_engine.py`, `test_ludo_api.py` and `test_ludo_commentary.py`. Modified: [base.py](../backend/app/games/base.py) (`TableEngine`), [personalities.py](../backend/app/games/personalities.py), [reactions.py](../backend/app/games/reactions.py), and the games schema, service, repository and router.
- Frontend, new: [ludo/LudoMatch.jsx](../frontend/src/components/games/ludo/LudoMatch.jsx), [LudoResult.jsx](../frontend/src/components/games/ludo/LudoResult.jsx), [MatchRoom.jsx](../frontend/src/components/games/MatchRoom.jsx) (loads a match and opens its game), [GameSoundSettings.jsx](../frontend/src/components/games/GameSoundSettings.jsx), [lib/games/ludo.js](../frontend/src/lib/games/ludo.js), `ludo.test.js` and `fakeLudo.js`. Moved up from `tictactoe/`: [TableTalk.jsx](../frontend/src/components/games/TableTalk.jsx). Renamed: `usePreviewAudio.js` to [useGameAudio.js](../frontend/src/components/games/useGameAudio.js).
- Frontend, deleted (used only by the scripted preview): `LudoPreview.jsx`, `GamePreviewDialogs.jsx`, `GameConversation.jsx`, `ludoPreview.js` and `ludo-preview.test.js`.
- Match history: [PlayHistory.jsx](../frontend/src/components/games/PlayHistory.jsx) (rows, **Show more**), [DeleteMatch.jsx](../frontend/src/components/games/DeleteMatch.jsx) (confirmation, new) and [PlayTogether.jsx](../frontend/src/components/games/PlayTogether.jsx), which owns the lists.
- The `.ludo-preview-heading` and `.ludo-preview-title` CSS classes stay because Tic-Tac-Toe uses them.

**Games** (`43dcfc9`, `fe7a9f2`)

- Engines, new: [app/games/](../backend/app/games/) has [base.py](../backend/app/games/base.py) (the `GameEngine` protocol), [tictactoe.py](../backend/app/games/tictactoe.py), [personalities.py](../backend/app/games/personalities.py) and [reactions.py](../backend/app/games/reactions.py).
- Backend, new: [api/games.py](../backend/app/api/games.py), [schemas/games.py](../backend/app/schemas/games.py), [services/games.py](../backend/app/services/games.py), [repositories/games.py](../backend/app/repositories/games.py) and [0003_game_matches.py](../backend/app/db/migrations/versions/0003_game_matches.py).
- Backend, modified: [models.py](../backend/app/db/models.py); [errors.py](../backend/app/core/errors.py) (`AppError(extra=…)` adds body fields, used for `match` in 409s); [chat.py](../backend/app/api/chat.py), [context.py](../backend/app/graph/context.py) and [respond.py](../backend/app/graph/nodes/respond.py) (read-only game context in the prompt); [config.py](../backend/app/config.py); [main.py](../backend/app/main.py).
- Frontend, new: [tictactoe/](../frontend/src/components/games/tictactoe/) (match, board, table talk), [PlayHistory](../frontend/src/components/games/PlayHistory.jsx), [lib/games/tictactoe.js](../frontend/src/lib/games/tictactoe.js) and [tictactoe.css](../frontend/src/tictactoe.css).
- Frontend, modified: [PlayTogether](../frontend/src/components/games/PlayTogether.jsx), [CompanionPicker](../frontend/src/components/games/CompanionPicker.jsx), [GameCard](../frontend/src/components/games/GameCard.jsx), [App.jsx](../frontend/src/App.jsx), [client.js](../frontend/src/api/client.js), [lib/games.js](../frontend/src/lib/games.js), [main.jsx](../frontend/src/main.jsx), and the chat shortcut's label in [ChatWindow](../frontend/src/components/ChatWindow.jsx) and [CompanionPanel](../frontend/src/components/CompanionPanel.jsx).
- Tests, new: `test_games_engine.py`, `test_games_reactions.py`, `test_games_api.py`, [tictactoe.test.js](../frontend/tests/tictactoe.test.js), and [fakeGames.js](../frontend/tests/fakeGames.js), an in-memory `/games` server whose companion always takes the lowest open square.

**Conversation hardening** (`5a4d501`)

- Backend, new: [schemas/chat.py](../backend/app/schemas/chat.py), [services/turns.py](../backend/app/services/turns.py), [eligibility.py](../backend/app/services/eligibility.py), [metrics.py](../backend/app/services/metrics.py), [api/internal.py](../backend/app/api/internal.py) and [eval/scenarios.py](../backend/eval/scenarios.py). Modified: [chat.py](../backend/app/api/chat.py), [memories.py](../backend/app/api/memories.py), [db/memory.py](../backend/app/db/memory.py) and the graph's context, respond, checker and safety modules.
- Frontend: `run()` in [App.jsx](../frontend/src/App.jsx) owns turn IDs, retries and cancellation. Its rules are in the new [lib/turns.js](../frontend/src/lib/turns.js). [ChatWindow](../frontend/src/components/ChatWindow.jsx) and [MessageBubble](../frontend/src/components/MessageBubble.jsx) show the states. Tests depend on the typing row being the message log's only `role="status"` element, labelled "{name} is typing…".

**Backend foundation** (`1ace40a`)

- New: [app/core/](../backend/app/core/), [deps.py](../backend/app/api/deps.py), [api/usage.py](../backend/app/api/usage.py), [services/usage.py](../backend/app/services/usage.py), [repositories/usage.py](../backend/app/repositories/usage.py), [migrate.py](../backend/app/db/migrate.py), [baseline.py](../backend/app/db/baseline.py), [migrations/](../backend/app/db/migrations/) and `test_foundation.py`.

## Important decisions

Full records are in [DECISIONS.md](DECISIONS.md). These constrain new work:

- Engines own rules, computer moves and results. Models never touch game state, and normal play makes no provider call.
- Quiz answers stay on the server. Send a question with its choices only, and check the reply in the engine. Never show the answer, anyone else's choice or a companion's plan before the question closes, and keep table talk closed until then.
- Quiz deadlines come from the server's clock (`now_ms`), never the browser. Question history comes from saved quiz matches; don't add a table for it without an approved migration. Exclude bad questions in `review.json` rather than editing the banks.
- Clients send only the intended move. Match writes use an optimistic `version` (409 returns the latest match), and `request_id`/`action_id` make retries safe.
- The match screen never cancels a game request it has sent. StrictMode remounts screens in development, so any effect that sends a request must survive an immediate unmount and remount.
- Only completed matches count in statistics. Table chat isn't stored.
- In shared table talk, take who is at the table from the saved match, never from the client, and give each reply its own model call, persona, review and budget. Don't let it read or write private chats, checkpoints or saved details. Keep `group_talk.py` free of game code so Group Chats can use it.
- Ludo dice are rolled on the server inside the request that uses them. Companions advance only through `POST /companion-move`, at most 24 steps at a time, and the screen animates steps already saved. Don't add client-side dice or timers that decide anything. Timing lives only in `ludoPace.js`.
- Who a companion is comes from the registry, and who the user is from their profile, on every request. Never take either from the conversation or a checkpoint, and don't send the user's gender anywhere but the prompt.
- Review patterns for identity must mean only one thing, unless they're in `MAYBE_YOU`, which can cost a retry but never the reply. Before adding one, add sentences it must leave alone to `test_identity.py`. Don't put examples in the reason sent back to the model, which copied them into a reply, or whole phrases in the grammar examples.
- A turn that fails twice must pass the guardrail before any stock reply, and anything but "OK" counts as a crisis. Don't loosen either.
- Ask Groq for `json_object`, not a strict schema. Don't show the model earlier replies as JSON with made-up labels.
- Chess moves come from Stockfish through `services/stockfish.py`, outside any database transaction, and are saved only if the match hasn't changed. If it fails, return the 503. Never play a substitute move.
- Saathi is GPL-3.0 because the backend imports python-chess. Check that a new dependency's licence is compatible.
- Replies arrive complete, not streamed. Visible chat history stays in the browser. Turn retries rely on checkpoint message IDs, with no new table.

## Known bugs and unresolved issues

No known failing behavior in the code. Open issues:

1. **Local data.** The local backend uses `backend/saathi.db` and `backend/checkpoints.db` (moved there on 10 December, confirmed on 11 December), and the 20 matches from its temporary database were copied in. Both databases as they were before are in `backend/backups/2026-12-10/` (ignored by Git). Conversation checkpoints and usage counts from the temporary database were not copied.
2. **Python versions drift.** `requirements.txt` sets minimum versions only, so CI installs newer packages than `backend/.venv` has (19 differed on 11 December, and both pass). A new release could fail CI with no change here. [CI limitations](CI.md#known-limitations)
3. **Game limits.** Matches have no expiry, and can only be deleted one at a time. Reopening the library asks for at most 100 matches per list before **Show more**. Table chat is lost on reload. Reactions are text only. In Ludo, very fast play can reach the 120 writes/minute limit (**Try again** recovers), the board isn't turned to face the user's colour, a lone legal token still needs a click, and all companions at a table share one chat allowance. In shared table talk, companions speak only after the user writes (or in a game reaction), the first reply waits up to 10 seconds for the others, and the checks on who is addressed or absent are patterns that can miss unusual wording. Three companions typically take 10 seconds between the user's turns at Normal speed, and 16 or more one time in ten, when they earn bonus rolls (5 and 8 at Fast). Chess is untimed, has [other limits](CHESS.md#known-limits), and by default answers about one Expert move a second. Quiz Battle has [its own](QUIZ.md#known-limits): unchecked facts in four banks, history lost with a deleted match, and every saved quiz read to start a new one. In Truth or Dare, the scenario and addressee rules are word patterns that can misread a message, a line costs a model call each time and takes as long as a chat reply, and two workers can both write the same line (only one is saved). Would You Rather shares those limits, makes one model call per companion for every question, and has [its own](WOULD_YOU_RATHER.md#not-done-or-not-verified). In any game, a seated partner shows as "Your companion" in a browser set to the other partner.
4. **Turn limits.** The turn guard (chat and table chat), rate limits and metrics are per process. Replays have no audio, and only work while the answered message is among the last `HISTORY_MESSAGE_LIMIT` checkpoint messages. Temporary-chat retries generate a new reply. After **Stop waiting**, the next message's context includes a reply the user hasn't seen. **Remove** clears a failed message from the browser only.
5. **Budget edges.** A race can exceed the token budget by one turn. Voice notes count once transcribed, even if the turn then fails. The global budget defaults are placeholders.
6. **Gender limits.** Neutral Hindi is hard. In each of the last three [live runs](../backend/eval/README.md#live-results), three of the 15 Hindi or Hinglish users with no chosen address were still given a gender, after six to eight of the first drafts did it. Stronger wording in the prompt didn't help, so the review does the work, at one extra call each time. A slip in that retry is let through. The review knows many more patterns now, but they caught nothing extra in the fourth run, and it still misses unusual wording, garbled Hindi, other people's gender in private chats, English "he" and "she", and other scripts. It doesn't check "tum" in group talk. A companion with no voice of its own uses the default one, which may not match its gender.
7. **Language detection.** A Hinglish message with none of the listed words ("Haar jaogi tum") counts as English, so someone whose language is English gets an English reply.
8. **Crisis gaps.** A typed set phrase such as "want to die" gets the crisis reply without a model. A hinted crisis needs a model, so it goes without the helpline if the chat model misjudges it, if Groq is down (the user sees an error), or once the daily chat budget is spent (the user sees the limit message). The live tests were small, with six hidden-crisis messages and no Haryanvi.
9. **Groq may still refuse some replies.** It rejected 11 of 152 calls in the first three live runs with `json_validate_failed`, mostly when the model copied earlier replies and answered in plain text. With the reminder it rejected none of 105. The retry that sends the chat as data worked all three times it was needed, in a trial of Qwen 3.8. A refusal still uses up the one retry, so a slip in the next draft can get through.
10. **Long chats are formulaic.** Most replies hand the user's message back in other words, often as "X ho sakta hai, especially jab Y", although the prompt says not to. Telling the model not to, twice, and changing the venting instruction didn't help. A [comparison](../backend/eval/README.md#live-results) found no large effect from the reasoning effort, the strategy labels, its own earlier replies or the example replies, and a second one suggests that both the model and the rules in `base_rules.md` and `turn_contract.md` contribute. The review only notices five shared words in a row, or the same last four.
11. **Unverified.** Identity in live group talk and games, most of the 112 evaluation scenarios that aren't about identity, the quality of live table-chat replies (shared table talk has never been run against Groq), PostgreSQL migrations and advisory locks (the turn guard and Quiz Battle's setup lock, and Ludo's concurrent writes there), Quiz Battle, Truth or Dare, Would You Rather and 20 Questions in any browser, the companions of Truth or Dare, Would You Rather and 20 Questions with Groq, the facts of 20 Questions' 180 mysteries, Safari and Firefox, physical phones, screen readers, game sounds, live OTP and voice, real-device recording, and deployment.

## Validation baseline

Run on 11 December at `0ffce5b`, on macOS with Python 3.13.9 and Node 24.21, except the migrations. The first three were run again on 12 December, before removing Carrom and at `4c137a7`, again on 13 December after the question banks and portrait originals moved, on 13 December with Quiz Battle, before it was committed as `a16dac3`, on 13 December with Truth or Dare, before it was committed as `afb136b`, on 13 December with Would You Rather, before it was committed as `774faed`, with its Ludo layout before it was committed as `f912616`, on 13 December with its paced explanations, before they were committed as `7b903cd` (frontend checks only; the backend wasn't touched), on 16 December with 20 Questions before it was committed as `5fe6f87`, after the fixes from its live evaluation (backend only; the frontend wasn't touched), and last on 16 December with Word Games removed, before it was committed as `6b8b1ae`. CI ran the tests and the build at `7b903cd`:

| Check | Command | Result |
| --- | --- | --- |
| Frontend tests | `npm test` in `frontend/` | 300 passed with Word Games removed (`6b8b1ae`, locally), and with the record panel (`588b577`) and 20 Questions for two (`0db5625`), locally and in CI (294 before it, 272 before 20 Questions, 249 before Would You Rather) |
| Frontend build | `npm run build` in `frontend/` | Passed (output sent to a temporary directory), with the warning that the bundle, now 583 kB (167 kB gzipped) with Word Games removed, is over 500 kB |
| Backend tests | `python -m pytest -q` in `backend/` | 2,120 passed with `-W error` with Word Games removed (`6b8b1ae`, no backend change) and with 20 Questions for two (`0db5625`, also in CI) (2,112 after the live-evaluation fixes, 2,096 before them, 1,952 before 20 Questions, 1,800 before Would You Rather) |
| Chess with real Stockfish | `python -m pytest -q tests/smoke_chess.py` in `backend/` | 19 passed |
| CI on GitHub | [Latest run](https://github.com/NJ018/saathi/actions/runs/49791979189), at `b173109` (`6b8b1ae` isn't pushed yet) | Passed, all three jobs |
| Migrations | `app.db.migrate`, `alembic check`, down to 0002 and back, on an empty scratch database | At 0003, no drift. Run at `0c2608b`; the schema hasn't changed since |

- `backend/.venv` has no pytest. Run `python -m pip install -r requirements-dev.txt`, or use `uv run --no-project --python .venv/bin/python --with 'pytest>=9.2' python -m pytest -p no:cacheprovider -q -W error`.
- There is no lint or type-check configuration.
- A live run of the 22 identity scenarios (`--category identity-`) takes about 50 Groq calls and up to 97,000 tokens. The runner doesn't pace itself, and records a rate-limited scenario as an error. The live tests used temporary scripts, not kept, that waited between scenarios to stay under 7,000 tokens a minute. They also kept rejected drafts, which the runner doesn't save.
- The frontend test `fetch` rejects cancelled requests like a browser does. Keep it that way: ignoring cancellation hid the opening-move bug.
- After each `find` or `waitFor`, the interaction tests let React finish its queued effects (`asyncWrapper`). Without that they failed about once in 25 runs on a busy machine.
- In the running local app (Vite and Uvicorn), matches have been played to a win and a loss. Matches the companion opened after the fix were completed, and table-chat turns were answered in both games. Nobody has reviewed the table-chat replies for quality.
- Would You Rather's layout was checked on 13 December in headless Chrome against the tests' fake `/games` server (a scratch harness, not kept): 1440×900, 1024×768, 820×1180 and 390×844, with one, two and three companions, through a new game, companions choosing, the user's choice, the reveal, a follow-up, five rounds of long lines, a failed choice tried again and left out, a failed request retried, the user's own question, pause, reopening, the end, and dark mode. No console errors or sideways scrolling, no choice shown before the reveal, a reader scrolled up kept their place, and resizing or reopening made no `/speak` request. Side by side at 1440 and 1024 px, stacked at 820 and 390 (Ludo's 660 px play-area breakpoint).
- Shared table talk was run in headless Chrome on 10 December against the real API with a scripted model in place of Groq: recipients, one reply after another, a false claim of absence put right, rolling while companions answer, leaving mid-answer, and 390, 1,100 and 1,440 px.
- Ludo and Chess were also played in headless Chrome against a scratch API and database. [What was covered](PROJECT_STATUS.md#verification-results)

## Open questions

**The Partner 18+ rule.** Removing the app's age limit came up on 10 December. Nothing was changed. This rule is the only age limit, and profiles accept any age from 1, so removing it alone would give children a romantic companion. Two alternatives are waiting for the project owner's answer:

- Make Kiara and Aditya close friends, with new prompts and labels, so no age rule is needed. Keep their IDs and history keys so existing chats still open. Adults lose the romantic style.
- Keep Partner for adults, but make age optional at sign-up and ask for it only when someone wants a Partner companion.

The rule lives in [eligibility.py](../backend/app/services/eligibility.py), the registry's `adults_only` flag, [respond.py](../backend/app/graph/nodes/respond.py), `App.jsx`, [state.js](../frontend/src/lib/state.js), `Profile.jsx` and `SettingsPanels.jsx`. Age also sets how Saathi speaks to children and teenagers.

**Pronouns in the profile.** There is no field for them, so "she/her" and "he/him" follow from the gender, and anyone else is called by name or "they". The smallest fix is one nullable `pronouns` column on `users`, with an optional Settings field. It needs a migration, so it needs approval.

**The neutral default.** Someone who sets a gender but leaves Hindi address on "neutral" gets neutral Hindi, because the two are separate choices. The app can't tell a choice from the untouched default. Settings could suggest the matching form when a gender is picked.

## Pending tasks

- **Close the [crisis gaps](#known-bugs-and-unresolved-issues).** The cheapest step is to add the helpline to the daily-limit and outage messages. It needs no model call, but it changes what users see, so ask the project owner. Then decide whether the guardrail should check every message, which would catch what the chat model misses at one more call each time. The chat model caught all six hidden-crisis messages it was tested on, so first run both on a larger set, including Haryanvi.
- **Decide on shorter rules for companions.** [The wording and results](../backend/eval/README.md#live-results). On today's model, an earlier version made replies less formulaic and calls a third smaller, but let in more gender slips. Adopting them needs the project owner's approval, and first a test on today's model that includes the crisis messages. Stay on that model: Qwen 3.8 did better at first, then got things wrong in whole chats.
- **Try shared table talk with Groq.** Play a Ludo match with three companions and check whether they stay in character, know who is there, answer each other sensibly and reply quickly enough. A message to the whole table makes three model calls, so this uses quota.
- **Play Quiz Battle by hand.** A whole match with one and with three companions, each category, running out of time, an answer in the last second, two tabs, reload during a question and during the reveal, pause between questions, Play again, Change category and Change companions, dark mode, 360 and 390 px, keyboard only (A–D and 1–4), a screen reader (the countdown cues and the reveal), and Safari and Firefox. A few table talk messages use quota.
- **Check the quiz facts.** Read `movie.json`, `movie-clue.json`, `nostalgia.json` and `object-guess.json`, and exclude wrong questions in `review.json`. Find out where the banks came from and under what licence.
- **Play 20 Questions for two by hand, then live.** In a browser against the real backend, with a scripted or real model (the tests use jsdom and a fake API): each category and Surprise Me, the user's own secret with other names and Pick one for me, a companion whose secret would match the user's, turns alternating, a question the user has to answer and a guess the user has to judge, a companion answering from facts and from the model, a refused question, a failed turn tried again and skipped, guessing right on both sides, one player running out and both (a draw), table talk during a turn and whether replies keep to the right secret, whether 2 to 5 seconds between lines feels right (`CLUE_PACE.gap`), reload mid-turn, two tabs, pause, restart (new secrets and threshold), End game, Play again, Change companion, the result and history, an old match saved under the one-host rules, dark mode, 360 and 390 px, keyboard and a screen reader. Then, with approval, `python -m eval.twenty_questions --live` (nine cases, up to 20 turns each, plus answers and lines) and a read of every turn: does the companion use its own clues, stay in character, avoid hinting before guessing opens, answer about its own secret only, and never give it away?
- **Check the 20 Questions mysteries.** The 180 in `mysteries.json` were written for the game. The tests check their structure and that no name or alias is shared, not that each fact is true. Read them, especially the `sometimes` facts and the Hindi and Hinglish aliases. Two fact keys, `building` and `engine`, have no wording in `wording.FACTS`, so questions about them always go to the host's model request; add patterns or drop the keys.
- **Play Would You Rather by hand, then live.** In a browser against the real backend, with a scripted or real model (the headless run used the tests' fake API): one and three companions, each category and Surprise Me, a failed choice tried again and left out, Ask your own to one companion and to everyone, Talk it over, Next question while choices are being made, whether 2 to 5 seconds between explanations feels right (`CHOICE_PACE.gap` sets it), reload mid-choice, two tabs, pause, restart, end, the summary and history, dark mode, 360 and 390 px, keyboard, reduced motion and a screen reader (the reveal). Then, with approval, `python -m eval.would_you_rather --live` (14 cases, each run with the options in both orders) and a read of every explanation: are the choices in character, and does any companion always take the first option?
- **Play Truth or Dare by hand, then live.** In a browser with a scripted or real model: one and three companions, the user's turn and a companion's, delegating, a dare naming another companion, Skip while a line is being written, reload mid-line, two tabs, pause, restart, end, the result and history, dark mode, 360 and 390 px, keyboard and a screen reader. Then, with approval, `python -m eval.truth_or_dare --live` (five cases, about a dozen Groq calls) and a read of every line: do companions stay in character, answer what was actually said and differ from each other?
- **Bundle size.** The build is now 583 kB and warns. Loading each game's screen only when it opens (`React.lazy` in `MatchRoom`) would bring it back under, and would change how every game loads, so agree it first.
- **Protect `main`.** The first run has passed, so GitHub now offers both checks. [Steps](CI.md#protecting-main)
- **Manual game checks.** Tic-Tac-Toe: a draw on Hard; pause, reload and resume from "Saved matches"; the same match open in two tabs; **Try again** after stopping the backend mid-move; dark mode; a narrow mobile width; keyboard only. Ludo: a full match on a real phone; how Relaxed, Normal and Fast feel over a whole four-player match; a screen reader; Safari and Firefox; sound. Chess: a whole game at each level (are they the right strength, and does each companion feel different?); dragging on a real phone; a draw offer and a claim; sound; a few table talk messages, which use quota; Safari and Firefox.
- **Live evaluation.** `python -m eval.run --live --suite scenarios --limit 134` runs everything. It uses Groq quota, so it needs the project owner's approval and a manual review of the replies.
- **Before deployment.** Verify `python -m app.db.migrate` on a disposable PostgreSQL database, set `USAGE_GLOBAL_*` from the provider plans, run Uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy>`, and test OTP, text and voice at the HTTPS origin.
- **Data lifecycle.** Define checkpoint retention, and account-wide export and deletion. Account deletion must include `provider_usage_daily` and the three game tables.
- **Previews still to build.** Group Chats, Mood Insights history, Diary sync, memory editing and Relax Together audio. Each needs an approved design first.

## Recommended next steps

1. Push `6b8b1ae` and check that its [CI](CI.md) run passes.
2. Play 20 Questions, Would You Rather and Truth or Dare by hand and ask about their live evaluations ([pending tasks](#pending-tasks)).
3. Play Quiz Battle by hand ([pending tasks](#pending-tasks)).
4. Close the crisis gaps ([pending tasks](#pending-tasks)).
5. Decide on shorter rules for companions.
6. Play a few games of Chess. Strength is set by `LEVELS` in [strategies.py](../backend/app/games/chess/strategies.py), and pauses by [chessPlayback.js](../frontend/src/lib/games/chessPlayback.js).
7. Try shared table talk with Groq and fix what it turns up. Wording problems belong in [graph/group.py](../backend/app/graph/group.py), and who speaks in [group_talk.py](../backend/app/services/group_talk.py).
8. Get answers to the [open questions](#open-questions).
9. [Protect `main`](CI.md#protecting-main).
10. Finish the manual game checks.
11. Choose the next feature with the project owner. For another game, follow [adding a game](ARCHITECTURE.md#adding-a-game). Group Chats could start from `group_talk.py`.
12. If deployment comes first, start with the PostgreSQL check and installing Stockfish.

Update this file after significant work: the source commit, what changed, actual validation, open bugs and the next useful step.
