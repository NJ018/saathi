# Saathi architecture

This describes the checked-in implementation at source baseline `01d282f` on 8 December 2026, with the backend foundation added on 9 December 2026, and conversation hardening, the Play Together games (Tic-Tac-Toe, then Ludo), continuous integration and shared table talk on 10 December 2026, Chess on 11 December 2026, Quiz Battle on 13 December 2026 (`a16dac3`), Truth or Dare on 13 December 2026 (`afb136b`), and Would You Rather on 13 December 2026 (`774faed`, laid out like Ludo in `f912616`, explanations paced in `7b903cd`). See [project status](PROJECT_STATUS.md) for verification and rollout gaps.

## Repository map

| Path | Responsibility |
| --- | --- |
| [frontend/](../frontend/) | Active React 19 and Vite 8 application. JavaScript/JSX, plain CSS, and shared UI primitives. |
| [frontend/src/App.jsx](../frontend/src/App.jsx) | Session restoration, onboarding, active workspace state, account preferences, chat histories, and request coordination. |
| [frontend/src/components/](../frontend/src/components/) and [frontend/src/lib/](../frontend/src/lib/) | Workspace layout, screen components, state normalization, routing, audio capture, and feature-specific helpers. [turns.js](../frontend/src/lib/turns.js) holds the retry, failure, interrupted-turn, and temporary-history rules. |
| [frontend/public/images/](../frontend/public/images/) | Realistic companion portraits and illustrations for Home, games, and relaxation. |
| [frontend/art/personas/](../frontend/art/personas/) | Full-size PNG originals of the five category portraits. The app serves smaller copies from `public/images/personas/` and never loads these, and Vite leaves them out of the build. |
| [backend/app/](../backend/app/) | Python 3.13+ FastAPI service. Routers, Pydantic contracts, async SQLAlchemy storage, LangGraph, persona registry, and voice adapters. |
| [backend/app/core/](../backend/app/core/) | Cross-cutting: error envelope, structured logging, rate limiter, ASGI middleware, and keyset pagination. |
| [app/api/deps.py](../backend/app/api/deps.py), [app/schemas/](../backend/app/schemas/), [app/services/](../backend/app/services/), [app/repositories/](../backend/app/repositories/) | Layers for new features: shared route dependencies, response models, logic, and queries. Services: daily usage budgets, turn coordination (`turns`), companion eligibility, games, who speaks in a shared conversation (`group_talk`), Group Chats rooms (`groups`), turns (`group_chat`), speakers (`group_routing`) and pictures (`group_images`), the Stockfish processes behind Chess, and in-process metrics. |
| [backend/app/games/](../backend/app/games/) | Pure game engines (no I/O, no model calls): the engine protocol, Tic-Tac-Toe with Minimax, [Ludo](../backend/app/games/ludo/), [Chess](CHESS.md), [Quiz Battle](QUIZ.md) with its question banks in [quiz/questions/](../backend/app/games/quiz/questions/), [Truth or Dare](TRUTH_OR_DARE.md) with its prompts in [truth_or_dare/](../backend/app/games/truth_or_dare/), [Would You Rather](WOULD_YOU_RATHER.md) with its questions in [would_you_rather/](../backend/app/games/would_you_rather/), [20 Questions](TWENTY_QUESTIONS.md) with its mysteries in [twenty_questions/](../backend/app/games/twenty_questions/), companion play styles, and template reactions. [localized.py](../backend/app/games/localized.py) reads bank text written in two languages, and [Love Talk](LOVE_TALK.md) has its 3,000 scenarios, in English and Hinglish, in [love_talk/scenarios/](../backend/app/games/love_talk/scenarios/). |
| [backend/app/db/migrations/](../backend/app/db/migrations/) | Alembic environment and revisions for application tables. `python -m app.db.migrate` applies them. |
| [backend/tests/](../backend/tests/), [frontend/tests/](../frontend/tests/) | Pytest and Node test runner suites. The frontend uses React Testing Library and jsdom. Neither suite needs credentials or a network. |
| [.github/workflows/](../.github/workflows/) | [Continuous integration](CI.md): both suites, the frontend build and a test of the real chess engine, on pull requests into `main` and pushes to it. |
| [backend/eval/](../backend/eval/) | 143 synthetic multi-turn scenarios across the nine characters (run offline by pytest) and an opt-in live runner. Provider-backed evaluation is outside the regular tests. |
| [saathi/](../saathi/) | Unused Vite starter. The active workspace is served from `frontend/`. |

The frontend dependency contract lives in [package.json](../frontend/package.json) and [package-lock.json](../frontend/package-lock.json). The installed Vite version accepts Node 20.19+ in the 20.x line or Node 22.12+. The frontend tests need a newer one, because of `jsdom`: 22.22.2+ in the 22.x line, 24.15+ in the 24.x line, or 26+. CI uses Node 24. Python manifests are [pyproject.toml](../backend/pyproject.toml), [uv.lock](../backend/uv.lock), [requirements.txt](../backend/requirements.txt), and [requirements-dev.txt](../backend/requirements-dev.txt). Alembic is the only dependency added for the foundation. The dev requirements add pytest. Uvicorn runs `app.main:app`. The `backend` console script in the Python package is a packaging stub. Supabase handles email OTP, Groq handles model inference and transcription, and ElevenLabs synthesizes optional audio.

## Request and navigation flow

1. The browser starts at the public landing page when signed out. [The API client](../frontend/src/api/client.js) requests and verifies an email code or restores a session via `/auth/me`. Backend-issued HTTP-only cookies supply identity.
2. After authentication, the browser loads the saved profile. A missing age leads to profile onboarding. Verified sign-in and onboarding lead to Chats. Signed-in deep links to other screens are also supported.
3. [The workspace shell](../frontend/src/components/AppLayout.jsx) contains collapsible desktop navigation and mobile Home, Chats, Voice, Diary, and More navigation. [The route helper](../frontend/src/lib/routes.js) uses the browser History API. A production host should serve the frontend entry point for workspace paths and route API requests separately.
4. Chats and Voice Lounge share the same send handler in `App.jsx`. [State helpers](../frontend/src/lib/state.js) normalize old threads and companion aliases and derive eligible companions, activity order, and the adult partner preference.
5. FastAPI validates the authenticated account and partner eligibility, resolves the character and thread, takes the thread's turn guard, answers a repeated `turn_id` from the checkpoint, otherwise reserves the daily budget, invokes the appropriate graph, records usage and metrics, and returns text plus optional audio. Browser state applies the reply to the originating thread even after the user switches screens or companions.

## Turn reliability

- **Identity.** Each user message gets a `turnId` (a UUID) that is sent as `turn_id` and kept on the message in browser history. Retries reuse it, including a Voice Lounge resend of the same recording.
- **Client states.** A message is `sending` until its reply arrives, then plain. A failure marks it `failed` with a friendly `failure.text` and `retryable` flag, shown under the bubble with **Retry** and **Remove**. Retrying keeps the same message (no duplicate). A reply the server had already produced (`replayed`) is placed beside the original message. A fresh reply to an older retried message moves that message to the end.
- **Automatic recovery.** 409 `turn_in_progress` is retried after `Retry-After`, up to 10 times. A network failure is retried once after 1.5 seconds. When `navigator.onLine` is false the turn waits for the `online` event. Each attempt stops after 150 seconds. Other failures wait for the user.
- **Cancellation.** **Stop waiting** under the typing indicator aborts the request and frees the conversation. Signing out or switching accounts aborts pending turns. Messages still marked `sending` when the page reloads load as interrupted, with a retry for text turns. A voice note is retryable only while its recording is in memory.
- **Server.** [Turn service](../backend/app/services/turns.py): a per-process guard admits one turn per thread, and stored message IDs `turn-<turn_id>` make retries idempotent for saved conversations. The guard covers the voice route before transcription.

## Backend request handling

Middleware runs from the outside in: request context, `no-store` headers, CORS, error boundary, body-size limit, and then FastAPI's handlers and routes. [Middleware](../backend/app/core/middleware.py)

- **Request context.** Each request gets an `X-Request-ID` and one access-log line with the method, route template, status, and duration. A signed-in request also logs a 12-character SHA-256 account reference. Logs never include query strings, bodies, cookies, message text, transcripts, or saved details. Libraries that log SQL parameters or request lines below WARNING are pinned to WARNING. Formatters redact emails, key-like strings, and tokens, and log exceptions as type and stack frames without the message. [Logging](../backend/app/core/logging.py)
- **Errors.** Expected errors raise `AppError` subclasses or `HTTPException`. Handlers return the shared `{detail, code, request_id}` envelope. The error boundary sits inside CORS, so browsers can read unexpected 500s.
- **Request limits.** The body-size limit checks the declared and streamed length. Sliding-window rate limits are route dependencies keyed by client address before sign-in, or by account after it. They live in each process's memory, so use one worker or accept per-worker limits. Behind a proxy, run Uvicorn with `--proxy-headers --forwarded-allow-ips=<proxy>`. [Limits](../backend/app/core/limits.py)
- **Provider budgets.** The usage service upserts per-account and all-accounts counters in `provider_usage_daily` before each Groq chat turn, transcription, or ElevenLabs synthesis, and refunds them on failure. Tokens are recorded from Groq's reported totals. Fixed crisis replies skip the chat budget. [Usage](../backend/app/services/usage.py)
- **Provider calls.** Each Groq and ElevenLabs call has a configurable timeout and at most `PROVIDER_MAX_RETRIES` retries. Supabase OTP calls have a timeout and are not retried.
- **Metrics.** Every turn records latency, outcome (`answered`, `fallback`, `crisis`, `replayed`, `conflict`, or `failed:<code>`), model calls, checker retries, repaired outputs, input and output tokens, voice notes, and spoken characters in process memory, and logs a matching `chat_turn` event with no content. Estimated cost uses the `COST_*` prices and is null until they are set. `GET /internal/metrics` exposes the totals to a bearer `METRICS_TOKEN`. Counters are per worker and reset on restart; the log events are the durable record. [Metrics](../backend/app/services/metrics.py)

## Companion response pipeline

- [Graph builder](../backend/app/graph/builder.py) and [response node](../backend/app/graph/nodes/respond.py) check for crisis risk before drafting. A normal turn combines text-based understanding and a persona reply in one structured request. Local review can trigger bounded regeneration or a localized fallback. The fixed crisis replies bypass audio.
- **Parsing.** The reply, crisis flag, and assessment come from one JSON object. Strict validation runs first. If only metadata is malformed (an unknown emotion, an out-of-range number, an extra key), a non-empty reply with a real boolean crisis flag is kept, the invalid fields fall back to defaults, and the turn is counted as repaired. Anything less trustworthy is a failed generation that gets the bounded retry. So is a reply Groq refuses for not being JSON, which the model sometimes does once the chat has plain-text replies to copy. To prevent it, `conversation` in the response node adds a reminder after the user's latest message, and after a refusal sends the chat as data in one message. Neither is saved.
- **Guardrail.** If neither attempt gives a usable answer, nothing has assessed the message, so the `guard` step in [safety.py](../backend/app/graph/nodes/safety.py) asks a safety model (`GUARD_MODEL`) whether it suggests a crisis, before any stock reply. It sees the latest message and up to three earlier ones from the user. Unless it answers "OK", or if it can't be reached, the user gets the fixed crisis reply. Ordinary turns don't call it. Its tokens count towards the turn's budget, and nothing about the message is logged. It doesn't cover outages: if Groq fails outright, the turn returns an error.
- **Multi-turn context.** The prompt includes [who is who](#who-is-who), the openings, endings and questions of the last three replies so they are not repeated, and a tentative context trail. The trail holds the emotion, intensity, intent, strategy, and a topic of up to 60 characters from the last three turns, persisted in the checkpoint and framed as estimates. A brief message such as "ok", "hmm" or an emoji is read as a continuation and keeps the recent conversation's language.
- **Language.** Companions answer in the language the user writes. [context.py](../backend/app/graph/context.py) settles it once per turn (`turn_language`), so the prompt's direction, the review, a retry, the stock reply and the crisis reply agree. In order: a request in the message ("reply in English", "Hinglish mein baat karo", "हिंदी में जवाब दो"), but not a mention, a quotation or a question about a word ("How do you say thank you in Hindi?"); then the message's own language, where Devanagari is Hindi, Roman Hindi is Hinglish, and English stays English with an Indian name, place, dish or "yaar" in it; then, for a message that says little ("ok", "Haan", "Really?", an emoji), the latest of the user's six previous messages that shows a language or makes a request; then the saved preference (an unknown value counts as none); then English. Only the user's messages are read, never the companion's replies or saved details, and no model is asked. Roman Hindi is recognised by word lists (`ROMAN_HINDI`, `ACKNOWLEDGEMENTS`), and a test runs every English wording in the game banks through them so that no added word makes English read as Hinglish. A transcribed voice note is read the same way, since transcription has no language hint. A request carries over brief replies until the user writes in a language again, and never changes the saved preference. A game's line takes the table's language from its game (`TurnContext.language`) rather than reading the game's own cue.
- **Game content language.** `content_language` maps the saved preference to the language of game content: English stays English, and Hindi or Hinglish both mean Roman Hinglish. The bank loaders read text in both content languages, `{"en": ..., "hinglish": ...}`, through [localized.py](../backend/app/games/localized.py), and a loaded record's `in_language` gives either wording. A record keeps its original wording in its usual fields, so play is unchanged until a game asks. Truth or Dare (Phase 5A), Would You Rather (Phase 5B), 20 Questions (Phase 5C) and Quiz Battle (Phase 5D) ask: a match stores its content language when it begins and shows every prompt, question and options, or revealed mystery name in it, and a match saved before has none and shows the original text ([Truth or Dare](TRUTH_OR_DARE.md#prompt-bank), [Would You Rather](WOULD_YOU_RATHER.md#question-bank), [20 Questions](TWENTY_QUESTIONS.md#mystery-bank), [Quiz Battle](QUIZ.md#languages)). Companions are asked about the wording shown, and talk in the language the user writes; 20 Questions judges guesses on every name a mystery has, whatever its display language. Quiz Battle copies each question and its choices in the match's language at setup, with the same letters and right answer in either. Love Talk's files hold both languages too (Phase 5E), with the five modes' labels as plain values, but nothing reads them: Love Talk has no engine, and one would choose the wording the same way when a match is created.
- **Persona language.** A persona's personality paragraph holds in every language. `character_prompt` in [registry.py](../backend/app/personas/registry.py) sends it with only the example under the turn's language heading, so an English turn shows no Hinglish or Devanagari example. At game tables, `social.describe` takes the same language for each companion's suggested words and forms of address. The identity passage keeps its Hindi and Hinglish grammar examples on English turns, because they are rules about the companion's own verbs, not wording to use. Local reaction lines still follow the match's starting language.
- **Local review.** The checker rejects boundary violations, "as an AI language model", and "I understand exactly how you feel" anywhere. "Your feelings are valid" and "I'm sorry to hear that" are rejected only when little else is said. Venting checks catch "you should", "why don't you", "have you tried" and similar phrasings, but not "you shouldn't have to" or "you should be proud". The follow-up-question rule applies only when the draft and the two previous replies all end on a question. A reply that borrows five words, or its last four, from one of the last three gets one retry and is then let through. The user's own words, quotations and anything they asked to hear again don't count, and the check is off in group talk.
- **No streaming.** Replies are returned complete. The crisis flag and the checker verdict apply to the whole reply, so streaming would show unchecked drafts. [Decision](DECISIONS.md)
- [Runtime context](../backend/app/graph/context.py) passes the preferred name, age band, language, gender if the user gave it, explicit Hindi form of address, and relevant consented quotes to prompt composition. Account email and exact age are excluded from that model context.
- Default prompt input limits are 12 recent messages and 12,000 history characters. Normal finalization also bounds the message list in current graph state. Previously stored checkpoints are a separate retention concern. See [database](DATABASE.md).
- `remember=false` uses an uncheckpointed graph. The browser supplies recent turns as `history`, which reach the prompt as untrusted device context. Saved-detail retrieval and capture also require `save_details=true`. The frontend defaults that second consent to off.
- The response node adds Groq's reported tokens to per-turn state (`provider_tokens`, `input_tokens`, `output_tokens`, `provider_calls`), including review retries, for the token budget and metrics.
- Groq transcribes submitted voice notes. Optional ElevenLabs speech uses character voice settings and delivery profiles. Voice Lounge states describe recording, processing, or playing a note. The current transport sends discrete requests.

### Who is who

Every request tells the model who the companion is and who the user is, whatever the conversation says.

- **Where it comes from.** The companion's name, role, gender, pronouns and grammar come from [the registry](../backend/app/personas/registry.py), and the user's gender and Hindi form of address from their saved profile. [identity.py](../backend/app/personas/identity.py) turns them into one short passage near the end of the prompt, after anything the user wrote. It is built again for each attempt, so retries, long chats and restored checkpoints all get it, and a changed preference counts from the next message. The passage isn't saved in checkpoints. If the review sends a reply back, though, its reason stays in an earlier snapshot of that turn, and may name the form of address.
- **Grammar in every language.** The passage goes out on English turns too, because a Hinglish message with no word on the language list ("Jaldi aaogi?") can be taken for English.
- **The user.** `gender` and `hindi_address` are separate. A woman who leaves Hindi wording neutral gets neutral Hindi. Without a gender, the model is told not to guess one from a name, voice, interests or choice of companion. What the user says in the chat about how to address them comes first. Papa and Maa say "beta" or "beti" only to someone who chose that form.
- **Several companions.** Each is also told the others' pronouns, which come from the registry.
- **Review.** [graph/identity.py](../backend/app/graph/identity.py) looks for set wording, with no model call: "main karunga" from Kiara, "I'm Aarav" from Meera, "tum thak gaye ho" to someone who chose feminine. Quoted speech, and verbs that agree with their object ("maine baat suni"), are left alone. So is wording that is only probably about the user ("thoda thak gaye honge"), unless they chose no form of address. A slip uses the existing retry. If the retry is wrong too, a companion's mistake about itself, or about what the user chose, is replaced by the stock reply. A guessed gender or a slip about another companion gets one retry and is then let through, because a canned line would be worse. So does a companion's apparent slip when the user asked for something to send, since the words may be theirs, and "chahta/chahti" to someone who chose one form. The second-person check is off in group talk, where "tum" may be another companion.
- **Fixed lines.** Stock replies, crisis replies and game reactions are written without giving the user a gender. `test_identity.py` runs all 1,566 game lines through the review.

Source references for this flow are [chat routes](../backend/app/api/chat.py), [model setup](../backend/app/llm.py), [voice helpers](../backend/app/voice/), and the earlier [conversation design review](../backend/docs/conversation-design.md).

## Play Together games

Tic-Tac-Toe, Ludo, Chess, Quiz Battle, Truth or Dare, Would You Rather, 20 Questions and Love Talk are real games. Love Talk's entry also sets `opens: "love-talk"`, so Play shows its own mode screen ([LoveTalkStart](../frontend/src/components/games/loveTalk/LoveTalkStart.jsx)) from Play Together's local state instead of setup, with the Partner companion already in the list; the mode screen creates the match. Setup's own preview path (**Preview match** and `MatchPreview`) is for an entry without `playable` or `opens`, which none has now.

- **Layers.** [api/games.py](../backend/app/api/games.py) → [services/games.py](../backend/app/services/games.py) (lifecycle, integrity, reactions, statistics) → [repositories/games.py](../backend/app/repositories/games.py) → the `game_*` tables. Engines in [app/games/](../backend/app/games/) are pure functions over a JSON state, so they can be tested exhaustively without a database.
- **Engine contract.** [base.py](../backend/app/games/base.py) defines `GameEngine`: `new_state`, `validate_state`, `seat_to_move`, `legal_moves`, `parse_move`, `play` (returns the new state plus facts such as `blocked`, `threat`, `fork` and `win`), `outcome`, `choose_move(state, seat, level, style, rng)`, `view`, `describe` and `describe_move`. The service never inspects a board itself. `TableEngine` in the same file adds optional methods for dice games with two to four seats (`start`, `level_for`, `with_chance`, `describe_event`, `reaction`). The service uses them only when an engine sets `stepwise = True`; Tic-Tac-Toe implements none of them. `ThinkingEngine` (`thinks = True`) is for games where choosing a move takes real time. It splits `choose_move` into `search_for` and `choose`, so the service can run the search in between with no transaction open. Only Chess uses it. `TimedEngine` (`timed = True`) is for games run by the server's clock. Its `setup` builds the state from the account's earlier matches, `play_at` and `settle` take the time from the service (`now_ms`), and `can_pause` and `talk_open` say when pausing and table talk are allowed. Only Quiz Battle uses it. `TalkingEngine` (`talks = True`) is for games whose companions speak lines written for the moment. Its `begin` starts a match from the companions, language and any setup options (`options_of` returns them for a restart), `act` plays the user's move with what the service knows (time, randomness, the account's history), `pending` names the next planned line, `reserve`, `said` and `drop` count, save or give up that line, and `erase` removes the conversation when the match ends. Truth or Dare, Would You Rather, 20 Questions and Love Talk use it; `games.talk_service` picks each one's service module, and a service's optional `prepare` adds what only the server decides at setup and restart (20 Questions' draw and mystery history).
- **Tic-Tac-Toe.** [tictactoe.py](../backend/app/games/tictactoe.py) stores a nine-character board. The seat that starts plays X. Minimax is written from scratch and memoized (5,477 positions). It scores a win as `10 - filled squares` and a loss as the negative, so it prefers quicker wins and slower losses. Beginner plays at random. Easy always takes a win, blocks half the time and otherwise prefers good squares. Medium searches, but on 25% of turns it picks a random weaker move when one exists. Hard always plays a best move; tests play every reachable game and show it never loses. Randomness comes from an injected `random.Random`.
- **Companions.** [personalities.py](../backend/app/games/personalities.py) gives each character a style (attacking, corners, centre, edges or balanced) drawn from their persona description. A style only weights moves the level already allows. On Hard it chooses between equally optimal moves, so the result never changes.
- **Reactions.** [reactions.py](../backend/app/games/reactions.py) holds 486 local lines: 12 events × 9 characters × English, Hinglish and Hindi. The service maps engine facts to one event per turn, avoids the last 12 lines used and skips minor events right after another reaction. Ludo adds 513 lines (16 events × 9 characters × 3 languages) in [ludo/commentary.py](../backend/app/games/ludo/commentary.py) and Chess adds 567 (17 events) in [chess/commentary.py](../backend/app/games/chess/commentary.py). Quiz Battle adds 432 (12 events) in [quiz/commentary.py](../backend/app/games/quiz/commentary.py). All three reuse the shared start, win, loss, rematch and leaving lines. No model call.
- **Integrity.** Clients send only the move (a square, a roll, a token or a chess move), the match `version` and an `action_id`. The server validates eligibility, status and turn, applies everything the request does in one transaction, and stores the outcome. In Tic-Tac-Toe that is the move and the companion's reply. In Ludo a roll, a token move and the companions' turns are separate requests, and in Chess so are the user's move and the companion's. In Quiz Battle the user's `next` and `answer` are moves, and companions' planned answers are saved when the question closes. `version` is SQLAlchemy's optimistic lock: a stale or concurrent write gets 409 with the latest match in `match`. A repeated `action_id` (move) or `request_id` (create, restart) returns the earlier result with `replayed: true`. Pause, resume and abandon are no-ops when already in that state.
- **Table chat.** `POST /games/matches/{id}/chat` reuses `chat.run_turn` with `remember=false`, text-only replies and a read-only description of the board from `engine.describe`. With two or more companions it becomes [a conversation they share](#shared-table-talk). The prompt says the engine alone makes moves and decides results. It goes through the usual chat rate limit, daily budget and review, plus a per-match allowance (50 messages by default) reserved atomically and released on failure. The screen doesn't show the allowance. When it runs out, the message box closes and suggests a new match.
- **Frontend.** [PlayTogether](../frontend/src/components/games/PlayTogether.jsx) loads the catalogue, every playable game's record (shown one at a time in a panel below All games) and the match lists. The match is addressed as `?match=<id>` (with the optional `companion` parameter), so links and reloads restore it. [MatchRoom](../frontend/src/components/games/MatchRoom.jsx) loads the match and opens the right game's screen. [TicTacToeMatch](../frontend/src/components/games/tictactoe/TicTacToeMatch.jsx) shows only what the server returned. It holds the companion's reply back for 650 ms to show "thinking" (skipped with reduced motion), reuses the same request body when retrying, and asks for the companion's move when the companion starts or the page reopens on its turn. It doesn't cancel requests it has sent: StrictMode remounts each new screen in development, and cancelling would lose the companion's opening move.

### Shared table talk

With two or more companions at a table, everyone hears everything said there. With one, none of this runs.

- **Pieces.** [group_talk.py](../backend/app/services/group_talk.py) decides who a message is for, who answers and when to stop, using plain rules. [graph/group.py](../backend/app/graph/group.py) writes the shared part of the prompt and checks replies against it. `shared_table_chat` in [api/games.py](../backend/app/api/games.py) connects them to the match. `group_talk` knows nothing about games: a caller supplies a `Group` (who is taking part, what's been said) and a `speak` function. [Group Chats](#group-chats) reuses its rules for who a message is addressed to, but not its one-request-per-reply loop.
- **Who is there.** The roster comes from the saved match: the user's name, each companion's name, pronouns, relationship and colour. The client can't add to it, and a history line from anyone else is refused (422 `not_at_table`). Every companion must be one the account may use, as for a move.
- **What's been said.** The browser keeps the talk for the open match and sends the latest 48 lines, each with its speaker: messages, replies and reactions. The server checks the speakers, quotes the newest 4,000 characters in full and cuts older lines to their first few words (no model call). Nothing is stored. A conversation is identified by `account:game:match`, separate from every private chat. It uses the uncheckpointed graph and never asks for saved details.
- **Who a message is for.** A name being called out ("Hi Kiara", "what do you think, Kiara?") beats the companion selected. A name only mentioned ("Aarav, will Kiara win?") doesn't. "Everyone", "you all" or "guys" means the whole table. Otherwise it's whoever is selected, or with **Everyone**, the companion just replied to, the one mentioned, or whoever has been quiet longest. Names work in English and Hindi, plus a few nicknames such as Didi.
- **Who answers.** Usually one companion. Everyone answers when the user calls on the table. After the last planned reply, one more may join in unasked: a companion the user mentioned, one the reply named, or (for a message to everyone) the quietest. The last two wait until a message has gone by with a single reply. Nobody speaks twice and three replies is the most, so it always ends.
- **One reply at a time.** Each is its own model call with only that companion's persona, through the usual safety check, review and budget, and is told what was answered before it. Other companions' lines carry the role `companion`, so they never count as its own in the prompt or the review.
- **Extra review.** A reply is sent back if it says someone at the table is absent, claims not to know what they said, speaks for someone else or repeats them. These are patterns, so an unusual wording can get through.
- **Serious moments.** After a crisis reply, or when the reply's own assessment says the user is upset, nobody else joins in. Messages after a crisis get one reply, and game reactions stop for that visit.
- **Failure.** Only the first reply has to succeed. Later ones are dropped if they fail, run out of budget, fall back to a stock line or take over 10 seconds altogether. A `turn_id` sent again within two minutes gets the same answer, from memory.
- **On screen.** All replies arrive in one response, and [LudoMatch](../frontend/src/components/games/ludo/LudoMatch.jsx) shows them one by one with a typing line between. Leaving the match drops any not yet shown.

Table talk doesn't survive a reload. Keeping it would mean storing messages on the server, which changes what the screen promises and needs a table, so it needs approval first.

### Ludo

[app/games/ludo/](../backend/app/games/ludo/) is pure Python: `board` (squares and paths), `state` (the saved position and its validation), `rules` (legal moves, captures, turns, ranking), `dice`, `strategies` (companion choices), `commentary` (reactions) and `engine` (the `TableEngine` that ties them together).

**Rules, version 1.**

1. A six brings a token out of the yard onto its starting square.
2. Tokens move clockwise and need the exact number to reach home.
3. Landing on an opponent on an ordinary shared square sends that token back to its yard. The four starting squares, four starred squares and the home lanes are safe.
4. A player's own tokens can't share an ordinary square. Safe squares and home lanes hold any number. Tokens pass each other freely; there are no blockades.
5. A six, a capture or a token reaching home earns one more roll. Several at once still earn one.
6. A third six in a row doesn't count and ends the turn.
7. With nothing to move, the turn passes by itself, unless the roll was a first or second six.
8. A player with all four tokens home takes the next place and stops playing. The match goes on until one player is left, who takes last place. First place counts as a win and any other place as a loss.

The user is always seat 0 and picks a colour. Two players sit opposite each other; with three or four, seats follow clockwise (red, green, blue, yellow).

**Positions.** A token is one number: -1 in the yard, 0 on its start, 1–50 on the 52-square track, 51–55 in its home lane, 56 home. The frontend maps these to the 15×15 drawing in [ludoBoard.js](../frontend/src/lib/games/ludoBoard.js), and tests on both sides check the same fixed squares.

**Turn states.** Match status (active, paused, completed, abandoned) is shared by all games. Inside an active match, Ludo's `phase` is one of:

| Phase | Accepted action | What follows |
| --- | --- | --- |
| `roll` | The player to act rolls. | `move` if a token can use the die. `roll` for the same player after a six with no move. Otherwise `roll` for the next player. |
| `move` | The same player picks a legal token. | `roll` for the same player after a six, capture or token home. Otherwise `roll` for the next player, or `over` when only one player is left. |
| `over` | None. | The match is completed. |

**Dice.** Every roll, the user's or a companion's, is `secrets.randbelow(6) + 1`, made while handling the request and saved in the same transaction as the step. Nothing is rolled ahead of time, and no level or style can affect it. A repeated `action_id` returns the saved roll. If two tabs roll at once, one roll is saved and the other tab gets 409 with that roll.

**Companion turns.** `POST /companion-move` plays companions until it is the user's turn or 24 steps are saved. Nothing runs between requests, so a closed browser or a restart leaves the match waiting and the next request carries on. The client has no say in what companions roll or move.

**How companions choose.** Each legal token gets a score in "steps", and the highest wins:

- squares moved, or 10 for leaving the yard
- plus the value of each captured token (its progress + 8)
- plus 12 for reaching home, and 3.5 for an extra roll a six hadn't already earned
- Medium and Hard: plus 4 for reaching a safe square or minus 2 for leaving one, minus what capture risk would cost
- Hard only: plus half the expected captures next turn, plus half the average best gain over the next six possible rolls

| Level | Random moves | What it sees |
| --- | --- | --- |
| Beginner | Always | Legal moves only |
| Easy | 45% | What the move itself gains |
| Medium | 10% | Also safe squares and direct capture risk to the moved token |
| Hard | Never | Also risk to all its tokens (including a six followed by a hit), threats and one roll ahead |

A style multiplies parts of the score. Weights not listed are 1, or 0 for leader, spread and whim. `leader` (up to 4 steps) favours the token nearest home, `spread` favours the one furthest back, and `whim` adds that many steps of random wobble below Hard.

| Companion | Style | Weights |
| --- | --- | --- |
| Aarav | hunter | capture 1.7, threat 1.6, risk 0.65 |
| Meera | playful | release 1.2, spread 0.5, whim 3 |
| Arjun Bhaiya | rival | capture 1.4, threat 1.4, risk 0.85, leader 0.3 |
| Ananya Didi | protector | safety 1.7, risk 1.5 |
| Papa | finisher | finish 1.5, leader 1, safety 1.2, risk 1.1 |
| Maa | guardian | safety 2.2, risk 1.9, capture 0.6, threat 0.5 |
| Kabir | steady | safety 1.2, risk 1.25 |
| Aditya | opportunist | capture 1.3, finish 1.4, release 1.2, risk 0.8 |
| Kiara | adventurer | release 1.5, spread 1.5, risk 0.75, whim 1.5 |

The work is fixed and small: at most 4 tokens × 6 rolls × 4 replies per choice. Levels are per companion and can differ at one table.

**Reactions.** At most one line per request. Captures involving the user and finishing places always get one. Smaller moments wait until the table has been quiet, and a companion doesn't make the same small remark again until two other lines have been said. `reaction.seq` is the step a line is about. These include the user losing a turn, the user leaving a token within reach, and a companion being captured by another.

**Screen.** [LudoMatch](../frontend/src/components/games/ludo/LudoMatch.jsx) treats the server's match as the only state. Animation replays steps the server has already saved and always settles on the server's position, so skipping or interrupting it changes nothing.

**Layout.** Everything a turn needs is in the board panel: the seats, one line saying whose turn it is, the board, and any problem or result. The sidebar holds only [TableTalk](../frontend/src/components/games/TableTalk.jsx). `tall` makes it fill its column without pushing its message box off screen, and stops new lines pulling the user away from older ones. Speed is in the match controls. The list of recent moves is there for screen readers only.

**Choosing a token.** [LudoBoard](../frontend/src/components/games/ludo/LudoBoard.jsx) makes a button of each token the server says can move, and outlines where each would land (`targets`), or only the one being pointed at. Tokens are small on a phone, so a tap within 22 px of one picks the nearest.

**Dice.** [GameDie](../frontend/src/components/games/GameDice.jsx) sits on each player's seat card. Only the user's is a button, enabled when the server says it is their roll and nothing is playing. A die shows its player's latest saved roll, or "?" before the first. The faces that flicker past while it spins are a CSS animation.

**Turn playback.** Four small modules, none of which can change a match:

| Module | Job |
| --- | --- |
| [ludoPlayback.js](../frontend/src/lib/games/ludoPlayback.js) | Pure. Turns saved steps into frames: `ready`, `roll`, `read`, `think`, `pass`, `pick`, `hop`, `capture`, `home`, `after`. Returns none if steps are missing or don't add up to the server's board, so the screen just shows that board. |
| [ludoPace.js](../frontend/src/lib/games/ludoPace.js) | Every duration, the three speeds, and each companion's pace and thinking text. To retime the game, edit this file. |
| [turnPlayer.js](../frontend/src/lib/games/turnPlayer.js) | Shows frames one after another with a single timer. Can add, stop and hold. |
| [useTurnPlayer.js](../frontend/src/components/games/ludo/useTurnPlayer.js) | Connects the player to React: freezes while the match is paused, and stops when the screen closes. |

- `LudoMatch.adopt` is the one way a server answer reaches the screen. It ignores answers older than the one shown, plays the new steps, and otherwise settles at once. Opening or reloading a match replays nothing.
- Pauses vary from step to step by step number, not at random. After six steps in one wait, they shorten.
- With reduced motion the frames that move are left out and the pauses stay.
- Pace and speed never leave the browser, so they can't affect dice, choices or what a companion knows. They are separate from levels and styles.

### Chess

[Chess](CHESS.md) has its own guide: installing Stockfish, rules, levels, styles, limits and licences. In short, python-chess enforces the rules, Stockfish scores the companion's options, and [strategies.py](../backend/app/games/chess/strategies.py) picks one to suit the level and the character.

- **Turn.** The user's move is saved by itself. `POST /companion-move` then runs a search with no transaction open, and saves the result only if the match is still active and at the same `version`.
- **Screen.** [ChessMatch](../frontend/src/components/games/chess/ChessMatch.jsx) shows the user's move at once and takes it back if the server refuses. Everything else on the board comes from the server's FEN and legal moves. A companion's saved move plays out as think, lift, slide and settle ([chessPlayback.js](../frontend/src/lib/games/chessPlayback.js)), using Ludo's `useTurnPlayer`. Until the piece moves, the screen keeps the earlier position, so a checkmate isn't given away.
- **Board.** [ChessBoard](../frontend/src/components/games/chess/ChessBoard.jsx) takes taps, drags and arrow keys, and turns to face the user's colour.

### Quiz Battle

[Quiz Battle](QUIZ.md) has its own guide: the question banks, how questions are chosen, time, scoring, companions and limits. In short:

- **Server clock.** [rules.py](../backend/app/games/quiz/rules.py) is pure functions over a saved state, with times passed in by the service. A question closes at its deadline (plus a second's grace while the user hasn't answered) or once everyone has answered. `POST /companion-move` applies whatever the clock has made due, and returns the match unchanged otherwise.
- **Secrets.** While a question is open, the view has its text, choices, time left, who has locked in and the user's own choice. The answer and everyone else's choices appear only after it closes. Pausing and table talk wait for the reveal (409 `question_open`).
- **Questions.** [bank.py](../backend/app/games/quiz/bank.py) loads and checks the banks, and [selection.py](../backend/app/games/quiz/selection.py) picks from the account's own saved matches, so history needs no table. New quizzes are started one at a time per account (`setting_up`), so two tabs can't take the same questions.
- **Screen.** [QuizMatch](../frontend/src/components/games/quiz/QuizMatch.jsx) shows only what the server returned. The countdown runs from `deadline_in_ms`, and the screen asks for news when `refresh_in_ms` says to, beside the user's own requests so it never holds up an answer. Answers can be given with A–D or 1–4. A screen reader hears the question, 10 and 5 seconds left, and the reveal. [QuizResult](../frontend/src/components/games/quiz/QuizResult.jsx) shows places and a review of every question.

### Truth or Dare

[Truth or Dare](TRUTH_OR_DARE.md) has its own guide. In short:

- **Moves without a model.** [rules.py](../backend/app/games/truth_or_dare/rules.py) decides whose turn it is, who asks, which prompt from the bank and which lines are due. Moves go through `/moves` as in every game and never call a model.
- **Lines one at a time.** `POST /games/matches/{id}/speak` writes the next planned line with `chat.complete_turn` and a `GroupContext` built from the match's stored events, so every companion hears the same conversation. The attempt is counted and committed first, the model runs with no transaction open, and the line is saved only if the match hasn't changed meanwhile. [services/truth_or_dare.py](../backend/app/services/truth_or_dare.py)
- **Behaviour.** [personas/social.py](../backend/app/personas/social.py) holds each companion's group manner, a relationship for each pair and the scenarios a step can call for. The words it suggests for each companion (`WORDS`) and “ji” for a parent figure follow the turn's language; the manner, pair styles, `DECIDERS` and `SOLVERS` are the same in every language. The step's instruction goes in `GroupContext.cue`, which [graph/group.py](../backend/app/graph/group.py) uses in place of its usual closing line.
- **Retention.** The conversation is kept in `state` while the match is unfinished and erased when it ends, is abandoned or is restarted.
- **Screen.** [TruthOrDareMatch](../frontend/src/components/games/truthOrDare/TruthOrDareMatch.jsx) shows the stored conversation and asks for each due line in turn. Table talk is closed during a match, since everything said is already shared.

### Would You Rather

[Would You Rather](WOULD_YOU_RATHER.md) has its own guide. In short:

- **Moves without a model.** [rules.py](../backend/app/games/would_you_rather/rules.py) picks the question (reusing Truth or Dare's selection), fixes the option order, holds the hidden choices, reveals them together and plans at most one reaction.
- **Choices in parallel.** While a question is open, `/speak` asks every companion still owing a choice at once, each through `chat.complete_turn` with `TurnContext.choice`. The respond node then asks for `selected_option` beside the explanation, and the checker requires it. Each choice is saved by its own task and session, only for the round and try it was asked for. [services/would_you_rather.py](../backend/app/services/would_you_rather.py)
- **Lines after the reveal** go through Truth or Dare's `speak_next` with this game's plans and limit.
- **Behaviour.** `social.DECIDERS` gives each companion its way of weighing a choice, and `CHOICE_SCENARIOS` the moments a choice or a reaction can be in.
- **Retention.** As in Truth or Dare: kept while unfinished, erased with every individual choice when the match ends.
- **Screen.** [WouldYouRatherMatch](../frontend/src/components/games/wouldYouRather/WouldYouRatherMatch.jsx) lays the question card and its actions beside a Table talk panel on Ludo's `GameTable`, asks for what's due, animates the reveal and keeps the conversation as the round history. Companions' lines that arrive together go up one at a time, 2 to 5 seconds apart, timed in the browser only (`CHOICE_PACE` in [wouldYouRather.js](../frontend/src/lib/games/wouldYouRather.js), through Ludo's `vary`).

### 20 Questions

[20 Questions](TWENTY_QUESTIONS.md) has its own guide. In short:

- **Moves without a model.** [rules.py](../backend/app/games/twenty_questions/rules.py) locks the user's secret and draws the companion's from the same category, alternates turns starting with the user, keeps a counter of 20 for each player, draws the hidden number of the companion's answered questions before it may guess, judges guesses through [wording.py](../backend/app/games/twenty_questions/wording.py) (or asks the user about their own secret), and decides win, loss or draw. The user's moves go through `/moves` and never call a model. Matches saved under the old one-host rules (`schema` 1) are read through [legacy.py](../backend/app/games/twenty_questions/legacy.py) and can only be ended.
- **A move in the reply.** A companion's turn is one `/speak` request through `chat.complete_turn` with `TurnContext.action`, a `GameAction` that adds the game's instruction and its own JSON keys (`action_type`, `question`, `guess`). The respond node splits those keys off before parsing the reply and returns them as the state's `game_action`, and the checker runs the game's own review on them, so a refused move is written again within the same request. `GameAction.style` adds a softer check on the first try only, for replies that open like an earlier line or only repeat the question. The rules check it again before recording it. Turns are written one after another. [services/twenty_questions.py](../backend/app/services/twenty_questions.py)
- **Two separate contexts.** The companion answers about its own secret from the secret's facts without a model when it can. Otherwise one request carries its secret, its earlier answers and the question, and nothing else of the game's conversation, and its reply is checked for the secret's names. Its turn request never carries either secret and lists only its own clues about the user's secret.
- **Lines** go through Truth or Dare's `speak_next` with this game's plans and limit. `social.SOLVERS` gives each companion its way of working out a mystery.
- **Result.** `save_moves` records a talking game's outcome when its engine has a `result` (20 Questions: win, loss or draw); the others still have none. Stopping early is `POST /abandon`, not a move.
- **Retention.** As in Truth or Dare: kept while unfinished; when the match ends, every written word and the user's own secret are erased.
- **Screen.** [TwentyQuestionsMatch](../frontend/src/components/games/twentyQuestions/TwentyQuestionsMatch.jsx) puts both players' cards, the category, the turn and a card for each secret beside a Table talk panel on Ludo's `GameTable`, asks for what's due, and paces the companion's lines 2 to 5 seconds apart in the browser only (`CLUE_PACE` in [twentyQuestions.js](../frontend/src/lib/games/twentyQuestions.js), through Ludo's `vary`). Counters, clues and the result wait for the line that announces them.

### Love Talk

[Love Talk](LOVE_TALK.md) has its own guide. In short:

- **Would You Rather for two.** [rules.py](../backend/app/games/love_talk/rules.py) keeps a round in Would You Rather's shape and imports that game's choice and line steps, so tries, late choices and erasure work the same way. It adds the mode, scenarios from [bank.py](../backend/app/games/love_talk/bank.py) in the bank's option order, no tally and no agreement count, and no Next while a choice is open (Skip is the way past).
- **Who plays.** [services/love_talk.py](../backend/app/services/love_talk.py) `check_table`: one companion in the `partner` category and an adult profile, checked on every request.
- **The partner's choice** is Would You Rather's `choose_all` with Love Talk's own plan: one `chat.complete_turn` with `TurnContext.choice` and `choice_game="Love Talk"`, told the scenario and options as shown and never the user's choice. Lines after the reveal go through Truth or Dare's `speak_next`. Limits are Would You Rather's settings.
- **Retention.** As in Would You Rather: kept while unfinished, erased with both choices when the match ends.
- **Screen.** [LoveTalkMatch](../frontend/src/components/games/loveTalk/LoveTalkMatch.jsx) is the preview's layout on Ludo's `GameTable` with Would You Rather's request and pacing logic (`CHOICE_PACE`); the partner's pick shows on the card only once its line is up.

### Adding a game

Implement `GameEngine` in `app/games/<game>.py` (or a package, like `ludo/`), register it in `app/games/__init__.py` with tests like `test_games_engine.py`, map its facts to reaction events and lines, and add an action schema to `MoveIn`. Dice games or games with more than two seats also implement `TableEngine`, games that need a slow search implement `ThinkingEngine`, games run by a clock implement `TimedEngine`, and games whose companions talk implement `TalkingEngine`. The tables, endpoints, statistics and integrity rules are shared. On the frontend, mark the catalogue entry `playable`, add a match component beside `tictactoe/`, `ludo/`, `chess/`, `quiz/`, `truthOrDare/`, `wouldYouRather/`, `twentyQuestions/` and `loveTalk/`, and open it from `MatchRoom`. A new state shape needs no migration because `state` is JSON with its own `schema` number.

## Group Chats

Rooms of two to six companions, stored on the server. [How it behaves](GROUP_CHATS.md)

- **Layers.** [api/groups.py](../backend/app/api/groups.py) → [services/groups.py](../backend/app/services/groups.py) (rooms, members, settings, clearing, deleting, pictures) and [services/group_chat.py](../backend/app/services/group_chat.py) (turns) → [repositories/groups.py](../backend/app/repositories/groups.py) → the five `chat_group*` tables ([schema](DATABASE.md#application-database)). Every query starts from a room owned by the signed-in account; another account's room is a 404.
- **A turn** is three short transactions with the model call between them, none held open across it. `start` validates the room and members, takes the room's lease (turn, attempt ID, expiry), stores or reuses the user's message as `pending`, and reads the context inside the members' boundary. Then one budgeted chat turn runs the graph. `save` writes the replies only if one conditional `UPDATE` finds the room still active, in the same epoch and leased to this attempt before its expiry, and members are still available; otherwise nothing is kept and the client gets 409 `turn_cancelled`. Edits that change the context (members, the two history and memory settings, clearing) release the lease and mark its message failed (a clear deletes it), which fences the old attempt out.
- **Speakers.** [group_routing.py](../backend/app/services/group_routing.py) turns the text into `Candidates` with plain rules (required speakers in written order, optional ones, the most replies allowed, who wasn't asked) before any model call. The model chooses among them and can't add anyone.
- **Graph.** [graph/group_chat.py](../backend/app/graph/group_chat.py), compiled without a checkpointer: `safety` (the local crisis check) → `generate` (one structured request for the whole batch, prompt from [group_contract.md](../backend/app/personas/prompts/group_contract.md), each candidate's persona and the shared identity rules) → `review` (the whole batch, then each reply through the private chats' checks) → back to `generate` once with the reason, or `finalize`, or `guard` when nothing usable is left, which reuses the private chats' safety model (`guard_verdict`). A crisis from any step goes to `crisis`, which writes Saathi's fixed support message with `sender: "safety"`.
- **Shared code.** The address rules from `group_talk`, `GroupContext` checks from [graph/group.py](../backend/app/graph/group.py), the language direction from the response node (`language_direction`), the identity prompt (`group_identity_prompt`), and saved-detail filtering and ranking from [db/memory.py](../backend/app/db/memory.py) (`accepted_quotes`, `by_relevance`). These were extracted without changing private chats.
- **Usage.** One `CHAT_TURNS` reservation a turn, released if nothing is saved; the tokens Groq reported are recorded either way. `group_model()` counts every HTTP request, the SDK's retries included, in `provider_requests` for metrics (route `group`). A locally caught crisis makes no model call and needs no budget.
- **Frontend.** [GroupChats.jsx](../frontend/src/components/groups/GroupChats.jsx) holds the rooms, threads, sending and pacing; [GroupThread.jsx](../frontend/src/components/groups/GroupThread.jsx) the conversation and composer; [GroupDetails.jsx](../frontend/src/components/groups/GroupDetails.jsx) the info panel and dialogs. [groups.js](../frontend/src/lib/groups.js) has the pure helpers (mentions, merging pages, pacing, error text). The browser stores nothing for groups; it reads everything from the API.

## Persona and history identity

[The registry](../backend/app/personas/registry.py) is the only record of each companion's name, gender and role, and separates visible character IDs from persisted history keys. Preserve both when changing labels, prompts, or portraits. Prompts live under [personas/prompts](../backend/app/personas/prompts/) and cover English, Hindi, and Hinglish. A persona file labels its examples `## english`, `## hinglish` and `## hindi`, and keeps one of each.

| Character | Relationship | Character ID | History key |
| --- | --- | --- | --- |
| Aarav | Male Friend | `aarav` | `friend` |
| Meera | Female Friend | `meera` | `meera` |
| Arjun Bhaiya | Elder Brother | `arjun` | `arjun` |
| Ananya Didi | Elder Sister | `ananya` | `sibling` |
| Papa | Father | `papa` | `papa` |
| Maa | Mother | `maa` | `parent` |
| Kabir | Counsellor | `kabir` | `counsellor` |
| Aditya | Male Partner | `aditya` | `aditya` |
| Kiara | Female Partner | `kiara` | `partner` |

Chats shows one adult partner. The browser picks the explicit saved preference first, followed by the most recent partner with messages, a gender-based suggestion when available, and the registry default. FastAPI independently applies the saved age threshold of 18 to both Partner chat endpoints and to listing and sharing Partner saved details ([eligibility](../backend/app/services/eligibility.py)). Shared Partner details never reach other companions for accounts without an adult profile. Memory management can show both Partner scopes for an adult account. Deletion is always allowed. Kabir defaults to text and can use synthesis with a configured character voice.
