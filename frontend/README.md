# JoySide AI frontend

JoySide AI opens **Chats** after email sign-in and profile onboarding. The desktop
sidebar can collapse to icons. On mobile, **Home**, **Chats** and **My Diary**
are in the bottom bar, with the remaining screens under **More**.
**Home**, **Chats**, and **Settings** use existing app data.
**Play Together** has eight real games and **Relax Together** eight working
activities. **Mood Insights** keeps a real mood history.

**Relax Together** has eight activities in five illustrated settings: guided
breathing, bedtime stories, ambient sounds, guided relaxation, gratitude
reflections, quiet conversation, focus sessions and Study Together. Pressing
**Begin** creates one session on the server; its timer counts down in the
browser from the server's timestamps and makes no request while it runs, so a
reload or another tab picks up the same session. Do it alone, with a companion
keeping quiet company, or with one who talks. Sounds play only after **Play**,
in one tab at a time. Gratitude reflections are saved to My Diary only on
**Save**, focus intentions stay in this browser only while their session is
open, and Quiet Conversation is a temporary chat. Reading aloud uses only voices
on the device. History and statistics load only when opened. **Zen mode**
hides everything but the activity until Esc. The lounge follows the device’s
reduced-motion setting and saves its own Reduce motion preference per account
in this browser. See [Relax Together](../docs/RELAX_TOGETHER.md).

**Memory Lane** shows two kinds of memory apart. Saved details, on the server,
are what companions may use: write one, edit it, keep it for 30, 90 or 365 days,
share it, delete one or all, export them, or pause them on every device. Cards
say where each came from and when it ends. The privacy switch uses the same
consent as Settings. The personal scrapbook stays in this browser per account
and companions never see it: events with dates, goals, achievements, keepsakes
and moments kept from saved chats (the bookmark beside a message), with backup
and restore. See [Memory Lane](../docs/MEMORY_LANE.md).

**Mood Insights** saves self-reported check-ins per account in this browser by
default, in the same history as Home's check-in: one of ten moods, an optional
intensity and note, and the date and time zone it was made in. The week and month
timeline, distribution, calendar and history are worked out in the browser from
those records, with no sample data, model call, score or comparison. Suggestions
open an activity without starting it. **Write about it in My Diary** starts a new
entry with only what you tick, and **Talk about it with a companion** sends only
the parts you tick (up to 1,000 characters) after a preview, in a conversation that
isn't saved. Where the server enables it, an optional **cloud mood history** can be
turned on per account; check-ins are uploaded only when chosen and aren't
end-to-end encrypted. See [Mood Insights](../docs/MOOD_INSIGHTS.md).

**My Diary** saves entries per account in this browser by default, exactly as
typed, and makes no request for them. Unsaved writing is kept as a draft on the
device (Settings can turn that off), autosave is off unless chosen, and an entry
changed in another tab becomes a conflict instead of being overwritten. If the
stored journal can't be read, My Diary offers a download and never overwrites it
silently. Settings › My Diary has JSON and Markdown backups and a reviewed restore.
Where the server enables it, an optional **cloud journal** can be turned on per
account; entries are uploaded only when chosen, search still runs in the browser,
and entries aren't end-to-end encrypted. **Discuss** sends only the text you select
or edit (up to 2,000 characters) to the companion you choose, after a preview, in
a conversation that isn't saved. See [My Diary](../docs/MY_DIARY.md).

**Group Chats** rooms, members, messages and pictures are stored on the server
for the signed-in account. Each message gets up to three companion replies,
shown one at a time. Type `@` to choose who answers. Group conversations never
change individual chats. See [Group Chats](../docs/GROUP_CHATS.md).

**Voice Lounge** is deferred to a later release ([details](../docs/VOICE_LOUNGE.md)).
It is hidden, and `/voice-lounge` opens Chats, unless the app is built with
`VITE_VOICE_LOUNGE_ENABLED=true`; it then joins the bottom bar after Chats. It
records one voice note at a time. You can play or discard the
recording before sending it. Its transcript and the companion’s reply appear
after processing, and the same conversation is available in Chats. The voice
picker shows the configured companion voice, a distinct JoySide AI default voice
when available, and text replies. Speaking speed adjusts playback on this
device.

Home greets the signed-in user by the device's local time, in English, Hinglish
or Hindi. Its recent chat rows (with sending, failed and unread states) and
companion cards (favourites first) open the same conversations as Chats. The
optional daily mood check-in keeps one of five moods a day in the Mood Insights
history, and **Clear mood** deletes it. **Pick up where you left off** opens the
exact saved game, Relax Together session or group; **Plans and notes** summarises
Memory Lane and the diary. Six shortcuts, a featured game that opens its setup
and a daily reflection follow. Details are in
[the Home dashboard notes](../docs/HOME_DASHBOARD.md).

**Your companions** lists individual characters with previews and timestamps for
chat activity. Search by name or relationship. Desktop restores the most recent
eligible chat. On mobile, choose a chat from the companion list and use the back
button to return. Character metadata and greetings come from `GET /personas`.

The chat header and composer stay in view while messages scroll. If you scroll
back to read earlier messages, incoming replies leave you in place. Use
**Jump to latest** to return. On desktop, **Enter** sends a message and
**Shift+Enter** adds a line. The companion info panel shows the selected
character's profile. **Play** opens game setup with that character.

```sh
npm install
VITE_API_URL=http://localhost:8001 npm run dev
```

Use your backend port. The client defaults to `http://localhost:8000`. If Vite
serves on a port other than 5173, add that origin to `CORS_ORIGINS` in the backend.
For a production build on a static host, serve `index.html` for frontend routes
such as `/chats`, `/my-diary`, and `/settings`. Forward API requests separately.

The first visit after OTP verification opens onboarding. **Settings → Profile
and language** saves changes to the authenticated account. Partner access uses
the saved, self-reported age. Adults can choose Aditya or Kiara under
**Settings → Companions**. The choice is stored per account on this device. If
no choice is saved, JoySide AI uses the most recent partner chat, the existing
profile suggestion, or the catalog default, in that order. **Appearance** stores
the Light, Dark, or System theme per account in this browser.

Conversation history and playback preferences are stored per account on this
device. Legacy chat IDs stay intact when the category maps to its default
character. If a companion has several saved threads, use the **Conversation**
menu inside their chat to open an earlier one. **Remember our conversations**
controls local persistence and server checkpoint usage. Turning it off starts a
temporary chat space and keeps the saved browser history available for when
you turn it back on. Temporary chats are discarded at that point. Use **Clear
saved chats** to remove the saved copies from the current browser. Saved
details have a separate opt-in. **Manage Memory** has the same saved-detail
actions as Memory Lane, a count per companion, the pause, export and forgetting
every saved detail. Notifications, email changes, account data
export, and account deletion are labelled as planned in Settings.

The in-chat recorder asks for microphone access when you choose **Start recording**.
You can preview, send, cancel, or record again. Cancelling or leaving releases the
microphone. Recording needs localhost or HTTPS and browser MediaRecorder support.
You can replay a sent recording during the current visit. When chat history is
enabled, its transcript stays with the conversation across reloads.

## Home illustrations

The built-in ImageGen tool produced the [hero](public/images/home/quiet-corner.jpg)
and [Ludo](public/images/home/ludo.jpg) illustrations. The project uses compressed
JPEG copies.

**Hero prompt**

The prompts below are kept as they were used, when the app was called Saathi.

```text
Use case: illustration-story. Asset: standalone website hero background for Saathi, a cozy personal space. Landscape 3:2. Create one original, carefully composed editorial illustration in soft gouache and fine colored pencil on warm ivory paper. On the right two thirds, a sunlit arched window looks onto muted hills and a small flowering tree, with a dusty lavender upholstered armchair, an open book and steaming terracotta chai cup, a few sage leaves, and a sleeping ginger cat on a small round rug. Gentle late-afternoon peach light, lavender, warm ivory, muted olive and restrained terracotta; tactile matte paper and purposeful soft shapes. Keep it calm and sparse like a literary magazine spot illustration. The objects are fully visible with room at the right edge. The far left third is nearly empty warm pale ivory paper fading smoothly into the scene, to allow blending with a cream UI. All canvas margins softly recede toward pale ivory. Full-color rich detail on the right only. No people, no letters, no logos, no words, no watermarks, no border, no panels, no UI.
```

**Ludo prompt**

```text
Use case: illustration-story. Asset: landscape 3:2 editorial spot illustration for a Ludo board game preview card in a cozy app. Overhead oblique close-up of a simple generic Ludo board placed diagonally on warm cream paper, a small off-white die with plum pips and a few colored wooden pawns in muted lavender, terracotta, sage and golden ochre. Focus on the tactile little objects; keep the composition sparse and in the middle, with enough margin for rounded image cropping. Soft colored-pencil and gouache with fine matte paper texture, warm afternoon shadow, warm pinkish cream backdrop, pleasant editorial illustration matching a small literary magazine. Cheerful muted colors, no neon. One illustration only, no people, hands, lettering, logo, labels, typography, UI elements, watermark or frame.
```

## Character portraits

Aarav, Ananya Didi, Maa, Kabir, and Kiara reuse the original category portraits.
Their full-size PNG originals are in `art/personas/`, and smaller copies are served
from `public/images/personas/`. Keep the originals out of `public/`: Vite copies
everything there into the build.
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

## Play Together

Tic-Tac-Toe, Ludo, Chess, Quiz Battle, Truth or Dare, Would You Rather and 20 Questions
are real games, played against the server. Choose who to play with, the difficulty and who goes first
(for Quiz Battle, a category and a length instead; for Truth or Dare, only the
companions; for Would You Rather, an optional category; for 20 Questions, one
companion and a category), and the match opens at
`?match=<id>`, so it survives a reload. Opening Play from a chat preselects that
companion.

Love Talk is for the user and their own Partner companion, with no setup dialog:
a mode screen (`LoveTalkStart`) creates the match, and `LoveTalkMatch` plays it
like Would You Rather, with the partner's choice and lines from the API, in
`src/components/games/loveTalk/`.

Each game has a folder in `src/components/games/` and shares the setup dialog,
table talk, history and sounds there. Rules and companions' moves come from the
API. See [architecture](../docs/ARCHITECTURE.md#play-together-games) and
[Chess](../docs/CHESS.md), [Quiz Battle](../docs/QUIZ.md),
[Truth or Dare](../docs/TRUTH_OR_DARE.md), [Would You Rather](../docs/WOULD_YOU_RATHER.md),
[20 Questions](../docs/TWENTY_QUESTIONS.md) and [Love Talk](../docs/LOVE_TALK.md).

### Game artwork

Home's featured game changes daily and uses that game's card. Ludo's card is the existing [Ludo illustration](public/images/home/ludo.jpg).
The built-in ImageGen tool created six of the [other card illustrations](public/images/games/).
Love Talk's card is a 768×512 crop of `love talk.png`, which the project owner
added at the repository root; where it came from isn't recorded. Its six mode
cards use 1200×428 WebP copies of the owner's `love-talk-<mode>.png` files, in
[public/images/games/love-talk/](public/images/games/love-talk/). The PNG
originals were removed from the root once the copies were made; `love talk.png`
is still in Git history (`6b8b1ae`), and the six mode PNGs were never committed.

The following prompt template used the subject and palette for each row.

```text
Use case: illustration-story. Asset: standalone landscape 3:2 illustration for a small game card in a cozy pastel companion app. Draw {subject}. Soft gouache, coloured pencil and fine matte paper grain, like a grown-up illustrated board game catalog. Top-down oblique tabletop still life with gentle afternoon shadows. Palette of {palette} with warm ivory paper. Place the object in the middle with a generous quiet margin; keep the complete silhouette visible. Feature just this vignette, no other scenery. No branding, panel borders, UI, people, typography beyond the specified game symbols or tile letters, captions or watermark.
```

| Game | Subject | Palette |
| --- | --- | --- |
| Chess | a carved plum-stained wooden knight in focus, a cream pawn and a few alternating wood squares of a chessboard below | muted lilac and pale rose |
| Tic-Tac-Toe | a small three-by-three rounded wooden noughts-and-crosses board with a few chunky X and O tokens, overhead oblique view | dusty coral and buttery cream |
| Quiz Battle | a pair of chunky round tabletop quiz buzzers with ceramic textures, one plum and one muted gold, a small blank ivory question card with a single question mark symbol nearby | soft plum and peach |
| Truth or Dare | two oversized blank game cards at a jaunty angle, one with a single small heart pictogram and the other with a tiny lightning bolt pictogram, a few little wooden stars | faded raspberry and pale blush |
| Would You Rather | two miniature freestanding arched doors side by side, one warm apricot and one sage green, small pottery knobs and a little soft shadow | soft apricot and sage |
| 20 Questions | a curved brass magnifying glass resting beside a covered mystery object under a small muted violet cloth, with a small question-mark-shaped wooden token | dusty violet and periwinkle |

### Relax Together artwork

The built-in ImageGen tool created the [five environment illustrations](public/images/relax/).
The full scenes and thumbnails use the same art at different export sizes.
The six ambient loops in [public/audio/relax/](public/audio/relax/) are
synthesized by `backend/scripts/relax_audio.py`, with no recordings; their
[manifest](public/audio/relax/manifest.json) records how each was made and
whether a person has listened to it (nobody has yet).
Each prompt used the following brief and one scene description.

```text
Use case: illustration-story. Asset type: immersive landscape background and wide environment thumbnail for Saathi’s calming lounge. One wide landscape scene in a refined editorial gouache style with softly blended atmospheric perspective, natural painterly texture, believable lighting, muted pastel color, and gentle detail. Keep the far left and center quiet enough for layered UI, and put definition around the edges so the scene stays recognizable when cropped to a thumbnail. Full bleed; no people, no text, no interface, no lettering, no borders, no watermark.
```

| Image | Scene prompt |
| --- | --- |
| `rainy-window.jpg` | Look out through a large mullioned window beaded with rain toward a quiet, layered woodland and distant hills. A simple window seat with a folded linen throw and ceramic cup anchors the lower right. Deep sage, slate blue, muted mauve, cream highlights and subtle amber from inside. Make the trees and rainy glass the unmistakable focus of this scene. |
| `peaceful-garden.jpg` | An unoccupied garden path curves beneath soft foliage into a tranquil flowering garden. A small stone bench and a handful of wildflowers sit quietly near the path. Soft morning light, eucalyptus greens, cream, muted lavender and a small touch of pink. |
| `cozy-cafe.jpg` | An empty neighborhood café seen from a quiet corner, a gently lit timber table by a tall window with a simple glazed cup and paperback. Soft blurred windows and calm warm light, toasted cream, peach, espresso, dusty rose and subtle lavender. |
| `mountain-sunset.jpg` | A still mountain lake reflecting sunset, with several layers of hazy peaks and fine silhouettes of hillside trees. A low golden sun glows through peach and dusty lavender clouds. Quiet warm color gradients and a generous sense of space. |
| `moonlit-sky.jpg` | A serene moon above a misty lake and layered blue hills, a few sparse stars, thin wisps of lavender cloud and a restrained moon reflection. Deep ink blue, muted violet, silver cream and subdued green. |

## Checks

```sh
npm test
npm run build
```

Tests cover OTP and profile persistence, age gating, partner preferences,
companion search, saved threads, unread replies, shared details, voice recording,
the games, Group Chats and Relax Together (against fake `/games`, `/groups` and
`/relax` servers in `tests/`).
Microphone and API responses are simulated.
