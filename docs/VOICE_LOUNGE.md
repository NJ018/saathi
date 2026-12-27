# Voice Lounge: continuous conversation and nine companion voices

Status: **Deferred to a future JoySide AI release (26 December 2026).** The project owner left Voice Lounge out of the first public release, so Phases B to G are not being built. The existing voice-note screen is kept, switched off, and ElevenLabs speech is off for the release ([how](#deferred-26-december-2026)). The Phase A proposal below is kept for that release; nothing in it is implemented. Phase A itself changed no application code, configuration, database or ElevenLabs account. Written and deferred on `feature/voice-lounge` from `main` at `8837c5f`, and merged into `main` through [pull request #5](https://github.com/NJ018/saathi/pull/5) as `f8daeae`; the branch has since been deleted.

Evidence labels used below:

- **Source-reviewed**: read in this repository's code.
- **Docs**: read on the provider's official pages on 2026-12-26.
- **Catalogue**: returned by read-only ElevenLabs API calls on 2026-12-26.
- **Assumed**: a judgement or estimate, not checked.

No audio was played or assessed. Nothing here claims a voice sounds natural, matches an age, or handles Hindi or Hinglish well. Those need a human listening test.

## Findings that shape the plan

1. **The configured ElevenLabs account is on the Free plan** (catalogue: `GET /v1/user/subscription`). ElevenLabs says "Voice Library voices cannot be used through the API on Free" (docs: [pricing](https://elevenlabs.io/pricing/api), [Voice Library](https://elevenlabs.io/docs/eleven-creative/voices/voice-library)). No Indian-accented library voice can be used from JoySide AI until the account is on a paid plan. The stock voices (21 in the account, all American, British or Australian) do work on Free.
2. **The Free plan does not allow commercial use.** The billing page says Free-plan output may be used "non-commercially with attribution"; paid plans include commercial rights (docs: [billing](https://elevenlabs.io/docs/overview/administration/billing)).
3. **No companion has its own voice today** (source-reviewed). Locally, `CHARACTER_VOICE_IDS` is unset and `DEFAULT_VOICE_ID` is the stock voice "Sarah". So eight companions, male ones included, speak in the same female voice, and Kabir (`voice_by_default=False`) has none. `synthesize_reply` passes `character.voice_id`, and an empty ID becomes the default voice in `app/voice/tts.py`. That is the silent substitution the new rules forbid.
4. **Groq transcription is buffered only** (docs: [speech to text](https://console.groq.com/docs/speech-to-text)). There is no streaming or real-time transcription endpoint, so continuous conversation has to be built from short recorded utterances.
5. **Library voices are used by ID directly.** "You can use voices from the Voice Library directly without saving them to My Voices." Saving a library voice does not use a custom voice slot (docs: Voice Library, billing). So routing nine voices needs no account change, only a paid plan and configuration.

## Current architecture (source-reviewed)

| Part | Where | What it does |
| --- | --- | --- |
| Voice turn | `POST /chat/voice` in [chat.py](../backend/app/api/chat.py) | Multipart upload, at most 10 MiB (`MAX_AUDIO_BYTES`). Reserves `VOICE_NOTES`, transcribes, runs `complete_turn` (the same checked pipeline as text) and optionally speaks the reply. The turn guard `exclusive_turn(thread_id)` holds before transcription. |
| Transcription | [stt.py](../backend/app/voice/stt.py) | Groq `audio.transcriptions.create` with `whisper-large-v3`. No `language` hint, so Whisper detects it. |
| Speech | [tts.py](../backend/app/voice/tts.py) | ElevenLabs `text_to_speech.convert`, `eleven_multilingual_v2`, `mp3_44100_128`. Buffers the whole MP3 and returns it as base64 `audio_b64` in the JSON reply. Speed and style are sent only to `multilingual_v2`. |
| Delivery | [delivery.py](../backend/app/voice/delivery.py) | Per-companion base stability and speed, nudged by detected emotion. `spoken_text` strips emoji. |
| When to speak | [voice_decision.py](../backend/app/graph/nodes/voice_decision.py) | Always when asked. Otherwise a comfort reply of 8–80 words with a 35% chance. Never for crisis replies. Replayed turns return text only. |
| Voice choices | `Character.lounge_voices` in [registry.py](../backend/app/personas/registry.py) | `companion`, `default` (shared JoySide AI voice) or neither. A choice not offered becomes `text`. Clients send only this enum, never an ID. |
| Budget | [usage.py](../backend/app/services/usage.py) | `VOICE_NOTES` 50 per account and 500 overall a day. `TTS_CHARACTERS` 5,000 and 50,000. A spent speech budget returns text. Rate limit `12/minute` on the voice route. Cost settings for both are 0. |
| Lounge UI | [VoiceLounge.jsx](../frontend/src/components/VoiceLounge.jsx), [useVoiceCapture.js](../frontend/src/lib/useVoiceCapture.js) | Manual record, stop and send. One `MediaRecorder` blob per note, no audio constraints. The waveform is decorative. The header says real-time calling is planned. |
| Shared send path | `run()` in [App.jsx](../frontend/src/App.jsx), `sendVoice` in [client.js](../frontend/src/api/client.js) | Keeps `turnId`, `status`, `failure` and an `AbortSignal`. Used by Chats and the lounge. |
| Preferences | `saathi_preferences.loungeVoice` in [state.js](../frontend/src/lib/state.js) | `companion`, `default` or `text`. A browser storage contract, kept as is. |
| Dark theme | [appearance.css](../frontend/src/appearance.css) | Lounge dark styles live here, under `:root[data-theme="dark"]`. |

Tests that pin today's voice routing: `test_voice_lounge_reuses_configured_voices_and_supports_text_replies` in [test_integration.py](../backend/tests/test_integration.py) asserts that Meera, with no ID of her own, offers `["companion"]` and speaks in the default voice. Phase B changes that on purpose (see below), so this test's expectation changes. That is a deliberate behaviour change, not a loosened test, and it needs approval with Phase B.

## Provider capabilities

| Capability | Groq | ElevenLabs | Use in JoySide AI |
| --- | --- | --- | --- |
| Buffered speech to text | Yes: `whisper-large-v3` ($0.111/h, 10.3% WER, translation) and `whisper-large-v3-turbo` ($0.04/h, 12% WER, no translation). Minimum billed length 10 s. Files up to 25 MB on the free tier and 100 MB on the developer tier. Optional `language` (ISO-639-1) "will improve accuracy and latency". | Has its own STT, not used | Keep Groq (already integrated and budgeted) |
| Streaming speech to text | No endpoint documented | Realtime STT exists | Not proposed. Another real-time provider needs separate approval. |
| Streaming LLM | Chat completions can stream (not rechecked today) | n/a | Not used: replies must be complete and checked before anyone sees or hears them |
| Speech, whole file | n/a | `POST /v1/text-to-speech/{voice_id}` | In use |
| Speech, streamed audio | n/a | `POST …/{voice_id}/stream` returns audio as it is generated | Optional later (Phase D). The text is already checked; only the audio streams. |
| Speech from streamed text | n/a | WebSocket `…/stream-input` for text "streamed or generated in chunks" | Not proposed: it exists for unchecked partial text, which JoySide AI does not send |
| Full duplex | No | Not offered by the endpoints above; ElevenLabs' agents platform was not reviewed | Not proposed: JoySide AI's checked pipeline must stay in the middle |

ElevenLabs models (docs: [models](https://elevenlabs.io/docs/overview/models); catalogue: `GET /v1/models`):

| Model | Hindi | Credits per character (API) | Latency stated | Characters per request | Notes |
| --- | --- | --- | --- | --- | --- |
| `eleven_multilingual_v2` (current) | yes | 1.0 | not stated, "higher latency" than Flash | 10,000 | Supports speed and style. `language_code` is not supported. |
| `eleven_flash_v2_5` | yes | 0.5 | ~100 ms median, excluding network | 40,000 | `/v1/models` reports no style or speaker boost. Number normalisation off by default, per the models page. |
| `eleven_v4_turbo` | yes (list says "including") | 0.5 | ~100 ms | 100,000 (catalogue) | New. The shortlisted voices are verified on v2 and Flash v2.5. |
| `eleven_turbo_v2_5` | yes | 0.5 | — | 40,000 | Deprecated in favour of Flash v2.5 |

Price per 1,000 characters is the same on every paid plan: $0.08 for v4, v3 and Multilingual v2, and $0.04 for v4 Turbo, v3 Conversational and Flash or Turbo (docs: pricing). Concurrency for Free, Starter and Creator is 2, 3 and 5 requests on Multilingual v2, and 4, 6 and 10 on Flash. These figures come from a summary of the models page, not quoted text.

Groq rate limits for Whisper are unclear. The [rate-limits page](https://console.groq.com/docs/rate-limits) lists 10 requests a minute, 100 a day, 1,800 audio seconds an hour and 7,200 a day for both Whisper models, without a clear plan label in the text read. The [models page](https://console.groq.com/docs/models) lists 300 and 400 requests a minute for the developer plan. At 100 requests a day the whole app would get about 100 utterances. Check the account's limits page before setting lounge budgets. **Unverified for this account.**

## Recommended architecture

### Transport: browser turn-taking over the existing voice route

Keep HTTP and `POST /chat/voice`. The browser listens, detects the end of each utterance, uploads it as one voice turn, plays the checked reply, then listens again. This is half duplex: one side speaks at a time.

Why this over a WebSocket:

- Groq transcribes only whole files, so a socket would still buffer each utterance.
- The turn contract (client `turn_id`, retries reusing it, one turn per thread, replay) already works over HTTP and stays unchanged.
- Cookie auth, account scoping, the Origin check on writes, budget reservation and the checker all apply as they do now.
- No new dependency, provider or socket infrastructure.

Proposed small additions to `/chat/voice`, all optional form fields that change nothing for existing clients:

- `continuous=true` makes the reply always spoken when the companion has its own voice, instead of the 35% comfort rule. Crisis replies still get no audio.
- `audio_format=wav` lets the server name the upload correctly. Groq accepts `wav`, and its docs recommend it for lower latency.

### Hearing the end of an utterance (VAD)

No library. A Web Audio `AudioWorklet` reads microphone samples, keeps a short ring buffer and measures energy:

- `getUserMedia` with `echoCancellation`, `noiseSuppression` and `autoGainControl` on.
- Calibrate a noise floor in the first ~500 ms. Speech starts after ~150 ms above floor × 3.
- Keep ~300 ms of audio before speech starts, so first syllables aren't cut.
- The utterance ends after ~800 ms below the threshold. Tunable 500–1,500 ms. A "slower pauses" setting helps people who think mid-sentence.
- Discard anything under ~400 ms. Cut at 30 s and send what was heard.
- Encode 16 kHz mono 16-bit WAV in the browser: about 32 KB a second, so 30 s is about 1 MB, far under the 10 MiB limit.
- Fallback: if `AudioWorklet` is missing, the lounge offers today's manual record button.

All thresholds are **assumed** starting points to tune by hand on real devices.

### Interrupting and cancelling

- **While the companion speaks:** a large "Interrupt" button (and Space) stops playback at once and starts listening. Optional barge-in raises the speech threshold during playback and stops audio after ~300 ms of sustained speech. Echo cancellation should keep the companion's own voice from triggering it, but that is **unverified** on real speakers and phones.
- **While JoySide AI is thinking:** cancelling aborts the browser request (`AbortController`; `sendVoice` already takes a signal). The server cannot recall provider calls. It finishes the turn, stores the reply in the conversation and spends the budget. The lounge marks that reply "skipped" and does not play it.
- **The next utterance after a cancel** can meet `409 turn_in_progress` until the server finishes. The lounge waits for `Retry-After` and retries with the same `turn_id`, which the turn contract already allows. It never starts a second turn on the thread.
- Leaving the lounge, ending the call, muting, or the tab going to the background stops the microphone and playback, and drops timers.

### Expected delay per exchange (assumed, to be measured in Phase G)

End-of-speech wait ~0.8 s, upload ~0.2 s, transcription ~0.3–0.6 s, checked reply ~1–3 s (more if the checker sends a draft back), whole-file speech ~1–2 s on Multilingual v2 or ~0.5 s on Flash. Total about 3–6 s. Streaming the checked reply's audio (Phase D, optional) could cut the speech part to the time to first audio.

### Speech model

Keep `eleven_multilingual_v2` for Phase B so routing is the only change. Compare it with `eleven_flash_v2_5` in the Phase G samples. Flash halves the cost and delay. JoySide AI sends speed and style only to Multilingual v2 (a test pins this) because support elsewhere wasn't verified, so emotion-based pacing would stop on Flash until that is checked. Flash can also take `language_code`, which Multilingual v2 doesn't support, and that may help Hindi replies.

## Voice routing and missing voices (Phase B)

- Each companion speaks only in the voice configured for it in `CHARACTER_VOICE_IDS`. The server picks the ID from the persona; clients still send only `companion`, `default` or `text`.
- **No silent fallback.** A companion without its own voice gets no audio in Chats or the lounge. The reply carries `voice_unavailable: true` (new optional response field), and the lounge shows "{name}'s voice isn't set up yet" with text replies. The shared JoySide AI voice stays available only as an explicit lounge choice, labelled as not the companion's own voice.
- Startup check, with no network: log a warning naming companion keys (never IDs) when two companions share an ID, or when a companion's ID equals `DEFAULT_VOICE_ID`.
- An optional script `backend/scripts/check_voices.py` can confirm with read-only `GET /v1/voices/{id}` calls that each configured voice exists and is usable. It never runs in tests or at startup.
- Relax narration keeps its narrator voice and its own companion rules, unchanged.
- Partner companions (Aditya, Kiara) keep the adult-only eligibility that the lounge already reuses.

## Security and privacy

- Same session cookie, account scoping and Origin check on writes as every chat turn. No new endpoints are needed for Phases B–E.
- ElevenLabs and Groq keys stay on the server. Voice IDs never reach the browser (an existing test checks `/personas`).
- Microphone audio goes only to Groq for transcription and is never sent to ElevenLabs. ElevenLabs receives only the checked reply text.
- Recordings are not stored. The server reads the upload into memory and discards it. The browser keeps only the current utterance in memory and drops it after the turn.
- No transcripts, replies, audio or voice IDs in logs, as now.
- The lounge states it plainly before the microphone starts: "What you say is sent to Groq to be written down. Replies are spoken by ElevenLabs. Recordings aren't saved."
- Crisis: when a reply is marked crisis, the lounge stops listening, shows the support text and waits for the user to choose to continue.
- No dependency-encouraging design: no streaks, no "don't go" prompts, no auto-reconnect. The call ends after 2 minutes without speech. After 20 minutes it pauses and asks whether to continue.

## Budgets and costs

| Item | Cost | Source |
| --- | --- | --- |
| Transcribing one utterance (10 s minimum billed) | ~$0.00031 on `whisper-large-v3`, ~$0.00011 on turbo | Docs |
| Speaking a 250-character reply | $0.02 on Multilingual v2 (250 credits), $0.01 on Flash (125 credits) | Docs, catalogue |
| Free plan | 10,000 credits a month, library voices unusable through the API, no commercial use | Docs, catalogue |
| Starter plan, $6 a month | 75,000 v2 or 150,000 Flash characters a month | Docs (figures matched to plans by order on the page) |

New self-serve plans don't bill overage automatically (usage-based billing is a legacy feature). When credits run out, ElevenLabs refuses and JoySide AI already falls back to text. The real risk is voices failing mid-month, not a surprise bill.

Proposed defaults, set in the local `.env` (needs approval) rather than code:

- `USAGE_GLOBAL_DAILY_TTS_CHARACTERS` about the plan's monthly characters ÷ 30. On Starter with Flash that is ~5,000, and ~2,500 on v2. Per account, 2,500.
- `USAGE_DAILY_VOICE_NOTES` 120 and global 1,000, only after the Groq limits are confirmed. Each lounge utterance is one voice note.
- `RATE_LIMIT_VOICE` 20/minute. A lively conversation can pass 12 utterances a minute.
- `COST_ELEVENLABS_PER_THOUSAND_CHARACTERS` 0.04 or 0.08 to match the model, and `COST_GROQ_PER_VOICE_NOTE` 0.0003, so usage reports show real money.

## Frontend design (Phase F)

- A call screen built from the existing lounge layout. The companion's portrait sits in the centre, with a ring that follows the real microphone level when listening and the playback level when speaking. The decorative waveform goes.
- A state chip for Listening, Thinking, Speaking or Paused, announced through an `aria-live` region.
- Three large controls: mute microphone, interrupt or hold-to-talk, end call. Space interrupts or talks; Esc ends.
- Captions: the user's transcribed words, then the companion's reply, as one running transcript. The existing History panel is kept.
- A settings sheet for hands-free or hold-to-talk mode, pause length, speed, volume and voice choice, using the existing preference keys plus new ones with safe defaults.
- Warm palette, serif headings, the realistic portraits, light and dark themes through `data-theme`, and `prefers-reduced-motion`. The ring stops moving and the state chip carries the meaning.
- Labelled "Preview" until Phase G passes.

## Test plan

Backend (offline, no network or credentials):

- Each of the nine companions routes to its own configured ID. A missing ID gives no audio, `voice_unavailable`, and no call to `synthesize`. Two companions with one ID log a warning.
- `continuous` always speaks a non-crisis reply and never a crisis one. Replays never synthesise again.
- Budget is reserved before transcription and speech, and released on failure. Rate limits and Partner eligibility still apply.
- No transcript or reply text in logs (`caplog`).

Frontend (`node --test`, no browser audio):

- A pure VAD state machine fed synthetic energy frames: start, pre-roll, end of speech, too short, 30 s cut.
- A byte-exact WAV encoder test.
- A lounge engine reducer: listening, thinking, speaking, interrupt, cancel, `409` with `Retry-After`, error, end. Pauses through `vary`, not `Math.random`.
- Screen tests with a fake media stream for permissions, mute, end and crisis.

Phase G, live and only after a cost approval: 27 short speech samples, one per shortlisted voice, plus delay measurements, then a manual test on a laptop and a phone. Estimate for 27 samples of ~180 characters: about 4,900 characters, $0.39 on Multilingual v2 or $0.19 on Flash. This needs a paid plan for the library voices. The preview links below cost nothing and can be heard first.

## Schema, API and dependency changes

- Database: none. No migration.
- API: two optional form fields on `/chat/voice` (`continuous`, `audio_format`) and one optional response field (`voice_unavailable`). Existing clients are unaffected.
- Dependencies: none, frontend or backend. `AudioWorklet`, Web Audio and `MediaRecorder` are browser built-ins.
- Configuration: `CHARACTER_VOICE_IDS` filled with nine IDs, and possibly `TTS_MODEL` and the budget keys above. All need approval, and the `.env` is not touched until then.

## Voice shortlist

Searched on 2026-12-26 with read-only calls:

- `/v1/user/subscription`, `/v1/models`, `/v2/voices` and `/v1/voices/{id}` for the account.
- 80 requests to `/v1/shared-voices`, giving 3,154 unique library voices. Filters were Hindi language, Indian accent, `en-IN` and `hi-IN` locales, gender, age and the conversational use case, plus searches such as "hinglish", "mother", "father", "didi" and "mentor".

Rules applied from metadata:

- Gender matches. Accent is `indian`, or `standard` with Hindi as the language. Regional accent labels are left out.
- Standard rate only (`rate` 1.0, no `fiat_rate`). Notice period of at least 180 days. Not in the famous category.
- No character, cartoon, advertising, news, sales, banking, collections or hiring voices. No descriptions in the wrong gender.

Ranking used the use case, the descriptive label, words in the description, verified Hindi and English, and usage as a rough popularity signal. I then read every description and chose by hand.

What every voice below has in common (catalogue):

- Standard rate 1.0x with no custom rate, so 1 credit per character on v2 and 0.5 on Flash.
- 730-day notice period and live moderation off.
- `free_users_allowed` true, which still doesn't allow API use on the Free plan.
- Category `professional` or `high_quality`, and not yet added to the account.

Commercial terms for library voices are in the [Voice Library Addendum](https://elevenlabs.io/vla), which was **not read**. Read it before choosing.

What the fields mean:

- Gender, age, accent and use case are the owner's labels.
- "Verified" lists the languages ElevenLabs marks as verified for that voice on `multilingual_v2` or `flash_v2_5`.
- The descriptions are the owners' marketing text.
- Whether a voice really sounds like its labels is **assumed** until someone listens.

### Recommended voices

| Companion | Voice | Voice ID | Labels | Verified | Usage, 1 year | Why |
| --- | --- | --- | --- | --- | --- | --- |
| Aarav | Shaan – Friendly and Grounded | `nIHefZ8GOsC19mjvAhSN` | male, young, Hindi standard; conversational, upbeat | Hindi | 30.8M chars | Upbeat, conversational, written for "AI companions" and "a trusted friend". Doesn't state "playful"; English unverified. |
| Meera | Pari M – Relatable Hindi Friend | `06llJPvI62CjqSWOX9Gp` | female, young, Hindi standard; conversational, casual | Hindi, Indian English | 71.1M | "Warm, natural", "catching up with a close friend", not labelled cute. |
| Arjun | Dhananjay – Conversational Guy Next Door | `mnlHLlgagNmPlvf52KvT` | male, middle-aged, Indian; conversational, confident | Indian English, Hindi | 0.86M | "Talks like the elder brother who checks on you… still gives the soundest advice". New (Nov 2026) and lightly used. |
| Ananya | Anjali – Warm, Cheerful and Clear | `gHu9GtaHOXcSqFTK06ux` | female, young, Hindi standard; conversational, soft | Hindi | 879.9M | Soft, "friendly and reassuring", very widely used. Generic description; English unverified. |
| Papa | Pavan M – Deep, Warm & Polished | `YF9AGFDPufHhRAGK3RJN` | male, middle-aged, Indian; narration, deep | Indian English, Hindi | 10.3M | Deep, "calm, gravitas-filled". Built for corporate narration, so it may sound formal. |
| Maa | Kahani – Deep, Calm and Serious | `ZthnDvLLxYzM9qeFVSJe` | female, old, Hindi standard; conversational, calm | Hindi | 349.7M | "Feels like a comforting mother's conversation—gentle, steady". The "old" label may sound older than 45–58. |
| Kabir | Raghav – Calm, Confident and Engaging | `4BoDaQ6aygOP6fpsUmJe` | male, middle-aged, Hindi standard; narration, pleasant | Hindi (English marked "scottish", odd) | 418.5M | "Steady and composed… calm authority with warmth". Nothing in it implies a licensed professional. |
| Aditya | Raqib – Warm, Relaxed and Approachable | `UZZqzIlYlY2k9e2jbpM0` | male, young, Hindi standard; conversational, calm | Hindi | 10.6M | "Chill… warm, grounded, and friendly". The owner markets it for "virtual boyfriends"; JoySide AI's prompts, not the voice, set the relationship. |
| Kiara | Aisha – Affectionate and Warm | `mg9npuuaf8WJphS6E0Rt` | female, young, Hindi standard; conversational, pleasant | Hindi (English "other") | 1,406.1M | "Friendly, empathetic… warm and relatable". The most used voice in the search. |

### Alternatives

| Companion | Voice | Voice ID | Labels | Verified | Usage, 1 year | Note |
| --- | --- | --- | --- | --- | --- | --- |
| Aarav | Nishant M – Playful, Relatable & Funny | `libO4zik1vSTqRw18D3i` | male, young, Hindi; conversational, casual | Hindi | 13.0M | "Playful… happy-go-lucky", Punjabi/Delhi-style accent. Made for comedy reels. |
| Aarav | Raunak M – Viral & Relatable Reel Voice | `oHxj8sUpVpscBK7Mmroq` | male, young, Hindi; social media, excited | Hindi, Indian English | 481.8M | Energetic Hinglish. Delivery built for social-media hooks. |
| Meera | Sia – Causal Bold & Friendly | `ryIIztHPLYSJ74ueXxnO` | female, young, Hindi; conversational, casual | Hindi, Indian English | 41.0M | "Natural, reassuring, and warm". |
| Meera | Vanishree – Best Casual Indian English | `EQajdcMa8fccc3KCqwGO` | female, young, Indian; conversational, casual | Indian English, Hindi ("other") | 21.6M | English-first, casual. |
| Arjun | Hemang – Real Conversational Tone | `alWugLlPyj1LlYQixkjj` | male, middle-aged, Hindi; conversational, pleasant | Hindi, Indian English | 3.6M | "Natural, grounded". |
| Arjun | Luv – Calm, Thoughtful and Composed | `CX1mcqJxcZzy2AsgaBjn` | male, young, Hindi; conversational, pleasant | Hindi, Indian English (v2 only) | 11.6M | "Straight-talking best friend—always supportive". |
| Ananya | Avani – Soft and Emotional | `WTnybLRChAQj0OBHYZg4` | female, young, Indian; conversational, pleasant | Indian English | 155.7M | "Gentle, supportive". Hindi unverified. |
| Ananya | Sreeja – Natural, Calm and Conversational | `6ZZR4JY6rOriLSDtV54M` | female, young, Indian; conversational, relaxed | Indian English | 17.6M | "Warm, clear… calm, and confident". |
| Papa | Aaditya – Calm and Conversational | `DQuoFsZ3oda1diTerwpq` | male, middle-aged, Hindi; narration, deep | Hindi, Indian English (v2 only) | 161.6M | "Deep baritone", but the description also says "energetic delivery". |
| Papa | Dr. Eddyee Siingh – Warm & Mature | `bbGyqGAEIg7zLT7U2n9A` | male, old, Indian; conversational, mature | Indian English | 0.81M | "Around 50 years old… a wise mentor sharing hard-won lessons over chai". Lightly used, Hindi unverified. |
| Maa | Alisha – Soft and Engaging | `ftDdhfYtmfGP0tFlBYA1` | female, middle-aged, Indian; conversational, gentle | Indian English | 904.3M | Age label fits 45–58. "Calm and gentle". Hindi unverified. |
| Maa | Mitali – Mature Guided Meditation | `WLs4LcthFJX99VR7zzxG` | female, middle-aged, Hindi; conversational, calm | Hindi | 1.5M | "Mature… warm, experienced presence". Meditation pacing may be slow. |
| Kabir | Prashant – Warm, Clear Hindi Explainer | `j7yQHuKNC1hdt1LBPAks` | male, middle-aged, Hindi; educational, calm | Hindi, Indian English (Flash only) | 50.5M | "Never rushed". |
| Kabir | Roshan – Calm & Reflective Guide | `7wJ9POvo6gsDHs2Omld1` | male, middle-aged, Indian; conversational, calm | Indian English | 0.41M | "Gentle and thoughtful without sounding slow". Shared on 15 Dec 2026, barely used. |
| Aditya | Karan – Casual and Inviting | `T8lgQl6x5PSdhmmWx42m` | male, young, Indian; conversational, calm | Indian English, Hindi | 22.3M | Both languages verified. Description is one line. |
| Aditya | Siddhu – Conversational Friend | `iLrek0aeAREetkK9NhwJ` | male, young, Indian; conversational, pleasant | Indian English, Hindi (Punjabi accent, v2) | 158.3M | "Approachable, conversational". |
| Kiara | Simran – Bright, Expressive and Friendly | `TRnaQb7q41oL7sV0w6Bu` | female, young, Hindi; conversational, casual | Hindi | 302.1M | "Full of playful energy". "Bubbly, fast-paced" may sound young. |
| Kiara | Monika Sogam – Natural Conversations | `EaBs7G1VibMrNAuz2Na7` | female, young, Indian; conversational, casual | Indian English, Hindi (regional labels) | 781.4M | Recorded for conversation. |

Left out on purpose:

- "Anika – Natural and Relaxed" is labelled male but described as "her".
- Voices named or described as a "girlfriend" or "intimate" were kept off the sibling and parent lists.
- "Satya" was dropped: its description sells voices "users want to come back to every single day".
- "Kahani G" is a banking agent voice.
- The account already holds one saved library voice, "Tara – Viral Social Media Voice" (`8qPG2eSETnKl5ezq52Js`, social media, upbeat). It isn't shortlisted, and it can't be used through the API on Free either.

### Free-plan fallback (stock voices, usable now)

Nine distinct stock voices, if the account stays on Free. None has an Indian accent. ElevenLabs marks Hindi verified on Multilingual v2 for Liam, Chris, Sarah, Brian, Alice and Jessica, and not for the others. Free-plan output is non-commercial only.

| Companion | Voice | Voice ID | Labels |
| --- | --- | --- | --- |
| Aarav | Liam – Energetic, Social Media Creator | `TX3LPaxmHKxFdv7VOQHJ` | male, young, American |
| Meera | Laura – Enthusiast, Quirky Attitude | `FGY2WhTYpPnrIDTdsKH5` | female, young, American |
| Arjun | Chris – Charming, Down-to-Earth | `iP95p4xoKVk53GoZ742B` | male, middle-aged, American |
| Ananya | Sarah – Mature, Reassuring, Confident (today's default) | `EXAVITQu4vr4xnSDxMaL` | female, young, American |
| Papa | Brian – Deep, Resonant and Comforting | `nPczCjzI2devNBz1zQrb` | male, middle-aged, American |
| Maa | Alice – Clear, Engaging Educator | `Xb7hH8MSUJpSbSDYk0k2` | female, middle-aged, British |
| Kabir | Eric – Smooth, Trustworthy | `cjVigY5qzO86Huf0OWal` | male, middle-aged, American ("a man in his 40s") |
| Aditya | Will – Relaxed Optimist | `bIHbv24MWmeRgasZH58o` | male, young, American |
| Kiara | Jessica – Playful, Bright, Warm | `cgSgspJ2msm6clMCkdW9` | female, young, American |

### Preview links

From the catalogue response. These are ElevenLabs' own sample recordings and cost nothing to play. Links on `api.us.elevenlabs.io` carry a signed payload and may expire; the voice IDs don't.

- Shaan: https://api.us.elevenlabs.io/v1/voices/nIHefZ8GOsC19mjvAhSN/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJjdXN0b20iLCJ3b3Jrc3BhY2VfaWQiOiJlZDliMDVlNjMyNGM0NTc2ODU0OTAzNTJlOWExZWM5MCIsImZpbGVuYW1lIjoieFhzZHBzWVJtOXFwdTRUZDY3OHoubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Nishant M: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/libO4zik1vSTqRw18D3i/lle5jU2sH5pUT07vvX5A.mp3
- Raunak M: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/oHxj8sUpVpscBK7Mmroq/XlZdQ1oksQEuP2i9a3AI.mp3
- Pari M: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/06llJPvI62CjqSWOX9Gp/zy59av4KYngucKsi2ZP4.mp3
- Sia: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/ryIIztHPLYSJ74ueXxnO/7pW5vmkH1kkg8UYqEQTr.mp3
- Vanishree: https://storage.googleapis.com/eleven-public-prod/database/workspace/026ffec484024f718be26b0c5c47c97d/voices/EQajdcMa8fccc3KCqwGO/HvXsRFfiqKRma9QXresv.mp3
- Dhananjay: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/mnlHLlgagNmPlvf52KvT/fQSKuLOD8RPCWsWVBrBM.mp3
- Hemang: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/alWugLlPyj1LlYQixkjj/dFvlo9PO2lR7rl0l1ojM.mp3
- Luv: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/CX1mcqJxcZzy2AsgaBjn/HMFc8Q1X9SGubLpPx600.mp3
- Anjali: https://storage.googleapis.com/eleven-public-prod/database/workspace/514d94e9241c48e8b7905375729c436f/voices/gHu9GtaHOXcSqFTK06ux/acLJQxwVPD37wrQOdS84.mp3
- Avani: https://api.us.elevenlabs.io/v1/voices/WTnybLRChAQj0OBHYZg4/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJjdXN0b20iLCJ3b3Jrc3BhY2VfaWQiOiJlZDliMDVlNjMyNGM0NTc2ODU0OTAzNTJlOWExZWM5MCIsImZpbGVuYW1lIjoicThGQWljdFJrS2hGVHlKU2ZFZ3QubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Sreeja: https://storage.googleapis.com/eleven-public-prod/database/user/user_0101kdzfzqcxetp9pxenej5b7tz3/voices/6ZZR4JY6rOriLSDtV54M/iGW2SvYfUukqAE02MADe.mp3
- Pavan M: https://api.us.elevenlabs.io/v1/voices/YF9AGFDPufHhRAGK3RJN/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJjdXN0b20iLCJ3b3Jrc3BhY2VfaWQiOiJlZDliMDVlNjMyNGM0NTc2ODU0OTAzNTJlOWExZWM5MCIsImZpbGVuYW1lIjoiV3VZdVQ4RkdzY21LSUttMlk3d0IubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Aaditya: https://storage.googleapis.com/eleven-public-prod/database/workspace/514d94e9241c48e8b7905375729c436f/voices/DQuoFsZ3oda1diTerwpq/qOV2YTuIPmpXJ0W14u7a.mp3
- Dr. Eddyee Siingh: https://storage.googleapis.com/eleven-public-prod/database/workspace/fc75ec5fe5554358bb84d0ac6f604962/voices/bbGyqGAEIg7zLT7U2n9A/91627e71-54fc-453f-a6ef-602455e73b95.mp3
- Kahani: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/ZthnDvLLxYzM9qeFVSJe/kwlzFRn6VGUu8S2TUeOL.mp3
- Alisha: https://storage.googleapis.com/eleven-public-prod/database/workspace/514d94e9241c48e8b7905375729c436f/voices/ftDdhfYtmfGP0tFlBYA1/ij5PfYlZZeiriPm7LHrO.mp3
- Mitali: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/WLs4LcthFJX99VR7zzxG/r4r7i1v8GtTTnTc2AeG1.mp3
- Raghav: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/4BoDaQ6aygOP6fpsUmJe/UzdNOiqIKZGLiPtf5GE2.mp3
- Prashant: https://api.us.elevenlabs.io/v1/voices/j7yQHuKNC1hdt1LBPAks/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJjdXN0b20iLCJ3b3Jrc3BhY2VfaWQiOiIxMjg3NjY5YzRhYjE0ZTQ5YTI1NDdhN2FiZjBkZjBhNCIsImZpbGVuYW1lIjoiY2h6VlIxV3YyZ1p5NEh3b3JNa2MubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Roshan: https://storage.googleapis.com/eleven-public-prod/database/workspace/8ae07539964e40259ca11c7c564f0e1d/voices/7wJ9POvo6gsDHs2Omld1/AUQYoa5SgNSDnYZK3nDM.mp3
- Raqib: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/UZZqzIlYlY2k9e2jbpM0/b8nS5OsifXhaGZfzWhX8.mp3
- Karan: https://storage.googleapis.com/eleven-public-prod/database/workspace/514d94e9241c48e8b7905375729c436f/voices/T8lgQl6x5PSdhmmWx42m/ahMyiPVsGev4v9pwR9pE.mp3
- Siddhu: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/iLrek0aeAREetkK9NhwJ/Yc3gKgVeEmeriBavwJ6L.mp3
- Aisha: https://storage.googleapis.com/eleven-public-prod/database/workspace/ed9b05e6324c457685490352e9a1ec90/voices/mg9npuuaf8WJphS6E0Rt/nuD9eUF15Q8aXutwCAyc.mp3
- Simran: https://api.us.elevenlabs.io/v1/voices/TRnaQb7q41oL7sV0w6Bu/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJjdXN0b20iLCJ3b3Jrc3BhY2VfaWQiOiJlZDliMDVlNjMyNGM0NTc2ODU0OTAzNTJlOWExZWM5MCIsImZpbGVuYW1lIjoiRHNYSEdGcDBXMjNGRHFKZEVsYzkubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Monika Sogam: https://storage.googleapis.com/eleven-public-prod/database/workspace/514d94e9241c48e8b7905375729c436f/voices/EaBs7G1VibMrNAuz2Na7/VlDGASoR5UzQplNtB0Pe.mp3
- Liam: https://storage.googleapis.com/eleven-public-prod/premade/voices/TX3LPaxmHKxFdv7VOQHJ/63148076-6363-42db-aea8-31424308b92c.mp3
- Laura: https://api.us.elevenlabs.io/v1/voices/FGY2WhTYpPnrIDTdsKH5/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJwcmVtYWRlIiwiZmlsZW5hbWUiOiI2NzM0MTc1OS1hZDA4LTQxYTUtYmU2ZS1kZTEyZmU0NDg2MTgubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Chris: https://storage.googleapis.com/eleven-public-prod/premade/voices/iP95p4xoKVk53GoZ742B/3f4bde72-cc48-40dd-829f-57fbf906f4d7.mp3
- Sarah: https://storage.googleapis.com/eleven-public-prod/premade/voices/EXAVITQu4vr4xnSDxMaL/01a3e33c-6e99-4ee7-8543-ff2216a32186.mp3
- Brian: https://api.us.elevenlabs.io/v1/voices/nPczCjzI2devNBz1zQrb/previews/audio?payload=eyJ2b2ljZV9zb3VyY2UiOiJwcmVtYWRlIiwiZmlsZW5hbWUiOiIyZGQzZTcyYy00ZmQzLTQyZjEtOTNlYS1hYmM1ZDRlNWFhMWQubXAzIiwidGltZXN0YW1wIjoxNzk4MjIxNjAwMDAwMDAwfQ%3D%3D
- Alice: https://storage.googleapis.com/eleven-public-prod/premade/voices/Xb7hH8MSUJpSbSDYk0k2/d10f7534-11f6-41fe-a012-2de1e482d336.mp3
- Eric: https://storage.googleapis.com/eleven-public-prod/premade/voices/cjVigY5qzO86Huf0OWal/d098fda0-6456-4030-b3d8-63aa048c9070.mp3
- Will: https://storage.googleapis.com/eleven-public-prod/premade/voices/bIHbv24MWmeRgasZH58o/8caf8f3d-ad29-4980-af41-53f20c72d7a4.mp3
- Jessica: https://storage.googleapis.com/eleven-public-prod/premade/voices/cgSgspJ2msm6clMCkdW9/56a97bf8-b69b-448f-846c-c3a11683d45a.mp3

## Deferred (26 December 2026)

Three switches, all off by default, replace the plan above for now. Details, tests and limits are in the [handoff](HANDOFF.md#voice-lounge-deferred).

| Switch | Where | While off |
| --- | --- | --- |
| `VITE_VOICE_LOUNGE_ENABLED` | `frontend/.env`, read when the app is built ([features.js](../frontend/src/lib/features.js)) | No link in the desktop navigation, mobile tab bar or Settings; `/voice-lounge` and history entries open Chats. The screen's code and styles stay. |
| `VOICE_LOUNGE_ENABLED` | `backend/.env` | `lounge_voices` is empty, so a lounge note is answered in text. |
| `TTS_ENABLED` | `backend/.env` | Nothing goes to ElevenLabs: no spoken replies in Chats, automatic or requested, and no Relax narration. Voice notes are still transcribed by Groq and answered in text. |

A zero usage limit can't do this job: `usage.limits()` reads 0 as unlimited.

What each combination does, as seen in headless Chrome on 26 December against a scratch backend with stand-ins for the providers (offline mode, a placeholder ElevenLabs key and a voice for every companion):

| `VITE_VOICE_LOUNGE_ENABLED` | `TTS_ENABLED` | `VOICE_LOUNGE_ENABLED` | Behaviour |
| --- | --- | --- | --- |
| false | false | false | **The first release.** No lounge link anywhere and `/voice-lounge` opens Chats. Voice notes are transcribed and answered in text, Chats has no voice-replies button, Settings shows a caption instead of the Voice Replies switch, and Relax stories have no Listen button. No synthesis is attempted. |
| false | true | false | **Companion voice notes in Chats, a possible later update.** The lounge stays hidden. The voice-replies button and the Settings switch return, a request for a voice note is answered in the companion's own voice, and Relax offers narration. |
| false | false | true | Same as the first release: the lounge's voices need speech. |
| false | true | true | Same as the row before last; the lounge stays hidden, so its voices can't be reached from the app. |
| true | false | false | The lounge link and screen return, but its voice settings offer only text replies and its notes are answered in text. Nothing is spoken anywhere. |
| true | true | false | The lounge returns with text replies only; Chats and Relax speak. |
| true | false | true | The lounge returns with text replies only; nothing is spoken anywhere. |
| true | true | true | **The existing Voice Lounge restored**, one recorded note at a time: reply voices `companion`, `default` and `text`, and a note is answered in the companion's voice. Chats and Relax speak too. This is not the continuous conversation planned above; Phases B to G are still deferred. |

To bring the current screen back, set all three to `true`, restart the backend and rebuild or restart the frontend. Before a release does that, settle the decisions below, starting with a plan whose output may be used commercially. Phase B's routing should keep `TTS_ENABLED` as the switch for every ElevenLabs call.

The deferral was merged into `main` as `f8daeae` on 26 December, after CI passed all three jobs. `feature/voice-lounge` was then deleted, locally and on GitHub, and its worktree removed; every commit on it was already in `main`, so nothing was lost. Representative screenshots from the browser check, with synthetic data only, are kept outside the repository ([where](HANDOFF.md#voice-lounge-deferred)).

## Decisions needed before Phase B

1. Plan: move the ElevenLabs account to a paid plan (the user's decision; nothing here buys anything), or use the stock-voice fallback on Free for non-commercial testing only.
2. Voices: accept the nine recommendations, or swap in alternatives after listening to the previews.
3. Configuration: approve writing the nine IDs to the local `CHARACTER_VOICE_IDS`.
4. Behaviour: approve "no own voice means no audio" in Chats and the lounge, including the changed expectation in `test_voice_lounge_reuses_configured_voices_and_supports_text_replies`.

## Resumable manifest

| Phase | Scope | Status |
| --- | --- | --- |
| A | Audit, provider check, catalogue discovery, this proposal | Done 2026-12-26, kept for a later release |
| Deferral | Switches for the screen, its voices and all ElevenLabs speech | Approved and checked in a browser 2026-12-26; `100df70`, [pull request #5](https://github.com/NJ018/saathi/pull/5), merged as `f8daeae` after CI passed |
| B | Nine-voice routing, no silent fallback, duplicate-ID warning, optional voice check script | Deferred |
| C | Continuous engine: VAD worklet, WAV encoding, `continuous` field, auto-listen | Deferred |
| D | Interrupt, cancel, `409` retry, optional streamed reply audio | Deferred |
| E | Chats integration: own-voice rule for occasional voice replies | Deferred |
| F | Call screen, light and dark, accessibility | Deferred |
| G | Offline verification, live samples and delay measurement after a cost approval | Deferred |

Checks at the start of the work, at `8837c5f`, with no code changes:

- Backend: 3,618 passed.
- Frontend: 501 passed, and the build succeeds.
- The Chess Engine job (real Stockfish) was not run locally; it passed in CI at `8837c5f`.

After the deferral: backend 3,629 passed with the defaults and 3,629 with `TTS_ENABLED=1 VOICE_LOUNGE_ENABLED=1`; frontend 505 passed, the build succeeds, and the browser check above passed.

To resume:

- Start a new branch from `main`, which holds everything from `feature/voice-lounge` (deleted after the merge). Switch on the three settings above first.
- In a separate worktree, a `frontend/node_modules` link to the main checkout's isn't covered by `.gitignore` (`node_modules/` matches directories only), so never commit it.
- The discovery scripts and raw catalogue data were kept in a temporary scratch folder, so they may be gone. Everything decisions depend on is recorded above.
- To repeat a catalogue check, use only read-only `GET` calls with the server-side key, and never print the key.
