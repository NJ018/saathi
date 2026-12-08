# Architectural and product decisions

These records summarize implementation decisions and approved product direction. Deferred features are identified explicitly.

| Date | Decision | Rationale and constraints |
| --- | --- | --- |
| 2026-12-07 | Use Supabase for email OTP and a Saathi-owned cookie session. | Identity and app data are tied through the verified account ID. The browser sends cookies and a consistency hint. The server enforces Origin on writes and stores only the hash of the Saathi session token. Preserve this boundary in new endpoints. |
| 2026-12-07 | Use one structured model request for normal understanding and reply generation, with local review. | A single turn handles emotion/context and drafting, and deterministic review bounds retries. Local crisis routing, localized fixed replies, and text fallback remain part of the normal entry point. Route voice turns through this same pipeline. |
| 2026-12-07 | Keep recent conversation context distinct from saved details. | Chat context can be temporary or checkpointed. Longer-lived details require a second opt-in and start private to one companion. Sharing changes future retrieval within one account. Keep the UI explicit about the different deletion and retention scopes. |
| 2026-12-07 to 2026-12-08 | Retain legacy persona aliases and history keys while opening individual chats directly. | Existing saved chats, checkpoints, and saved details remain accessible under the equivalent default character. New characters receive separate keys. Chat authorization enforces adult eligibility server-side while the browser chooses which eligible partner to display. |
| 2026-12-08 | Build the signed-in workspace around a small History API router and a shared layout. | Chats stays the default. Desktop and mobile share screen IDs, navigation, and account state. Keep API, voice, companion, and appearance logic shared across screens. |
| 2026-12-08 | Make Voice Lounge a voice-note surface over the existing chat model. | Both screens can reuse transcription, profile preferences, response synthesis, and thread history. Recording, processing, and speaking describe discrete operations. Any real-time transport remains a separate design. |
| 2026-12-08 | Keep product previews honest and isolate their state. | Scripted Ludo, scripted group replies, sample Mood Insights data, and Relax Together demos define layouts with no new service. Keep sample data labelled, and separate game rules, group generation, and activity timing from presentation as those systems are built. |
| 2026-12-08 | Keep Diary content on the browser and require an intentional sharing action. | The current discussion shortcut opens an individual chat without transferring entry content. Any future remote storage or explicit sharing needs an approved privacy and retention model. |
| 2026-12-08 | Keep visible chat history in the browser for now. | Revisit cloud history and cross-device sync as the user base grows. Server checkpoints for companion context and consented saved details follow their existing storage rules. A later rollout should preserve existing browser histories and honor the conversation history preference. |

See [architecture](ARCHITECTURE.md), [database](DATABASE.md), and [changelog](CHANGELOG.md) for the current contracts and source timeline.
