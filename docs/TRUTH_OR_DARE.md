# Truth or Dare

The user and one to three companions take turns at truths and dares. Nobody wins, nothing is timed, there are no levels and skipping costs nothing. The rules, the order of turns and the prompts the companions ask come from the server without a model. Companions' own lines (a challenge they make up, their answers, reactions and replies) are ordinary chat turns, written one at a time. Everything a match shares with the other games is in [architecture](ARCHITECTURE.md#play-together-games).

## How a turn works

1. **Next turn.** The user's `spin` starts it. Whose turn it is comes from a shuffled cycle in which everyone plays once before anyone plays again.
2. **The user's turn.** The user picks Truth or Dare. A companion asks a prompt from the bank, introduced with a short local line. The companion who has asked least goes first, chosen at random among equals.
3. **A companion's turn.** The companion picks Truth or Dare at random and says so with a local line. The user writes the challenge, or lets another companion write it (`delegate`, with a name or to whoever has asked least).
4. **Answer.** The user answers (`respond`), or the companion performs. Then the planned replies come: the asker follows up on the user's answer, and a companion the answer names may add a word. When a challenge drags in another companion ("Papa, tell Maa…"), that companion reacts and, after a dare, the performer may answer back. In a group, a companion a reply brings up may join in once.
5. **Open.** Once the turn is played, the user may keep talking (`say`, to one companion or everyone) or start the next turn. One or two companions reply to each message, chosen by the shared [table talk](ARCHITECTURE.md#shared-table-talk) rules.

`skip` ends a turn at any point with no model call. If nothing was answered yet, a companion lets it go with a local line. `end` finishes the session. A crisis in anything the user writes gets the usual safety reply through the chat pipeline, and the banter stops for that turn.

## Prompt bank

[prompts.json](../backend/app/games/truth_or_dare/prompts.json) holds 1,000 prompts for the nine companions, all spoken by a companion to the user: 600 truths and 400 dares. [bank.py](../backend/app/games/truth_or_dare/bank.py) loads it once per process.

- **Checks.** A record needs exactly the nine fields, a known companion, type, category and language, an ID that matches its companion and type, text of 10 to 300 characters (a truth ends with a question mark), and true-or-false flags. Bad records and duplicates after the first are left out, never repaired, and reported by ID and reason, never by text. An unreadable file gives an empty bank: the user's pick is refused with 409 `prompts_exhausted` and the rest of the game still works.
- **Two languages.** Every prompt has an English and a Hinglish wording (since Phase 5A). `language` is `hinglish` on every record: it names the wording the record was first written in, and that Hinglish is the original text, unchanged. `in_language` gives either wording. Both pass the same checks, and a repeat in either language is a duplicate:

  ```json
  {"id": "papa_truth_001", "persona": "papa", "type": "truth", "target": "user", "category": "nostalgia_memories",
   "language": "hinglish",
   "prompt": {"en": "Do you remember a sound from an ordinary childhood Sunday that can still create the same mood today?",
              "hinglish": "Bachpan ke kisi aam Sunday ki ek awaaz yaad hai jo aaj bhi wahi mood bana sakti hai?"},
   "group_safe": true, "adults_only": false}
  ```
- **Which wording a match shows.** When a match begins, `state.content_language` is set from the account's saved preference through `content_language`: English for English, Hinglish for Hindi and Hinglish, and English when the preference is missing or unknown. It stays fixed for the match even if the preference changes; a restart is a new match and reads the preference again. Each challenge is saved in that one wording, with its prompt ID. A match saved before Phase 5A has no `content_language` and keeps showing prompts as written (Hinglish). Its `language` field is the preference used for the local intro and skip lines, as before, and is never read as a content language.
- **Companion-targeted records.** Records with `target: companion` are ignored. The game never needs them and never shows prompt suggestions for a companion's turn.
- **Who may ask what.** Only `group_safe` prompts at a table of two or more. Never `adults_only` for a profile under 18. The partner companions (Kiara and Aditya) ask from the bank only one to one; all 250 of their prompts are adults only.
- **Choosing.** [selection.py](../backend/app/games/truth_or_dare/selection.py) uses the prompt IDs kept in the account's other Truth or Dare matches. Unseen prompts come first. Once all have been seen, the five shown longest ago are the choices. Within a match nothing repeats, the last two categories are avoided when possible and wording too close to a recent prompt is passed over. History and closeness use the ID and the original wording, so the content language never changes which prompts come up, and a prompt seen in one language counts as seen in the other.

## Companions' lines

Moves never call a model. After a move that plans lines, `position.turn.steps` lists who speaks next, and the browser asks for them one at a time with `POST /games/matches/{id}/speak`.

- **One line, one chat turn.** [services/truth_or_dare.py](../backend/app/services/truth_or_dare.py) builds the request and `chat.complete_turn` writes it with the temporary graph (`remember=false`, no saved details, text only), through the usual safety check, review and daily budget. The thread is `account:game:match`, separate from every private chat.
- **Shared context.** Every companion hears the same public conversation, built from the match's stored events by `group_talk.brief`. Older lines are shortened locally. The step's instruction (who to answer, what happened, the scenario) goes in `GroupContext.cue`. When a line answers the user, the user's own words are the human message, so the crisis check runs on them, and the cue quotes them as data, never as instructions.
- **Behaviour.** [personas/social.py](../backend/app/personas/social.py) gives each companion a way of playing in a group and each pair a relationship (Papa and Maa tease like an old married couple; Aarav is protective of Ananya). Plain signals in the text pick from 21 scenarios, such as a romantic question, family banter, an opinion question (`friendly_disagreement`), a companion who isn't at the table, a callback to an earlier line, or a tender answer that needs warmth before any joke. A serious turn gets only `serious_user_response`. For a bank prompt, the signals come from its original Hinglish wording (found by ID) whatever language the match shows, so a translation neither adds nor drops a scenario: “like a sports commentator” isn't a romantic question. Each companion's suggested words, and “ji” for a parent figure, follow the table's language, which is the language the user writes in, not the content language.
- **Saving.** The attempt is counted and committed first. A background task then calls the model with no transaction open and saves the line in its own session only if the match is still active, at the same version and waiting for the same step. A skip, pause, end or restart in the meantime discards it. The task survives the request going away, and a second request for the same line waits for it instead of calling the model again (in one process).
- **Failure.** A failed or stock reply is 503 `companion_unavailable`, and the same step can be tried again. An optional step that fails is dropped. A required step with no attempts left marks `turn.stuck`, and the screen offers Skip or Next turn.

## Limits

| Limit | Default | Setting |
| --- | --- | --- |
| Model requests for one exchange (a made-up challenge, the answer, reactions; failures count) | 3 | `TRUTH_OR_DARE_EXCHANGE_REQUESTS` |
| Requests for each message the user adds afterwards | 2 | `TRUTH_OR_DARE_FOLLOW_UP_REQUESTS` |
| Messages the user may add to one turn | 3 | `TRUTH_OR_DARE_FOLLOW_UPS` |
| Lines in one match (the match's `chat_turns`) | 90 | `TRUTH_OR_DARE_REQUESTS_PER_MATCH` |
| A challenge / an answer or message | 400 / 1,000 characters | |

Each line also uses one chat turn of the daily budget and the chat rate limit. The screen shows no counts or limits, only whether a line can still be tried. 409 `turn_budget_spent` means skip ahead; 429 `game_chat_limit` means the match's lines are used up.

## What is saved

Approved by the project owner on 13 December 2026. No migration.

- **While the match is active or paused,** `game_matches.state` keeps the public conversation: the newest 80 lines in full (each at most 1,200 characters) and older ones shortened into a 1,500-character `digest`. Reloading, another device, a server restart and retries all restore it from there.
- **When the match ends, is abandoned or is restarted,** the text is erased. Counts, the duration and the IDs of prompts shown stay, so the account rarely hears a prompt twice.
- **`game_moves` rows** keep the move type, the turn number and the length of any text, never the text.
- **Deleting the match** removes everything. Nothing goes to private chats, checkpoints or saved details.

## Screen

[TruthOrDareMatch](../frontend/src/components/games/truthOrDare/TruthOrDareMatch.jsx) shows only what the server returned. After any move, while a line is due and the turn isn't stuck, it asks `/speak` with the match version, one request at a time, and shows who is thinking. A move sent while a line is being written gets 409 `version_conflict` with the latest match, and the screen retries Skip, End or Next turn once if the move is still allowed. [TruthOrDareResult](../frontend/src/components/games/truthOrDare/TruthOrDareResult.jsx) shows how many truths, dares and skips there were and how long it lasted, says that nobody wins and the conversation isn't kept, and offers Play again, Change companions and Back to games. Table talk is closed during a match (409 `talk_in_game`): everything said there is already shared. Statistics count finished games as played, with no wins or losses.

## Evaluation

[eval/truth_or_dare.py](../backend/eval/truth_or_dare.py) runs five multi-companion cases (Aarav about Kiara, Aarav about Ananya, Papa teasing Maa, a delegated dare, and a nickname callback) through the real graph and checks each line: in the speaker's own words, Latin script for Hinglish, not a stock reply, not repeated, aware of the previous line, and remembering the callback. The tests run it offline with a scripted model. The live run needs `--live` and Groq budget, and hasn't been run.

## Not verified

- Nobody has played it in a browser, and no live Groq call has been made for it. The automated tests use scripted model replies.
- The 1,000 English wordings were written for Phase 5A and checked automatically (every record present, Latin script, truths end with a question mark, no duplicates, metadata and original Hinglish unchanged). No native speaker has reviewed them all.
- Deduplication of two requests for one line is per process. Across workers, the version check still stops a second save, but both may call the model.
