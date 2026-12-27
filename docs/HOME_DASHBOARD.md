# Home dashboard: integration and personalization

Status: **on `main` since 26 December 2026, merged through [pull request #7](https://github.com/NJ018/saathi/pull/7) as `60923e8`.** Built and verified on `feature/home-dashboard` from `main` at `66444cb` in a separate worktree, both removed after the merge ([merge and cleanup](#merge-and-cleanup)). The project owner approved the Phase A proposal with decision 3 changed, then approved the finished work for a pull request into `main`, to be merged once every CI check passes. It was committed as `9bbad2b` and sent as [pull request #7](https://github.com/NJ018/saathi/pull/7); CI [run 51906048611](https://github.com/NJ018/saathi/actions/runs/51906048611) passed all three jobs (backend 3,630, frontend 530 and the build, Chess Engine 19).

Evidence labels:

- **Tested**: covered by an automated test that passes on this branch.
- **Measured**: run in headless Chrome against this branch, with an offline backend, a disposable database and synthetic accounts.
- **Source-reviewed**: read in the code, not exercised.

## Approved decisions

| # | Decision | What was built |
| --- | --- | --- |
| 1 | Favourites per account and device, managed in Settings, shown on Home | A `favourites` list in `saathi_preferences:<account-id>`; Settings › Companions has a star toggle per companion |
| 2 | `GET /groups?presets=false` | Optional parameter, default unchanged. Home never creates preset rooms; Group Chats still does |
| 3 | **Changed:** two separate account choices | "Conversation previews on Home" (default on) and "Memory Lane details on Home" (default off), in Settings › Privacy |
| 4 | Group pictures | The room's existing icon only, no image requests |
| 5 | Relax | The open session and the latest completed session ("Focus session · 25 min recorded") |
| 6 | Shortcuts | Six: Play Together, Group Chats, My Diary, Mood Insights, Memory Lane, Relax Together. "Voice conversations" removed; voice notes stay in Chats |
| 7 | Reflections | 42, each in English, Hinglish and Hindi, picked by the local date; Hinglish and Hindi await native review |
| 8 | Mood | No suggestion after the check-in. HomeMood is unchanged (the planned week line was dropped) |
| 9 | Default screen | Chats stays first; sign-in, onboarding, redirects and navigation unchanged |

## What Home shows

In page order. Pick up where you left off is left out when every part has loaded with nothing in it, and Coming up when nothing is ahead.

| Section | Shows | Source |
| --- | --- | --- |
| Hero | Greeting for the time of day in English, Hinglish or Hindi (`preferred_language`), name, **Open chats** | Profile, device clock |
| Continue a conversation | Up to 3 companions with a message: preview (or "Last message from you/{name}" with previews off), a mic icon for voice notes, "Sending…" or "Not sent", an unread dot | App's `rows` (the visible chats) |
| How are you feeling? | HomeMood, unchanged | Unchanged |
| Your companions | Favourites first with a star badge, then the rest in the existing order; "Choose favourites" when none are set | `rows` and the `favourites` preference |
| Pick up where you left off | The open Relax session, up to 3 saved games, "Last finished: …", up to 3 recent groups with members, time and unread count | Server (below) |
| Plans and notes | Coming up: upcoming events, active goals, latest achievement (titles only with the details choice on, otherwise counts). Diary line: wrote today, or the latest entry and what it covers ([below](#the-diary-line)) | Scrapbook and journal on the device; cloud journal day counts only when shown |
| Make some time for you | The six shortcuts, 3 columns wide, 2 narrow | Fixed |
| Featured activity | One playable game a day (8 for adults, 7 without Love Talk under 18), **Set up {game}** | Catalogue, local date |
| Today's reflection | The day's question with a `lang` attribute, **Write about this** | Bundle, local date |

## Data sources and requests

| Section | Request | Limit | When |
| --- | --- | --- | --- |
| Saved games | `GET /games/matches?view=saved&limit=5` | 3 shown | Always |
| Open Relax session | `GET /relax/sessions/current` | 1 | Always |
| Last completed session | `GET /relax/sessions?limit=5` | 1 shown | Always |
| Groups | `GET /groups?presets=false` | 3 shown | Always |
| Cloud journal | `GET /diary/calendar?month=YYYY-MM` | Day counts | Only when this device shows the cloud journal (`diaryCloud`), as in My Diary |
| Mood | Unchanged (HomeMood's 2 cloud requests only when the cloud history is shown) | | |

Five games are asked for so that 3 remain after dropping matches with a companion the account can't see. Five Relax rows are asked for because sessions that ended early are skipped. Each answer is trimmed before it's kept: no board, move list, session settings, or a room's last line or picture.

Never requested by Home: match details, group messages, saved companion details, diary entries, checkpoints, or any model route.

**Not every Home request is read-only.** `GET /relax/sessions/current` brings the open session up to the present and saves the result if that changed it, exactly as Relax Together does when it opens: it closes a timer phase that has run out, ends a session left alone past the idle limit, or removes one that was never started. It may also choose a local encouragement line. It never starts, resumes or creates a session and calls no provider. The other Home requests change nothing.

### Local and server data

- **On the device, read only:** visible chats (App's `rows`, including this tab's temporary chats when saved chats are off; Home stores none of them), favourites and the two Home choices (`saathi_preferences:<account-id>`), the scrapbook (`saathi_scrapbook:<account-id>`), saved diary entries (`saathi_diary:<account-id>`, never drafts) and moods (HomeMood, unchanged).
- **From the server, scoped by the session:** the four requests above, the diary calendar's day counts when shown, and HomeMood's existing cloud requests when shown.
- Nothing local is uploaded to build Home.

### The diary line

- It counts days, not entries, so a device copy of a cloud entry isn't counted twice. Drafts are never read.
- Without the cloud journal shown, it covers this device: "Last entry on this device: …" or "No entries on this device yet."
- With it shown, Home asks for this month's day counts only. "Last entry: …" appears only when the latest day falls in this month, the one period both sources cover completely. Otherwise the line says "Nothing written this month. Last entry on this device: …", never a lifetime date (tested).
- Home follows My Diary's three separate states and changes none of them:
  - **Turning the cloud journal off** stops new cloud writes from every device. Entries already in the cloud stay, and a device that shows the cloud journal still counts them, as My Diary still lists them.
  - **Stop showing here** (`diaryCloud` false on this device) hides the cloud on this device: Home then makes no diary request at all (tested).
  - **Deleting** cloud entries removes them, and they drop out of the counts.

## Architecture

All of it runs in the browser apart from the `presets` parameter. There is no new table, combined endpoint, dependency, polling or WebSocket.

- [lib/home/selectors.js](../frontend/src/lib/home/selectors.js): pure functions for each section, plus the trimmers.
- [lib/home/copy.js](../frontend/src/lib/home/copy.js): greetings and the 42 reflections in three languages; `dayNumber` turns the local calendar day into a number, so the pick changes at local midnight and follows a time-zone change.
- [lib/home/cache.js](../frontend/src/lib/home/cache.js): `createHomeCache`, in memory only, 60 seconds per section.
  - Requests in flight are shared.
  - `forget()` raises a section's generation, so an answer that was already on its way isn't kept.
  - `clear()` empties it and aborts every request in flight; an answer that still arrives isn't kept. Later loads ask again with a new signal, because StrictMode's development remount keeps the same cache (tested, and checked under the Vite development server).
- [lib/home/useHomeSummaries.js](../frontend/src/lib/home/useHomeSummaries.js): each section loads on its own with `off`, `loading`, `ready` or `error`. Details:
  - A per-section ticket drops older answers.
  - Focus, visibility and `online` refresh only sections older than a minute, keeping what's shown until the answer arrives.
  - `retry(key)` forces one section.
  - Errors say "couldn't be loaded" (or that the browser is offline) and are never shown as an empty list.
- [lib/home/useLocalSummaries.js](../frontend/src/lib/home/useLocalSummaries.js): reads the scrapbook and journal, never writes, and reads them again on `storage`, focus and visibility. An unreadable store is reported, not replaced.
- [HomeContinue.jsx](../frontend/src/components/home/HomeContinue.jsx) and [HomePlans.jsx](../frontend/src/components/home/HomePlans.jsx): the two new sections, using Home's existing classes.

App makes one cache per account inside `<Saathi key={account.id}>`, so signing out or switching accounts drops it and aborts its requests. When the user leaves a screen that can change a section, App forgets that section during render, before Home's effects run:

| Leaving | Forgets |
| --- | --- |
| Play Together | games |
| Relax Together | both Relax sections |
| Group Chats | groups |
| My Diary, Settings | the diary calendar |

Conversations, favourites, privacy choices and moods come from App state, never from the cache, so they are always current.

## Favourites

- **Storage.** `favourites` in `saathi_preferences:<account-id>`: canonical keys matching `^[a-z][a-z0-9-]{0,39}$`, unique, at most `FAVOURITE_LIMIT` (9), normalised by `loadPreferences`. No migration.
- **Choosing.** Only the user picks favourites, in Settings › Companions (star toggles with `aria-pressed`, disabled at the limit). Nothing is set from usage.
- **Legacy keys.** A category alias resolves to its character.
- **Unavailable favourites.** A favourite the account can't see (another Partner, or an under-18 profile) stays stored, is hidden on Home, and is listed in Settings with **Remove**.
- **Other tabs.** `favourites`, `homeChatPreviews` and `homeScrapbookDetails` are privacy keys: a tab writes them only when they change there and takes newer values from `storage` events, so a stale tab can't overwrite a newer choice (tested).

## Privacy

- Chat previews: on by default, as before. When off, the line says who sent the last message, nothing more.
- Memory Lane details: off by default. When off, Home shows counts of upcoming events, active goals and achievements. When on, titles, dates and goal status.
- Home never shows diary writing, mood notes, details companions keep, or group-message content. Settings says so under "What Home shows".
- Both choices take effect at once, in this tab and others (tested). They are applied when rendering and never cached.
- Every server request is scoped by the session. Local data is read only from the account's own keys. Nothing is uploaded, nothing new is logged, and nothing new is stored except the three preferences.

## Navigation

| From Home | Opens | Notes |
| --- | --- | --- |
| A recent conversation | That companion's chat, latest thread | `onOpenChat(row)` as before |
| A saved game | `/play-together?match=<id>` | Existing. Opens the match by ID and creates nothing |
| Featured activity | `/play-together?game=<id>` | **New.** Opens a playable game's setup and nothing more; any other ID is ignored, and the address is cleaned. Home features Love Talk only for adults; a typed `?game=love-talk` without a Partner shows Love Talk's existing explanation, as the library card does, and the server checks again |
| Relax session | `/relax-together` | Existing Resume card. Nothing starts until the user presses Resume |
| A group | `/group-chats?group=<id>` | **New.** Selected only if it's in the account's list; otherwise "This group no longer exists. It may have been deleted." The address is cleaned |
| An event or goal | `/memory-lane?item=<id>` | Existing |
| Write about this, diary prompts | My Diary's editor through the existing in-memory intent | Nothing is saved until the user saves |
| Choose favourites, Choose what Home shows | `/settings?section=companions` and `?section=privacy` | Existing parameter |

Only IDs go in the address. The server checks ownership on every request.

## Defects fixed

1. The reflection followed the weekday (7 questions). It now follows the date across 42 (tested, including midnight and a 42-day cycle).
2. A voice note showed "Voice note · Voice note". Home now shows a mic icon and the label once (tested). Chats' sidebar still repeats it (below).
3. Sending and failed messages looked delivered. Home now says "Sending…" or "Not sent" (tested).
4. No unread indicator. Home now shows a dot with "Unread reply" for screen readers, using Chats' `unread` flag (tested).
5. English-only greeting. Now English, Hinglish or Hindi; Hindi has `lang="hi"` (tested and measured).
6. The featured card opened the library. It now opens that game's setup (tested and measured).
7. No way to reach a group from Home. Now `?group=` (tested and measured).
8. Recent-chat cards open the thread Chats would show first (tested).

## Measurements

Local, synthetic data. These say nothing definite about production.

Final build, three runs on 26 December (the "before" column is one run at `66444cb`):

| | Before (`66444cb`) | After |
| --- | --- | --- |
| Home's own API requests when it opens | 0 | 4: games 1,354 B, Relax current 1,032 B, Relax history 713 B, groups 3,987 B (7,086 B) |
| All API requests when Home opens, with the app's start-up (`/auth/me` 417 B, `/personas` 5,956 B, `/profile` 468 B) | 3 | 7 |
| With the cloud journal and cloud mood history shown on this device | 5 from the source (start-up + HomeMood's 2), not measured | 10: + diary calendar 392 B, + HomeMood's existing `/moods/settings` 615 B and `/moods/checkins` 394 B |
| Back on Home within a minute, inside the app (cache hit) | 0 | 0 Home requests and 0 requests of any kind |
| A reload (the cache is memory only, so Home asks again) | 3 | 7 |
| Desktop 1440 cold: all requests, bytes, first Home render, CLS | 20, 2,000,640 B, 188 ms, 0.030 | 29, about 2.0 MB, 168–365 ms (median 188), 0.025–0.034 |
| Desktop 1440 reload | 19, 8,598 B, 29 ms, 0 | 23, 15,684 B, 20–32 ms, 0.010 |
| Mobile 390 cold | 21, 2,000,797 B, 139 ms, 0 | 28, about 1.9 MB, 158–225 ms (median 176), 0 |
| Mobile 390 reload | 19, 8,598 B, 21 ms, 0 | 22, 15,557 B, 21–48 ms (median 21), 0 |
| JavaScript bundle (gzip) | 954.49 kB (269.59) | 987.90 kB (280.40) |
| CSS (gzip) | 313.08 kB (61.41) | 318.05 kB (62.30) |

For a new account each Home answer is under 400 B. The slowest cold run was the first in a new browser profile.

A server-side request log, with four accounts opening Home, leaving and returning, recorded only `GET` requests and `OPTIONS` preflights, every groups request with `presets=false`, and no provider attempt. Afterwards the database held no rooms for the two accounts that had none, and no new Relax sessions or matches.

## Tests

- `frontend/tests/home.test.js` (12): previews, recent conversations, favourites, game and group trimming, Relax, scrapbook, journal, reflections (midnight, 42-day cycle, language fallback), greeting, featured rotation and eligibility, cache freshness, sharing, forgetting, clearing and aborting.
- `frontend/tests/interactions.test.js` (13 new, 1 rewritten, 1 renamed). Covers:
  - favourites across tabs and from a stale tab;
  - unavailable favourites;
  - privacy at once and from another tab;
  - groups without presets, `?group=` and a deleted group;
  - exact match and session resume with nothing created;
  - sending, failed and unread states, the voice label once, and the right thread;
  - the request list, no writes, cache reuse and invalidation;
  - the diary calendar only when shown, and the diary line never presenting one month of counts as the whole history;
  - the summaries loading under StrictMode;
  - partial failure and retry;
  - an account switch with a late answer held back;
  - an unknown `?game=`.
- `frontend/tests/state.test.js`: the new preference defaults.
- `backend/tests/test_group_chats_api.py::test_listing_without_presets_creates_nothing_and_group_chats_still_makes_them`.

Results on this branch:

- frontend 530 passed;
- backend 3,630 passed with `-W error`;
- offline evaluation tests 383 passed;
- PostgreSQL smoke (5 files on a disposable PostgreSQL 18 cluster) 52 passed, 3 runs;
- build succeeds;
- `git diff --check` clean.

Stockfish isn't installed locally, so the Chess Engine job must pass in CI. It did on [pull request #7](https://github.com/NJ018/saathi/pull/7) ([run 51906048611](https://github.com/NJ018/saathi/actions/runs/51906048611): 19 passed), with Backend Tests (3,630) and Frontend Tests and Build (530, JavaScript 987.90 kB).

## Browser verification

Measured in headless Chrome with an offline backend and Vite preview on separate local ports, a disposable SQLite database and checkpoint file, and synthetic `@example.invalid` accounts (adult with games, Relax and groups; under 18; new; Hindi):

- 1440, 1280, 1024, 820, 768, 390, 360 and 320 px, light and dark: no horizontal overflow, no page errors.
- All 17 Home links landed on the right screen and record. The featured link opened "Set up Would You Rather". Opening the diary saved nothing.
- Both privacy choices, on and off.
- New account: no Pick up section, the first-entry prompt, and no rooms created.
- Under 18: no Partner or Love Talk.
- Hindi: the greeting and reflection in Hindi with `lang="hi"`.
- One section failing, offline, and Try again.
- An account switch in the same tab showed only the second account's summaries.

The check found one bug, fixed before the final screenshots: in dark mode an unread preview's text was hard to read.

Final checks after the owner's approval, on the final build:

- Under the Vite development server (StrictMode): every section loaded, and a return within a minute asked for nothing.
- Back, forward and refresh after a saved game, the featured game and a group link: each went back to Home and reopened the same match, Play Together's library (no setup reopened) or Group Chats. No match was created.
- Resume on a Relax session opened the Resume card and sent no write. **Write about this** opened My Diary with the prompt and saved nothing.
- The under-18 account following the adult's group link saw "This group no longer exists" and asked nothing about that room. The adult's match link showed "This match isn't available", and `?game=love-talk` showed Love Talk's age explanation.
- Unknown `?game=`, Memory Lane `?item=` and Settings `?section=` values opened their screens safely.
- The new account's Home created no rooms; opening Group Chats then made its four presets. A bare address still opens Chats.

### Final review

The review before the pull request found and fixed two problems. Both now have tests:

- `main.jsx` renders under StrictMode, whose development remount ran App's cleanup and closed the cache for good, leaving every server section loading under `npm run dev`. Neither the production preview nor the jsdom tests mount twice, so it had been missed. `clear()` now leaves the cache usable.
- The diary line could show a device date as "Last entry" while the cloud held a newer one from an earlier month. It now says which entries it covers.

One test was renamed from "read-only summaries" to "only GET requests", because the current Relax session request can save a timer's progress.

### Manual testing

For a scratch preview, listen on 127.0.0.1 only. Browsers share cookies between ports on `localhost`, so a session cookie set for a preview (`saathi_session`) is also sent to, and replaces, the session of any other JoySide AI running on `localhost`. Use a separate browser profile or a private window. The verification's servers were stopped and its synthetic accounts, sessions and records were never in the repository.

26 screenshots are kept outside the repository ([where](HANDOFF.md#home-dashboard)).

## Known limitations

- The Hinglish and Hindi greetings and reflections need a native speaker's review.
- The cloud journal line reads this month's counts only, so it can't name a cloud entry from an earlier month ([the diary line](#the-diary-line)).
- Favourites and the two privacy choices are per device, like every other preference.
- `GET /relax/sessions/current` can save a session's timer progress when Home opens, as Relax Together does.

Follow-ups, none of them a regression:

- a native speaker's review of the Hinglish and Hindi greetings, reflections and Settings labels;
- Safari, Firefox, a real phone and a screen reader;
- the bundle's size (the existing chunk-size warning);
- small layout shifts as sections arrive (CLS up to 0.034, desktop cold);
- Chats' sidebar still shows "Voice note · Voice note" for an untranscribed voice note, outside this task's scope.

## Resumable manifest

| Phase | Scope | Status |
| --- | --- | --- |
| A | Audit and proposal | Done 2026-12-26; approved with decision 3 changed |
| B | Browser baseline; selectors, hooks, cache, account isolation, section states; `presets=false` | Done 2026-12-26 |
| C | Recent chats, favourites (Settings and Home), privacy choices, groups and `?group=` | Done 2026-12-26 |
| D | Saved games, `?game=`, Relax open and last completed, six shortcuts, featured game, reflections | Done 2026-12-26 |
| E | Coming up and the diary line | Done 2026-12-26 (mood week line dropped by decision 8) |
| F | Empty and error states, responsive and dark mode, accessibility | Done 2026-12-26 |
| G | Full regression, browser verification, measurements, docs | Done 2026-12-26 |
| Final | Review, StrictMode and diary-line fixes, history and side-effect checks, final measurements; commit and pull request | Done 2026-12-26 |
| Merge and cleanup | [Pull request #7](https://github.com/NJ018/saathi/pull/7) merged; preview servers stopped; worktree and branch removed | Done 2026-12-26 |

## Merge and cleanup

- **Merge.** [Pull request #7](https://github.com/NJ018/saathi/pull/7) was merged into `main` as `60923e8`, a merge commit like the earlier pull requests. It carried `9bbad2b` (the implementation) and `95733e2` (the docs recording the pull request and CI run). CI passed all three jobs on both pull-request runs and on `main` ([run 51907391338](https://github.com/NJ018/saathi/actions/runs/51907391338)): Backend Tests 3,630, Frontend Tests and Build 530 (JavaScript 987.90 kB), Chess Engine 19.
- **Cleanup**, approved by the project owner ("Home Dashboard — Final Cleanup and Documentation Handoff"):
  - Checks came first: every commit on the branch was in `origin/main`, `main`'s files matched the branch's last commit, and the worktree had no changes, stash or Git exclude entries.
  - The scratch preview servers were stopped by process ID after their identity was confirmed.
  - The worktree's `frontend/node_modules` link to the main checkout's was removed, leaving its target alone. Then the worktree was removed without `--force`, and `feature/home-dashboard` was deleted with `git branch -d` and on GitHub.
  - This record went in through a documentation-only pull request.
- **Screenshots.** The 26 verification screenshots and their README, with synthetic data only, stay outside the repository ([where](HANDOFF.md#home-dashboard)).

Next: the follow-ups above. To update a checkout to this code, see [HANDOFF](HANDOFF.md#home-dashboard). A backend running code from before `60923e8` ignores `presets=false`, so restart it before opening Home.
