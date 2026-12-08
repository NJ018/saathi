# Saathi frontend

Saathi opens **Chats** after email sign-in and profile onboarding. The desktop
sidebar can collapse to icons. On mobile, **Home**, **Chats**, **Voice Lounge**,
and **My Diary** are in the bottom bar, with the remaining screens under **More**.
**Home**, **Chats**, and **Settings** use existing app data. The other screens
show labelled previews.

**Your companions** lists individual characters with previews and timestamps for
chat activity. Search by name or relationship. Desktop restores the most recent
eligible chat. On mobile, choose a chat from the companion list and use the back
button to return. Character metadata and greetings come from `GET /personas`.

```sh
npm install
VITE_API_URL=http://localhost:8001 npm run dev
```

Use your backend port. The client defaults to `http://localhost:8000`. If Vite
serves on a port other than 5173, add that origin to `CORS_ORIGINS` in the backend.
For a production build on a static host, serve `index.html` for frontend routes
such as `/chats`, `/my-diary`, and `/settings`. Forward API requests separately.

The first visit after OTP verification opens onboarding. Profile changes under
**Settings → Edit profile** are saved to the authenticated account. Partner
access uses the saved, self-reported age. Adults can choose Aditya or Kiara under
**Settings → Partner companion**. The choice is stored per account on this
device. If no choice is saved, Saathi uses the most recent partner chat, the
existing profile suggestion, or the catalog default, in that order.

Conversation history and playback preferences are stored per account on this
device. Legacy chat IDs stay intact when the category maps to its default
character. If a companion has several saved threads, use the **Conversation**
menu inside their chat to open an earlier one. **Remember our conversations** controls local persistence and server
checkpoint usage. Saved details have a separate opt-in. **Manage Memory** lets
you share, revoke sharing, or delete individual saved details. Sharing does not
join or copy conversation histories.

The in-chat recorder asks for microphone access when you choose **Start recording**.
You can preview, send, cancel, or record again. Cancelling or leaving releases the
microphone. Recording needs localhost or HTTPS and browser MediaRecorder support.

## Character portraits

Aarav, Ananya Didi, Maa, Kabir, and Kiara reuse the original category portraits.
The four additional portraits are included in `public/images/personas/` as
`meera.webp`, `arjun.webp`, `papa.webp`, and `aditya.webp`. No additional portraits
are required for this catalog.

The built-in ImageGen prompt set used the following shared direction with each
subject listed below.

> Use case: photorealistic-natural. Asset: Saathi companion character card and
> avatar, one original square portrait. Subject: [individual description].
> Editorial lifestyle photography, warm muted pastels, softly diffused daylight,
> genuine approachable expression, natural skin texture and everyday clothing,
> subtle depth of field. Frame from mid-chest with head centered and generous
> margin above hair for a wide card crop and small circular avatar crop. Single
> distinct adult, direct or near-direct eye contact. No text, marks, graphics,
> other people, compositing or panels.

- **Meera** is a fictional South Asian woman in her early 20s with cropped dark
  curls, small silver studs, an open amused smile, a lavender cardigan over an
  ivory tee, and a pale periwinkle room with soft window light.
- **Arjun Bhaiya** is a fictional South Asian man in his early 30s with faint
  stubble, neatly clipped wavy black hair, a quietly playful half smile, a sage
  overshirt, a warm ivory tee, and a pale sage room with soft leafy shadows.
- **Papa** is a fictional South Asian father figure in his mid 50s with short
  salt-and-pepper hair, a slightly lined face, a thoughtful easy smile, a light
  rust overshirt, a cream henley, and a peach and oatmeal interior in morning light.
- **Aditya** is a fictional South Asian man in his late 20s with medium-length
  brushed-back dark hair, a warm direct gaze and relaxed smile, a dusty rose knit
  shirt over an ivory tee, and a rose-beige home interior with blurred foliage.

## Checks

```sh
npm test
npm run build
```

Tests cover OTP and profile persistence, age gating, partner preferences,
companion search, saved threads, unread replies, shared details, and voice recording.
Microphone and API responses are simulated.
