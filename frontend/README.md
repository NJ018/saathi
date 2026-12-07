# Saathi frontend

The five screens follow the supplied **Saathi AI Emotional Support Companion UI**
reference: landing, companion selection, chat, voice recording, and conversations
with preferences. The illustrations use the supplied reference artwork.

```sh
npm install
VITE_API_URL=http://localhost:8001 npm run dev
```

Use the API port where your backend is running. Without an override, the client
defaults to `http://localhost:8000`. Open the URL printed by Vite. If the UI uses a
port other than 5173, add its origin to the backend's `CORS_ORIGINS` setting.

The adult checkbox unlocks Partner for the current visit. The profile saves an
optional name locally; it is not an authentication system. Conversations and
preferences are saved on this device. Disabling memory also requests independent
AI turns from the backend. Occasional voice replies can be switched off; explicit
voice-note requests remain available. Playback speed controls existing audio.

The recorder asks for microphone access only after Start Recording. You can
stop and preview, send, cancel, or record again. Cancelling and leaving the screen
release the microphone. Recording needs localhost or HTTPS and a browser with
MediaRecorder support.

```sh
npm test
npm run build
```

Tests cover all five screen renders, companion age gating, chat submission,
history search and reopening, local persistence, profiles, preferences, voice
upload, recording preview and cancellation, microphone denial, and API errors.
Microphone and API responses are simulated; tests never use your microphone or
call paid providers.

Saved details are a separate, default-off opt-in under Preferences. This lets the
same companion recall approved non-sensitive preferences, goals and events in a
new chat. Manage Memory lists and forgets those server-side records individually
or all at once. Turning conversation memory off also disables their use. Local
chat history and historical server checkpoints are separate and are not deleted
by forgetting a saved detail.
