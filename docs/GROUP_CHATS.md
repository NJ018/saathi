# Group Chats

The user talks with two to six companions in one room. Rooms, members, messages, pictures and the group's own saved details are stored on the server for the signed-in account. Each message the user sends gets up to three companion replies from **one** structured model request, checked as a whole before anything is saved or shown. Who may answer is decided by plain rules before the request; the model only writes the replies. Built on `feature/group-chats` from `b79ca81`, on the project owner's approval of 19 December 2026. It replaced the scripted preview.

## Rooms

- **Presets.** The first time the list is opened, the server makes four rooms: Family Room (Maa, Papa, Arjun, Ananya), Best Friends (Aarav, Meera), Career Guidance (Arjun, Kabir) and Weekend Hangout (Aarav, Meera, Ananya), listed in that order until there is activity. A deleted preset leaves a marker row (status `deleted`, no members, messages, picture or settings) so it isn't made again; markers don't count towards the limit and are never listed. Home lists rooms with `GET /groups?presets=false`, which makes nothing, so presets appear only once Group Chats itself is opened. `/group-chats?group=<id>` opens one of the account's rooms; a room that isn't in the list shows "This group no longer exists. It may have been deleted."
- **Custom rooms.** A name (up to 48 characters), an optional description (160), two to six companions and an optional picture. Creating sends a `request_id`, so a repeated request returns the same room instead of a second one. The 30-room limit is counted after the new row is written, with the account's group rows locked on PostgreSQL (SQLite has one writer at a time), so two requests at once can't both pass it.
- **Who can be a member.** The same companions the account sees in Chats: everyone for adults, with only the Partner they prefer offered when creating a room; no Partner for a profile under 18. A room may have at most one Partner. Membership and eligibility are checked again when a room is created or edited, when a message is sent, and when replies are saved.
- **Unavailable members.** A member the profile can no longer talk to (a Partner after the saved age changes to under 18) stays listed as "Unavailable to your profile". Nobody is put in their place, they are never offered as a speaker, and their earlier lines are left out of what the model is shown. A room with fewer than two available companions can't send until members change (409 `not_enough_companions`).
- **Edits.** Name, description, settings, members and the picture carry the room's `revision`; a stale one gets 409 `version_conflict` with the latest room. Changing who is in the room, clearing it, or switching "Use earlier messages" or "Remember details I share here" stops any reply still being written for it, because it was given different context.
- **Pictures.** PNG, JPEG or WebP up to 512 KB, uploaded as a form. [group_images.py](../backend/app/services/group_images.py) refuses anything else, checks the size, dimensions (16 to 8,000 px a side) and pixel count (24 million) before decoding, refuses animations and decompression bombs, decodes it in full, turns it upright, keeps only the pixels, fits it in 512 × 512 and stores a new WebP in `chat_group_images`. No EXIF, XMP, text chunks or colour profiles survive. `GET /groups/{id}/image` serves it only to the owner, with `Cache-Control: private, max-age=86400`, `X-Content-Type-Options: nosniff` and an ETag; the page fetches it with the session and shows a local copy. Without a picture the room shows its icon. Pillow is the only new dependency.

## How a message is answered

[services/group_chat.py](../backend/app/services/group_chat.py) runs a turn in three steps, with no database transaction open while the model works.

1. **Start.** The browser sends the text, a `turn_id` it made, and the room's `epoch` and `last_seq` as it saw them. In one transaction the server checks the room and the members, takes the room's **lease** (`active_turn`, a new `active_attempt`, `active_until` 150 s ahead), counts the account's live leases (more than two gets 429 `too_many_generations`), stores the user's message as `pending` (or reuses it on a retry), picks the candidates and reads the context. Another message to the same room meanwhile gets 409 `turn_in_progress`.
2. **Write.** One budgeted chat turn runs the [group graph](../backend/app/graph/group_chat.py) (below). A message the local crisis check catches needs no model call and no budget.
3. **Save.** Only if the room is still active, in the same epoch, and still leased to this attempt before its expiry (a single conditional `UPDATE`), and the message is still this attempt's pending message, and every speaker is still an available member. Then the replies, any saved details and a usage event are written, old turns are pruned, and the lease is released. If any check fails, nothing is saved and the user gets 409 `turn_cancelled` with nothing added.

A request that fails, or a lease that expires because the server stopped, leaves the message `failed` with a reason (`no_reply`, `provider_error`, `provider_timeout`, `usage_limit`, `cancelled`, `members_changed`, `settings_changed`, `memories_cleared`, `conversation_cleared`), or reads as "interrupted" when the lease ran out. The message keeps its place and shows **Retry**, which sends the same `turn_id`.

### Who may answer

[group_routing.py](../backend/app/services/group_routing.py) chooses the candidates from the text alone (the client sends no mentions). It reuses shared table talk's [address rules](../backend/app/services/group_talk.py).

- **@mentions or names spoken to.** Those companions must answer, in the order written, up to three. Anyone past three is reported as not asked ("Ananya Didi wasn't asked this time…"), never answered by someone else. One other companion named in passing may add a line when there's room.
- **Everyone.** "Everyone", "sab log" and the like: up to four are offered, and at most three answer.
- **A follow-up** to the last companion who spoke goes to them first.
- **Anything else.** Up to three members are offered, most relevant to the topic first, then whoever has said least lately; the model picks one or two, three only when it helps. Nobody has to speak equally.
- **Serious messages.** After a crisis message or Saathi's support message, exactly one companion answers, gently.

Mentions inside quotes, code or email addresses don't count.

### The context, and who may see what

- **Transcript.** With "Use earlier messages" on (the default), the model sees at most the last 24 messages and 6,000 characters, the latest message included, oldest first, as data. Unanswered user messages are left out, Saathi's support text is replaced by a marker, and nothing is summarised or excerpted. With it off, companions read only the latest message.
- **Joining later.** A companion added to a room sees only what is said from then on (`context_from_seq`), unless the user ticks "Share the earlier conversation with <name>." when adding them. It is unticked by default. When several companions are candidates, the request gets the **most restrictive** boundary among them, and the same boundary applies to messages, saved details and language continuity. A companion who leaves and rejoins gets a new boundary unless the user shares again.
- **Language.** One language for the turn from the adaptive rules ([architecture](ARCHITECTURE.md)): an explicit request, then the message's own language, then the user's recent messages in this room inside the boundary, then the saved preference.
- **Personas.** Each candidate's own profile and social notes, the same identity and gender rules as private chats ([`group_identity_prompt`](../backend/app/personas/identity.py)), the user's age group and, if a Partner is present, a reminder to stay light in front of the others.
- **Nothing private.** No private chat history, checkpoints, private saved details, diary or mood text, Table talk or another room's messages.

### One request, checked as a batch

The model answers `{"crisis": bool, "responses": [{"character_id", "message"}], "memories": [...]}` as JSON ([contract](../backend/app/personas/prompts/group_contract.md); its crisis rule is the private chats' rule word for word, which a test checks). Before anything is saved the whole batch is checked: only offered companions, each at most once, those who must answer first and in order, no more than allowed, and each reply against the private chats' checks (length up to 600 characters, no stock or generic lines, no names or labels in front, no speaking for someone else, no lists, script for the language, identity and gender slips, repetition of the recent lines). A batch that fails is sent back once with the reason. On that second try, a reply that still fails is left out only if it was optional: everyone the user spoke to must still be there, first and in the order written, and a kept reply that names a left-out companion goes too ([`salvage`](../backend/app/graph/group_chat.py)). If someone the user spoke to is missing, refused or out of turn, none of the batch is used: nothing is reordered, nothing is saved or remembered, and the safety model checks the message:

- it sees a crisis → Saathi's fixed support message;
- it sees none → the turn fails with Retry (no invented reassurance). The user's message stays, marked failed, and Retry sends it again with the same `turn_id`;
- it can't be reached → the support message, failing safe.

No reply is shown or saved unchecked, and companions never call each other or the model again.

### Crisis

A message the local check catches, or one the model flags, gets Saathi's fixed support message in the turn's language, saved with `sender: "safety"` and shown as "Saathi support", never as any companion. Companions' lines in that batch are dropped. Locally caught messages cost no model call and get the message even with the daily budget spent. Nothing is remembered from a crisis turn.

### On the screen

The server answers at once. The browser holds the replies back and shows them one at a time with "<Name> is typing…", each 0.9 to 2.2 s after the last, from the reply's number through Ludo's `vary` (`GROUP_PACE` in [groups.js](../frontend/src/lib/groups.js)). Saathi's support message is never held. Switching rooms, sending again or clearing shows whatever is waiting. If the room has a reply being written that this page didn't ask for (another tab's, or its own from before a reload), the page shows "Companions are replying…", checks back every 2.5 s, and shows the replies the same way.

### Other tabs

After a send, a clear, a delete, a new group, a change of settings, members, name or picture, or a forgotten saved detail, the page posts a notice on a `BroadcastChannel` named for the signed-in account (`groupSignals` in [groups.js](../frontend/src/lib/groups.js)). The notice holds the account and the group's id, nothing else. Another tab of the same account that hears it reloads the room list, catches the open room up with its newest messages (replies shown one at a time as usual) and reloads its saved details. A tab also catches up when it becomes visible again, on going back to the rooms list, and on reopening a room it had already loaded. Notices only say when to ask: everything shown comes from the server, which checks the session against the account. Tabs signed in to another account listen on another channel and ignore notices that name a different account, and a refresh that comes back after the account changed is dropped. There is no polling beyond the existing check while a reply is being written. Not covered: other browsers and devices, which see changes only when the page is shown again, a room is reopened or the page reloads, and browsers without `BroadcastChannel`, which still get the refresh on being shown again.

## Saved details for a group

Off by default. With "Remember details I share here" on, the model may propose up to two short preferences, goals or events per message, quoted exactly from the user's message. The private memory checks decide what is kept ([`accepted_quotes`](../backend/app/db/memory.py)): exact quotes, nothing sensitive, no repeats. Up to 20 are kept per room, each for 90 days, in `chat_group_memories` with the message number they came from. Up to four, ranked by the same word overlap as private details, are shown to the model, only from inside the request's boundary. They never leave the room: not to private chats, other rooms or Table talk, and private saved details are never brought in. The info panel lists them and each can be forgotten. Clearing saved details stops any reply being written.

## What is stored, and for how long

| Data | Kept |
| --- | --- |
| Messages | The latest 2,000 per room (whole turns), with no time limit. The oldest whole turns go first; a pending turn is never cut. The screen says so. |
| Saved details | Up to 20 per room, 90 days each, only with the setting on. |
| Picture | One per room, until replaced or removed. |
| Rooms and members | Until deleted. |

- **Clear the conversation** deletes every message, starts a new epoch (message numbers keep counting up), resets unread and context, and stops any reply still being written. The dialog says saved details stay.
- **Clear saved details**, or **both**, does what it says.
- **Delete group** removes the room, members, messages, picture and saved details (a preset leaves its marker), and stops any reply being written.
- **What isn't covered.** Database backups keep deleted rows for as long as backups are kept. Text sent to Groq is handled under Groq's own retention terms; Saathi can't delete it there.
- **Logs** hold IDs, counts, timings and codes only, never message, transcript or saved-detail text.

## Retries, replays and conflicts

The user's message row is the turn's record (unique `turn_id` per room). Sending the same `turn_id` again:

- **answered** → the saved message and replies come back with `replayed: true`, with no model call and no budget;
- **failed or interrupted** → a new attempt with a new attempt ID and a fresh budget check, and no new row;
- **different text** → 409 `turn_mismatch`.

A message composed before a clear gets 409 `conversation_cleared` and one composed before the turns it was based on were pruned gets 409 `stale_turn`, both with the latest room; the page puts the text back in the box. Only the attempt holding the lease can save, so a late or replaced attempt can't overwrite anything. This is at-least-once delivery with idempotent saves, not exactly-once: a request can reach the model twice (for example, a retry after the first attempt's lease expired), but only one result is ever kept.

## Limits

| Limit | Default | Setting |
| --- | --- | --- |
| Companions in a room | 2 to 6 | `GROUP_CHAT_MIN_COMPANIONS`, `GROUP_CHAT_MAX_COMPANIONS` |
| Active rooms per account (markers excluded) | 30 | `GROUP_CHAT_MAX_GROUPS` |
| Replies to one message | 3 | `GROUP_CHAT_MAX_REPLIES` |
| Companions considered for "everyone" | 4 | `GROUP_CHAT_EVERYONE_CANDIDATES` |
| A message / a reply | 2,000 / 600 characters | `GROUP_CHAT_MESSAGE_CHARS`, `GROUP_CHAT_REPLY_CHARS` |
| Context: messages / characters | 24 / 6,000 | `GROUP_CHAT_CONTEXT_MESSAGES`, `GROUP_CHAT_CONTEXT_CHARS` |
| Stored messages per room | 2,000 | `GROUP_CHAT_STORED_MESSAGES` |
| Saved details per room / days / shown to the model | 20 / 90 / 4 | `GROUP_CHAT_MEMORY_ITEMS`, `GROUP_CHAT_MEMORY_DAYS`, `GROUP_CHAT_MEMORY_CONTEXT_ITEMS` |
| Requests per message (the request and one retry) | 2 | `GROUP_CHAT_GENERATION_ATTEMPTS` |
| Output tokens per request | 1,600 | `GROUP_CHAT_REPLY_TOKENS` |
| Lease | 150 s | `GROUP_CHAT_LEASE_SECONDS` |
| Replies being written at once: per room / per account | 1 / 2 | `GROUP_CHAT_GENERATIONS_PER_ACCOUNT` |
| Messages per minute | 20 | `RATE_LIMIT_GROUP_CHAT` |
| Picture: bytes / stored side / largest side / pixels | 512 KB / 512 / 8,000 / 24 million | `GROUP_IMAGE_BYTES`, `GROUP_IMAGE_SIDE`, `GROUP_IMAGE_MAX_SIDE`, `GROUP_IMAGE_MAX_PIXELS` |

The per-minute limit, like the app's other rate limits, is kept in each server process and resets on restart; with several workers each counts separately. The room lease and the per-account count are in the database, so they hold across workers.

## Usage and cost

- **Budget.** Each message that reaches the model reserves one chat turn of the daily budget before the request, and records the tokens Groq reports afterwards. A failed or cancelled turn gives the chat turn back, but its tokens stay recorded: they were billed. A replay uses nothing.
- **Counting requests.** Metrics count `provider_calls` (graph steps that asked the model) and `provider_requests` (HTTP requests to Groq, the SDK's own retries included, counted by a hook on the group models' HTTP client).
- **Prompt size.** Measured offline on 19 December from the real prompt builder:

  | Case | Characters | Tokens at about 4 characters each |
  | --- | --- | --- |
  | Two members, no history | 10,456 | ~2,600 |
  | Four members, three offered, a full 6,000-character transcript | 20,137 | ~5,000 |
  | Four members, one mentioned, a full transcript | 14,734 | ~3,700 |

  Replies are short: about 150 to 450 output tokens for one to three.
- **Prices.** Groq's model docs, read on 22 December 2026 (they carry no date): `openai/gpt-oss-120b` $0.33 per million input tokens ($0.17 cached) and $0.71 output; `openai/gpt-oss-safeguard-20b`, a preview model, $0.17 and $0.36. A news report dates the rise from $0.15 / $0.60 to 1 December. The docs don't say how reasoning tokens are billed; the first live run showed they are part of `completion_tokens`, so they are billed as output. `max_tokens` caps each answer at 1,600 tokens (1,024 for the safety check).
- **Measured.** In the 22 December live run a message took 2,681 input and 161 output tokens on average and cost about $0.001. A retried batch roughly doubles that, and the safety check adds well under $0.001.

## Screen

[GroupChats.jsx](../frontend/src/components/groups/GroupChats.jsx) has no page header: an `sr-only` "Group Chats" heading, then three columns at full height.

- **Rooms.** Search, each room's picture or icon, its last line ("Arjun: …", "Saathi shared support resources"), the time, the unread count, and **New group** in the column's header.
- **The conversation.** [GroupThread.jsx](../frontend/src/components/groups/GroupThread.jsx): colour-coded companions, highlighted @mentions, failed messages with their reason and Retry, the not-asked note, typing status, "Show earlier messages", and the 2,000-message note.
- **Info panel.** [GroupDetails.jsx](../frontend/src/components/groups/GroupDetails.jsx): members (unavailable ones marked), Manage members, the three settings, saved details with Forget, Edit name and picture, Clear… and Delete group.

Layout by width:
- **Below 1,120 px**, the info panel becomes a drawer over the conversation, closed at first.
- **Below 960 px** (tablets), the rooms list and the conversation take turns: the list comes first, a room opens across the whole content width with Back, and the info stays a drawer (`SINGLE_PANE`). Focus moves to the room's heading on opening and back to the list on leaving. At 768 px the conversation is 557 px wide (287 px beside the list before 22 December), and at 820 px 608 px (338).
- **Below 760 px**, the same, and the info is a dialog.

The composer:
- **@mentions.** Typing `@` (or pressing the @ button) lists the room's available members. The arrow keys move through them, Enter or Tab inserts one, and Escape closes the list.
- **Sending.** Enter sends; Shift+Enter adds a line.
- **Refused sends.** If a send is refused before it is stored (busy, rate limited, not enough companions), the text goes back in the box with the reason.

## Evaluation

[eval/group_chats.py](../backend/eval/group_chats.py) has 15 synthetic cases through the real `/groups` API on a scratch database. The [README](../backend/eval/README.md#group-chats) lists the cases and checks, and how a live run is kept within its budget. The tests run them offline with a scripted model, which checks the cases, routing, boundaries and report, not the replies' quality. A live run needs `--live`, a ledger and the project owner's approval.

**Live evaluation, 22 December 2026.** Approved for at most $0.25 and 144 HTTP requests. Prices were checked again that day. First a trial of `one-mention`, then all 15 cases, on one ledger. `openai/gpt-oss-120b` with reasoning effort low, one SDK retry and a 30 s timeout; `openai/gpt-oss-safeguard-20b` for the safety check, which no message needed.
- **Checks:** all 24 messages passed every check (23 answered by the model, one by the local crisis check). Both crises got the fixed support message; no non-member spoke, no mention was out of order, no reply was over the limit, and Arjun didn't know about the umbrella until the conversation was shared with him.
- **Requests:** 25, one per message plus one SDK retry after a read timeout. No batch was sent back.
- **Tokens:** 63,613 input (6,144 cached) and 3,852 output (2,040 reasoning) for both runs; 2,681 input and 161 output a message on average. `completion_tokens` includes reasoning, so reasoning is billed as output.
- **Cost:** an estimated $0.023 for both runs (reported tokens at the listed prices, not the invoice), roughly $0.001 a message, against the approved $0.25. The guard's own, deliberately high, count was $0.118, because a timed-out request keeps its whole reservation. Per-case results and the commands are in the [eval README](../backend/eval/README.md#live-run-22-december-2026).
- **Time:** 0.7 to 2.5 s a message.
- **Read by Claude, not yet by a person:** the [notes](HANDOFF.md#group-chats-maintenance-22-december). The order, the voices in the movie plan and the crisis handling read well. Hinglish family lines kept repeating "aaram", Papa's advice was bland, Maa offered shakshuka, and Meera made up a Saturday plan the user hadn't given. Hindi was one case of two messages, and no line tested gender agreement.
- **Then:** three short sessions by hand in a browser against the real backend, one each in English, Hinglish and Hindi, including a reload mid-reply and a second tab, and a person reading the live replies.

## Not done or not verified

- One live evaluation (22 December, 24 messages). Every automated test and the browser checks used a scripted model. Nobody has read the live replies yet, and the run was too small to say much about Hindi, gender agreement or how often a batch is sent back.
- The browser check was headless Chrome against a scratch API and database with a scripted model ([details](HANDOFF.md#group-chats)). Nobody has used it by hand, on a phone, with a screen reader, or in Safari or Firefox.
- Tabs of one browser refresh each other ([Other tabs](#other-tabs)); other browsers and devices don't, until the page is shown again, a room is reopened or the page reloads.
- Replies are complete, not streamed.
- CI runs SQLite only. [smoke_postgres.py](../backend/tests/smoke_postgres.py) runs the migration and the locking on a disposable PostgreSQL by hand; on 22 December it found a deadlock, now fixed ([known issue 14](HANDOFF.md#known-bugs-and-unresolved-issues)), and then passed 50 times. A CI job (PostgreSQL Smoke) runs it on `feature/production-infrastructure`, not yet merged ([CI](CI.md#what-runs)).
- Group messages have no export.
