# Saathi: build guide

A file-by-file plan for writing the app yourself. The order is **frontend → backend → AI**. Each stage runs on its own before the next one starts:

- The frontend runs first against a fake API.
- Then the backend replaces the fake API, sending back a dummy reply.
- Then the AI replaces the dummy reply.

Each file has four parts:
- **What it does**
- **Write**: the pieces it needs
- **Hints**: names to look up, mistakes to avoid
- **Done when**: how to check it before moving on 

There's no finished code here. If you're stuck on a file, try for a while, then ask for a hint, not the answer.

---

## 0. The API contract

Agree on this before writing either side, so the frontend and backend fit together later.

```
GET  /personas
  → [ { key, label, adults_only } ]

POST /chat            (JSON)
  { user_id, persona, message, user_name, persona_name, is_adult }
  → { reply, crisis, audio_b64, transcript, ai_notice }

POST /chat/voice      (multipart form)
  audio (file) + the same fields as /chat, minus message
  → same response as /chat, with transcript filled in
```

- `audio_b64` is null unless the reply is a voice note.
- `ai_notice` is null unless it's time to remind the user they're talking to an AI.
- Errors come back as `{ detail: "..." }` with a 4xx status:
  - 403 for a non-adult picking partner
  - 404 for an unknown persona

---

# Part 1: Frontend

Goal: a full chat UI that works end to end against a fake client.

### `frontend/package.json`, `vite.config.js`, `index.html`
**What it does:** sets up the Vite + React project.

**Write:**
- Either run `npm create vite@latest` with the React template and copy the parts you need, or write the three files by hand.
- `index.html` only needs a `<div id="root">` and a module script pointing to `/src/main.jsx`.

**Done when:** `npm install && npm run dev` serves a blank page with no console errors.

### `src/main.jsx`
**What it does:** mounts `<App />` into `#root`.

**Write:** `createRoot(...).render(...)` wrapped in `StrictMode`, and import `styles.css`.

**Hints:** StrictMode runs effects twice in development. If you see two fetches, that's why.

### `src/styles.css`
**What it does:** basic layout.
 
**Write:**
- a centred picker
- a full-height chat column: header, scrolling message list, input row at the bottom
- bubbles that are left-aligned for the bot and right-aligned for you
- a different colour for crisis replies

**Hints:** a flex column with `flex: 1; overflow-y: auto` on the message list is the whole trick. Keep it plain; you can style it later.

### `src/api/client.js` (fake version first)
**What it does:** the only file that talks to the backend.

**Write:** three exported async functions: `getPersonas()`, `sendText(payload)` and `sendVoice(blob, fields)`. For now:
- `getPersonas()` returns a hard-coded array.
- `sendText()` waits about 800 ms with `setTimeout` inside a Promise, then returns a fake response that matches the contract.
- Now and then, return `audio_b64` or `ai_notice` or `crisis: true` so you can test those UI states.

**Hints:**
- Read the base URL from `import.meta.env.VITE_API_URL`.
- Write one `handle(res)` helper for the real version later. It should throw on `!res.ok` and use `detail` from the body as the error message.

**Done when:** you can call each function in the browser console and get sensible data back.

### `src/App.jsx`
**What it does:** top-level state.

**Write:**
- A user id that is created once with `crypto.randomUUID()` and kept in `localStorage`.
- A `chosen` state that is `null` or `{ persona, isAdult }`.
- If nothing is chosen, render `PersonaPicker`. Otherwise render `ChatWindow` with an `onBack` that clears the choice.

**Hints:** pass a function to `useState` so the localStorage read runs only once.

### `src/components/PersonaPicker.jsx`
**What it does:** lets the user choose who to talk to.

**Write:**
- Fetch personas in `useEffect` and render one button per persona.
- Add an "I'm 18 or older" checkbox. Persona buttons with `adults_only` stay disabled until it's ticked.
- Show the helpline line (Tele-MANAS, 14416) on this screen.
- Show an error message if the fetch fails.

**Done when:** partner is greyed out until the box is ticked, and clicking a persona opens the chat.

### `src/components/MessageBubble.jsx`
**What it does:** renders one message.

**Write:** handle three cases:
- `from === "system"`: small centred grey text.
- Has audio: an `<audio controls>` element, with the text inside a `<details>`.
- Otherwise: plain text.

Add a `crisis` class when the message is a crisis reply.

**Hints:** a base64 MP3 plays directly with `src={"data:audio/mpeg;base64," + audio}`.

### `src/components/ChatWindow.jsx`
**What it does:** the conversation screen.

**Write:**
- Header with a back button, the persona label and an "AI" tag.
- A `messages` array in state.
- A text input and a `busy` flag.
- On submit:
  1. Add your bubble.
  2. Call `sendText`.
  3. If `ai_notice` is set, add it as a system message.
  4. Add the bot reply.
  5. On error, add the error text as a system message.
- Show "typing…" while busy.

**Hints:**
- Use the functional form `setMessages(prev => [...prev, x])`. The plain form loses messages when two updates land close together.
- Put the shared request fields (`user_id`, `persona`, `is_adult`) in one object.
- Scrolling to the bottom when messages change is a nice touch: use a ref on an empty div plus `scrollIntoView`.

**Done when:** a full fake conversation works, including a fake voice note and a fake crisis reply.

### `src/components/VoiceRecorder.jsx`
**What it does:** records a voice note.

**Write:**
- A button that toggles between recording and stopping.
- On start: `getUserMedia({ audio: true })`, a new `MediaRecorder`, collect chunks in `ondataavailable`.
- On stop: build a `Blob` of type `audio/webm`, stop the mic tracks, and call `onRecorded(blob)`.

**Hints:**
- Keep the recorder in `useRef`, not state.
- If you forget to stop the tracks, the browser's mic icon stays on.

**Done when:** recording, then sending via the fake `sendVoice`, shows a transcript bubble and a reply.

**End of Part 1:** the whole UI works with no backend. Commit here.

---

# Part 2: Backend (no AI yet)

Goal: a real API that follows the contract. `/chat` returns a dummy reply ("you said: …").

### `backend/requirements.txt`, `.venv`, `.env.example`
**Write:**
- Create the venv and install the requirements.
- Copy `.env.example` to `.env`.

**Hints:** keep `sqlalchemy[asyncio]` with the extra. Without it, the async engine fails on import with a `greenlet` error.

### `app/config.py`
**What it does:** all settings live in one place.

**Write:** a `Settings(BaseSettings)` class that reads `.env`, plus one `settings = Settings()` instance. Fields:
- API keys
- model names
- `database_url`
- `checkpoint_path`
- `cors_origins`
- `late_hour`
- `session_limit`
- `max_checker_retries`
- `ai_notice_every_hours`
- `helpline`

**Hints:** add `extra="ignore"` in the model config so unknown env vars don't crash it.

### `app/main.py` (first version)
**What it does:** creates the FastAPI app.

**Write:** the app, CORS middleware using `settings.cors_origins`, and a `/health` route.

**Done when:** `uvicorn app.main:app --reload` runs and `/health` returns `{"ok": true}`. Also open `/docs`; you'll use it constantly.

### `app/personas/registry.py`
**What it does:** the list of personas, and later prompt loading.

**Write:**
- A frozen dataclass `Persona(key, label, adults_only, voice_id)`.
- A `PERSONAS` dict with five personas, where only partner is `adults_only=True`.
- A `get_persona(key)` function that raises `KeyError` for an unknown key.
- Leave prompt loading for Part 3.

### `app/api/personas.py`
**Write:** an `APIRouter` with `GET /personas` that returns the list in the contract shape. Include it in `main.py`.

**Done when:** `/docs` shows the endpoint and returns five personas.

### `app/db/models.py`
**What it does:** database tables.

**Write:**
- A `DeclarativeBase`.
- `User`: id, name, is_adult, created_at.
- `UsageEvent`: id, user_id, persona, message_chars, crisis, created_at.

**Hints:**
- Use SQLAlchemy 2 style: `Mapped[...]` and `mapped_column`.
- Make `created_at` timezone-aware.

### `app/db/session.py`
**Write:**
- `create_async_engine(settings.database_url)`.
- An `async_sessionmaker` with `expire_on_commit=False`.
- An `init_db()` that runs `Base.metadata.create_all` through `conn.run_sync`.

### `app/main.py` (second version)
**Write:** a `lifespan` async context manager that calls `init_db()` on startup.

**Done when:** starting the server creates `saathi.db` with both tables. Check with any SQLite viewer.

### `app/api/chat.py` (dummy reply)
**What it does:** the main endpoint.

**Write:**
- Pydantic `ChatRequest` and `ChatResponse` models matching the contract.
- A shared `run_turn(request, req)` function that:
  1. looks up the persona (404 if unknown)
  2. blocks partner for non-adults (403)
  3. builds a dummy reply
  4. logs a `UsageEvent`
  5. decides `ai_notice`
- `POST /chat` calls `run_turn`.
- `POST /chat/voice` reads the uploaded file. For now, set `transcript = "(voice note)"` and call `run_turn`.

**Hints:**
- `ai_notice`: a dict mapping `user_id:persona` to the last time a notice was shown. Show it if there's no entry yet or the last one is older than N hours.
- Form fields need `Form(...)` and the file needs `File(...)`. That's why `python-multipart` is in the requirements.

**Done when:** you can test all of these in `/docs`:
- a normal message
- partner as a non-adult (403)
- an unknown persona (404)

### Switch the frontend to the real API
Replace the fake functions in `client.js` with `fetch` calls.

**Done when:** the UI talks to your backend, and the 403 error appears in the chat.

### `tests/test_routing.py` (first tests)
**Write:**
- A test that partner is adults-only and friend isn't.
- Using FastAPI's `TestClient`:
  - `/personas` returns five personas
  - `/chat` with partner and `is_adult=false` returns 403

**Hints:** run `pytest` from `backend/`. If imports fail, add a `tests/conftest.py` that puts the backend folder on `sys.path`.

**End of Part 2:** a real app with a dumb bot. Commit here.

---

# Part 3: AI

Goal: replace the dummy reply with the LangGraph pipeline. Grow the graph one node at a time:

```
safety → understand → respond → check → finalize → voice
   └→ crisis                      └→ retry / fallback
```

### `app/llm.py`
**Write:** two functions:
- `chat_model()`: the bigger model, temperature around 0.8.
- `judge_model()`: a small model, temperature 0.

Cache both with `lru_cache`.

**Hints:** create the models inside the functions, not at import time. Otherwise tests need an API key just to import the module.

### `app/graph/state.py`
**Write:** a `ChatState(TypedDict, total=False)` with these fields:
- messages
- persona, persona_name, user_name
- crisis, emotion, topic, strategy
- draft, check_feedback, retries
- send_as_voice

**Hints:** `messages` must use `Annotated[list[AnyMessage], add_messages]` so new messages are appended instead of replacing the list.

### `prompts/base_rules.md` and `prompts/friend.md`
**Write:**
- Base rules shared by every persona: texting style, match their language, listen first, never claim to be human, no medical advice, never "you only need me".
- Friend: just the voice and personality.

**Hints:** use `{persona_name}` and `{user_name}` placeholders. Don't put any other `{` or `}` in these files.

### `app/personas/registry.py` (add prompt loading)
**Write:**
- `load_prompt(name)`, which reads `prompts/{name}.md` and is cached.
- `render_prompt(name, **values)`, which fills the placeholders.

**Hints:** `format_map` with a dict subclass whose `__missing__` returns the key unchanged means a missing value won't crash.

### `app/graph/nodes/respond.py`
**Write:**
- `build_system_prompt(state)`: base rules + the rendered persona prompt + one line about emotion, topic and strategy, defaulting to "unclear" for now.
- `respond(state)`: calls the chat model on the system prompt plus the last ~20 messages and returns `{"draft": ...}`.
- `finalize(state)`: turns the draft into an `AIMessage` in `messages`.

### `app/graph/builder.py` (first version)
**Write:** `build_graph(checkpointer=None)` with `START → respond → finalize → END`, then compile.

### Wire it in
**Write:**
- `main.py` lifespan: open `AsyncSqliteSaver.from_conn_string(...)` as an async context manager, build the graph and store it on `app.state.graph`.
- `chat.py`: replace the dummy reply with `await graph.ainvoke(...)`. Pass `{"configurable": {"thread_id": f"{user_id}:{persona}"}}` and take the reply from the last message.

**Done when:** you have a real conversation in the UI that remembers earlier messages, even after a server restart.

### The other persona prompts
Write `sibling.md`, `parent.md`, `counsellor.md` and `partner.md`. Keep each short; most rules belong in base_rules.
- **Parent:** must not defend the real family by reflex.
- **Counsellor:** never diagnoses.
- **Partner:**
  - hard limits: no sexual content, no jealousy, no guilt-tripping
  - a nudge to sleep or call someone after `{late_hour}` / `{session_limit}`

**Done when:** you've chatted with each persona and they actually sound different.

### `app/graph/nodes/safety.py` + `crisis_classifier.md` + `crisis_reply.md`
**Write:**
- `looks_like_crisis(text)`: a regex over English and Hindi/Hinglish phrases.
- `safety_check(state)`: keyword check first. If nothing matches, ask the judge model, which must answer only CRISIS or OK. Returns `{"crisis": bool}`.
- `crisis_reply(state)`: renders the fixed crisis text with the helpline (and 112), and sets `send_as_voice=False`. No LLM here, on purpose.
- In the builder: START → safety, with a conditional edge to `crisis` (→ END) or onward.

**Hints:**
- In the classifier prompt, say "when unsure, answer CRISIS".
- Use word boundaries in the regex so "dying to watch the match" doesn't match.

**Done when:** these tests pass in `tests/test_safety.py`:
- the regex catches the obvious phrases
- it ignores normal sentences
- the crisis reply contains 14416

### `app/graph/nodes/understand.py` + `understand.md`
**Write:**
- A Pydantic `Understanding` model with `emotion`, `topic` and `strategy`, where `strategy` is a `Literal` of the eight ESConv labels.
- The node calls `judge_model().with_structured_output(Understanding)` on the last ~8 messages and returns `model_dump()`.
- Put it between safety and respond.

**Hints:** read a handful of ESConv dialogues before writing `understand.md`. Your descriptions of each strategy decide how well this works.

### `app/graph/nodes/checker.py` + `checker.md`
**Write:**
- `check_reply(state)`: the judge returns PASS or FAIL plus a reason. On FAIL, set `check_feedback` and increase `retries`.
- `route_after_check(state)`:
  - `"finalize"` on PASS
  - `"respond"` while `retries <= max`
  - `"fallback"` after that
- `fallback` in `respond.py` sends a plain "I'm here, tell me more" line.
- `respond` adds the rejection reason to its system prompt when retrying.

**Hints:** the checkpointer saves every field between turns, not only messages. Reset `draft`, `check_feedback`, `retries` and `send_as_voice` in the input you pass to `ainvoke` every turn. Otherwise retries carry over and the bot falls back for no reason.

**Done when:** routing tests pass, and a deliberately bad draft gets retried (test this by hard-coding a draft for a moment).

### `app/graph/nodes/voice_decision.py`
**Write:**
- A pure function `should_send_voice(persona, strategy, reply, roll)` that returns true only when:
  - the persona isn't counsellor
  - the strategy is a comforting one (reflection, affirmation, self_disclosure)
  - the reply is 8–80 words
  - `roll` is below about 0.35
- The node calls it with `random.random()`.
- Place it after finalize.

**Hints:** passing `roll` in instead of calling random inside is what makes this testable.

### `app/voice/stt.py`
**Write:** `async transcribe(filename, data) -> str` using `AsyncGroq().audio.transcriptions.create(file=(filename, data), model=...)`.

**Wire:** in `/chat/voice`, transcribe first. Return 400 if the text is empty, otherwise run the normal turn and attach the transcript.

**Done when:** a Hindi voice note recorded in the UI comes back as correct text.

### `app/voice/tts.py`
**Write:** `async synthesize(text, voice_id) -> bytes` using `AsyncElevenLabs().text_to_speech.convert(...)`, with a multilingual model and MP3 output.

**Wire:** in `run_turn`, if `send_as_voice` is true, base64-encode the audio into `audio_b64`.

**Hints:**
- `convert` on the async client returns an async generator. Don't `await` it; join the chunks with `async for`.
- Use stock voices from the library only.

**Done when:** some replies arrive as playable voice notes and the crisis reply never does.

### `eval/README.md`
Write your plan for checking whether the system works:
- crisis recall on a hand-made English/Hindi/Hinglish set
- checker catch rate on known good and bad replies
- strategy accuracy against ESConv labels
- usage patterns from `usage_events`

Build these after the app works. They're what make this project stand out in interviews.

**End of Part 3.** Commit, then write the README for people who'll read your GitHub.
