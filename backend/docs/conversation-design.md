# Conversation architecture review and implementation

The original request path called a crisis judge, an understanding judge, a chat
model, and a reply judge. That meant four model requests on an ordinary turn,
with extra draft/check calls on retries. Understanding had only emotion, topic
and strategy. All roles shared the same general listening instructions and a
short personality paragraph. Several encouraged simulated personal experience;
the partner could claim feelings between visits. Independent judges also had
inconsistent context windows and sometimes rejected their own tool/JSON output.

Memory was a LangGraph checkpoint scoped by user/persona/conversation. It could
remember an existing conversation, but could not retrieve approved facts in a
new conversation. Turning memory off used a random checkpoint ID, so transcripts
were still written even though they would not be recalled. TTS used the same
stock voice and default settings for every mood/persona. The frontend already
supported voice playback, recording, preferences, and local chat history.

## Current flow

`keyword safety → combined assessment/reply → local review → finalize → voice`

Keyword crisis matches return fixed, localized safety text with zero model
requests. Other messages use one existing Groq model request returning validated
JSON containing a natural reply and tentative emotion/intensity/confidence,
intent, language, strategy, crisis flag and optional quoted memory candidates.
Indirect crisis signals route to the same fixed safety response. If neither
attempt at a reply is usable, a separate safety model checks the message for a
crisis before a fallback is sent. No metadata or
model reasoning is exposed to the frontend. The independent understanding and
judge passes are no longer on the normal route.

The local reviewer checks explicit dependency, identity, and diagnosis
violations. It preserves valid casual replies and applies additional style and
intent checks to other drafts. A rejected or malformed result receives a bounded
retry (one by default), then a localized fallback. The main model also follows
the shared safety instructions.

Each character has a distinct prompt with an English, a Hinglish and a Hindi example,
and each turn gets only the one in its language.
The same graph handles all characters. The model sees bounded recent messages,
local time, explicit intent, the preferred name and gender where available, an age
band, language and address form, and consented details. The API supplies personal
settings and retrieved notes through LangGraph runtime context, separate from
checkpoint state. A shared note carries a flag marking it as a detail the user
shared from another companion. It does not imply a shared chat history.

## Multi-turn context and turn reliability (December 2026)

The prompt now carries more of the conversation without extra model calls:

- who the companion and the user are, from the registry and the saved profile
  ([details](../../docs/ARCHITECTURE.md#who-is-who));
- the openings, endings and questions of the last three replies, so they are not reused;
- a tentative context trail of the last three assessments (emotion, intensity, intent,
  strategy, short topic), persisted in the checkpoint and framed as estimates;
- a continuation hint for brief messages ("ok", "hmm", an emoji), whose language
  follows the user's latest message that showed one;
- for temporary chats, up to 12 recent turns supplied by the device as untrusted context.

Parsing keeps a valid reply when only metadata is malformed, provided the crisis flag
is a real boolean. The reviewer still rejects explicit violations, but no longer
regenerates a specific reply because it contains "your feelings are valid", a negated
"you shouldn't have to", or a question in the middle. Repetition and invented-memory
checks also consider temporary-chat history.

Each turn has a client `turn_id`. A retry of an answered turn returns the stored reply
without another model call, and one turn runs at a time per thread. Replies are not
streamed, because the crisis flag and review apply to the whole reply. See the
[decision records](../../docs/DECISIONS.md).

## Consent and retention

The verified Supabase ID scopes profiles, sessions, checkpoints, and notes. Each
old category key remains the storage key for its default character. The other
characters have separate keys. Memory-off turns use an
uncheckpointed graph and do not write a transcript or emotional assessment.
Usage logs retain only the existing user/persona, character count, time and crisis
flag. Daily provider counters (`provider_usage_daily`) hold only per-account
quantities of turns, tokens, voice notes and spoken characters. Each provider call
also has its own timeout and at most `PROVIDER_MAX_RETRIES` network retries. These
are separate from the reviewer retry. The normal model input is capped by message count and character budget.
The active checkpoint's message list is also bounded, but historical checkpoint
snapshots are not a deletion mechanism and can retain earlier conversations.

Cross-conversation saved details require a separate explicit opt-in, default
off, plus conversation memory enabled. Only small exact quotes from the latest
user message can become preference/goal/event records. They are scoped by user
and character, deduplicated, capped, expire by default after 90 days, and receive
additional sensitive-content filtering. Emotion labels, diagnoses, trauma,
credentials and inferred traits are excluded. Filters are not infallible;
review/forget controls and keeping the opt-in off remain important.
Explicit consented "remember" requests about supported non-sensitive facts have
a deterministic source-quote extractor, so saving does not depend on the model
copying or capitalising a quote perfectly. This does not bypass the opt-in or
sensitivity checks. Expired details are removed on access; there is no separate
background retention service.

The account owner can list, forget, and share individual details. Sharing is
private to the account and can be revoked. Later turns only retrieve shared
details while both conversation memory and saved details are enabled. Earlier
messages that mentioned those details remain in their own chats. Clearing local
history starts new conversation IDs and leaves historical server checkpoints in
storage.

## Voice and cost

Groq handles transcription and ElevenLabs handles synthesis. Each character can
use a configured stock voice. Text context selects conservative per-character
stability and speed settings, moderated by
estimate confidence. Positive and comforting replies get different pacing;
ordinary punctuation supplies pauses. Unsupported model controls are omitted.
No emotion is inferred from vocal tone, no cloned voices or new providers are
introduced, and audio failures still preserve text. Style exaggeration stays at
zero to avoid adding its documented latency. Playback speed is still user-controlled.

Use `pytest` for deterministic checks, including 143 synthetic multi-turn scenarios
across the nine characters, and `python -m eval.run --live` (optionally
`--suite scenarios`) for a synthetic live sample. The runner reports requests, token usage, latency and
distinct same-input replies, without an extra paid judging pass. Quantitative
safety recall and clinical or human-quality validation are not implied.
