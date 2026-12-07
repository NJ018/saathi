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
Indirect crisis signals route to the same fixed safety response. No metadata or
model reasoning is exposed to the frontend. The independent understanding and
judge passes are no longer on the normal route.

The local reviewer checks explicit dependency/identity/diagnosis violations,
stock phrases, repetition, excessive questions, unrequested lists/length and
advice during explicit venting. A rejected or malformed result receives a bounded
retry (one by default), then a localized persona fallback. These pattern checks
are deliberately conservative guardrails, not a complete semantic safety model.
The main model must still follow the safety instructions; the live evaluation
and human review remain necessary.

Each role has its own maintainable prompt with English, Hindi and Hinglish
examples for the same difficult-day input, positive news, venting and other
contexts. Examples illustrate tone; they are not canned runtime replies. The
model sees bounded recent messages, recent openings to avoid repeating, current
local time, explicit venting/advice requests, and consented relevant details.

## Consent and retention

Existing conversation history remains compatible. Memory-off turns now use an
uncheckpointed graph and do not write a transcript or emotional assessment.
Usage logs retain only the existing user/persona, character count, time and crisis
flag. The normal model input is capped by message count and character budget.
The active checkpoint's message list is also bounded, but historical checkpoint
snapshots are not a deletion mechanism and can retain earlier conversations.

Cross-conversation saved details require a separate explicit opt-in, default
off, plus conversation memory enabled. Only small exact quotes from the latest
user message can become preference/goal/event records. They are scoped by user
and persona, deduplicated, capped, expire by default after 90 days, and receive
additional sensitive-content filtering. Emotion labels, diagnoses, trauma,
credentials and inferred traits are excluded. Filters are not infallible;
review/forget controls and keeping the opt-in off remain important.
Explicit consented "remember" requests about supported non-sensitive facts have
a deterministic source-quote extractor, so saving does not depend on the model
copying or capitalising a quote perfectly. This does not bypass the opt-in or
sensitivity checks. Expired details are removed on access; there is no separate
background retention service.

The frontend can list and forget one/all details for each companion. Disabling
consent prevents retrieval and saving without silently deleting existing records.
Clearing local chat history starts new conversation IDs but does not erase
historical server checkpoints; the UI explains this. This prototype retains the
existing UUID-based user scope, not an authenticated account system. It must gain
real authentication and enforce ownership before shared/public deployment.

## Voice and cost

Keep Groq transcription and the existing ElevenLabs stock voice. Text context
selects conservative per-persona stability and speed settings, moderated by
estimate confidence. Positive and comforting replies get different pacing;
ordinary punctuation supplies pauses. Unsupported model controls are omitted.
No emotion is inferred from vocal tone, no cloned voices or new providers are
introduced, and audio failures still preserve text. Style exaggeration stays at
zero to avoid adding its documented latency. Playback speed is still user-controlled.

Use `pytest` for deterministic checks and `python -m eval.run --live` for a small
synthetic live sample. The runner reports requests, token usage, latency and
distinct same-input replies, without an extra paid judging pass. Quantitative
safety recall and clinical or human-quality validation are not implied.
