# Rebranding: Saathi to JoySide AI

Requested by the project owner on 27 December 2026 ("Complete Product Rebranding — Saathi to JoySide AI"). Built on `feature/joyside-ai-rebranding` from `main` at `90b3d8d`, committed as `5d45819` and merged into `main` as `23a841d` through [pull request #17](https://github.com/NJ018/saathi/pull/17) on the owner's request. Not deployed. The GitHub repository and the local folders keep their names.

| | |
| --- | --- |
| Previous brand | Saathi |
| Display name | **JoySide AI** |
| Short name | JoySide (only where the layout needs it; nothing needed it so far) |
| Identifier for new brand assets and files | `joyside-ai` |

JoySide AI presents itself as a friendly, emotionally supportive AI companion platform where people talk, play, reflect and relax with their AI companions. It makes no medical or therapeutic claim. The existing "Not a substitute for professional care" wording stays.

## What changed for people using it

**Interface.** Every place the app named itself now says JoySide AI:
- the landing page, sign-in, onboarding, the sidebar and mobile navigation, and Home;
- Chats, Play Together, Group Chats, My Diary, Mood Insights, Memory Lane and Relax Together;
- Settings with About and Help, and the deferred Voice Lounge;
- the account deletion status page;
- loading text, empty states, errors, dialogs, accessibility labels and tab titles (`<screen> | JoySide AI`).

Design, colours, themes, illustrations, animation, typography and layout are unchanged. The brand mark keeps its leaf; only the word beside it changed, and "JoySide AI" fits at every width checked, down to 390 px.

**Wording that changed beyond the name:**
- **The landing button.** "Find your Saathi" played on the old name (*saathi* means companion), so it's now "Find your companion".
- **The About description.** It now reads "JoySide AI is an AI companion platform where you can talk, play, reflect and relax with your AI companions."
- **Restoring a diary backup.** The text adds "(backups made when the app was called Saathi work too)".

**Downloads.** New files are named `joyside-ai-…`:
- the diary, mood and scrapbook backups and the saved details;
- the cloud diary and mood copies;
- the device, server and account exports;
- unreadable-data copies;
- Chess PGNs, whose `Site` tag is also "JoySide AI".

What's inside each file is unchanged, format identifiers included ([preserved](#preserved-technical-identifiers)).

**Metadata** ([index.html](../frontend/index.html)):
- the title, and a description that makes no clinical claim;
- the `application-name` and Apple web-app title;
- light and dark `theme-color`, using the app's own background colours;
- Open Graph site name, title and description;
- a summary Twitter card;
- the new favicon.

No `og:url` or `og:image` was added: there's no production domain yet, and no social image. There's no web app manifest, as before.

**Assets:**
- **Favicon.** [favicon.svg](../frontend/public/favicon.svg) is the existing leaf mark, unchanged, and works on light and dark tabs. It isn't a new logo design.
- **Landing illustration.** The landing page showed a crop of a design mock-up whose full image says "Saathi" many times. It now serves exactly the visible crop ([landing-hero.png](../frontend/public/images/landing-hero.png), 404×391 px), so the page looks identical and no old-brand image is served. The original moved to [frontend/art/reference/](../frontend/art/reference/), unserved, as a design record.

**Backend messages:**
- the FastAPI title and description;
- user-facing errors: busy, unavailable, reload, usage capacity, mood and group errors;
- the account deletion notices;
- the story-check refusal;
- the Chess level "JoySide AI's strongest play".

## Companions

Changed:
- **[base_rules.md](../backend/app/personas/prompts/base_rules.md)** now opens: "You are an AI companion on JoySide AI, an app for everyday emotional support, not an essay writer. If someone asks what app this is, it's JoySide AI; otherwise don't mention the app's name." It used to say "You are Saathi, …". The persona is still who the companion is; the app is where it lives.
- **The group contract, story writer and story reviewer prompts, and the game, Relax Together and Mood Insights context lines,** say JoySide AI. So do the "who is who" records, 20 Questions and the dependency guidance ("someone or something in their life beyond JoySide AI").
- **In group chats,** the app's own safety messages appear to the model as "JoySide AI" lines; they were "Saathi" lines.
- **The dependency checks** read "joyside" and "joyside ai" in what people and companions write, as well as "saathi", which they still recognise: people may use the old name, and it is also the Hindi word for companion.

Unchanged:
- the nine companions, their names, personas, relationships, emotional behaviour and language adaptation;
- memory behaviour;
- crisis and dependency protections;
- fixed crisis replies (they never named the app);
- models and graph structure.

Users' existing conversations, checkpoints and saved details are not rewritten. Where a user or companion said "Saathi" before, it stays as they said it.

Not verified live: how the real model now answers "what app is this?", and whether it mentions the name more than it should. Offline tests and evaluations use scripted models. A short live check, with approval, would settle it.

## Preserved technical identifiers

These keep `saathi` on purpose. Each is pinned by a test ([brandCompatibility.test.js](../frontend/tests/brandCompatibility.test.js), [test_brand_compatibility.py](../backend/tests/test_brand_compatibility.py)), so an accidental rename fails CI.

| Identifier | Where | Why it stays |
| --- | --- | --- |
| `__Host-saathi_session` (`saathi_session` over HTTP) | Session cookie | Renaming it signs everyone out |
| `X-Saathi-Account`, `X-Saathi-Deletion-Token` | API headers | Older tabs and the status page send them |
| `saathi_*:<account>` | Browser storage: preferences, chats and their deletion markers, diary, drafts, moods, scrapbook, Relax, name, backups, the removal marker, the navigation state, the deletion status token | Renaming hides people's saved chats, diaries, moods and scrapbooks |
| `saathi-diary:`, `saathi-moods:`, `saathi-relax:`, `saathi-groups:`, `saathi-memory:` channels, `saathi-session-changed` event | Cross-tab messages | Tabs on the old and new version must still hear each other |
| `saathi-diary`, `saathi-moods`, `saathi-scrapbook`, `saathi-saved-details`, `saathi-device-export`, `saathi-account-export`, `saathi-server-export` | `format` fields inside backups and exports | Imports check them; old files must keep importing |
| `saathi_thread`, `saathi_generation`, `saathi_crisis` | LangGraph checkpoint metadata | Stored with every remembered conversation |
| `saathi-account:<id>` | Fence lock key | Every process must take the same lock |
| `saathi-session:` | Session handle derivation | Handles shown to open tabs stay valid |
| `"saathi"` usage meter provider | `provider_usage_daily` rows | Today's counters keep counting |
| `.saathi-ledger`, `saathi-ledger-genesis:`, `/var/lib/saathi/ledger/deletions.log` | The deletion ledger's marker, chain anchor and bound path | Changing any of them breaks verification of every existing ledger and its database binding |
| `SAATHI_ENVIRONMENT`, `SAATHI_OFFLINE`, `SAATHI_DOMAIN`, `SAATHI_*` | Environment variables | Existing configurations and CI |
| `saathi.db`, `checkpoints.db`, `saathi_test` | Database files and test database | Existing local data |
| Compose project `saathi`, volumes `saathi-deletion-ledger`, `saathi_caddy_data`; images `saathi-backend`, `saathi-web`; container user `saathi`; `saathi-prodtest*` | Deployment | Renaming the project or volume orphans certificates and the ledger |
| `saathi.caddy`, snippet `(saathi)` | Caddy configuration | Internal only |
| The `saathi-frontend` package name | `frontend/package.json` and its lockfile | Internal only |
| The `Saathi` React component in `App.jsx` | Code | Internal only; users never see it |
| The `saathi/` folder | An unused Vite starter | Not part of the app |
| `https://github.com/NJ018/saathi` | Repository and every docs link | [Not renamed](#renaming-the-github-repository) |

No database migration, data rewrite or new dependency was needed.

## Compatibility

Tested:
- **Sessions:** an existing session cookie keeps working, offline and through Caddy in the container test.
- **Browser data:** a chat saved under `saathi_chats:<account>`, as an older version leaves it, still shows after the rename (browser check).
- **Backups:** a diary or scrapbook backup with the old `format` imports (frontend test).
- **Mixed versions:** a tab on either version reads and writes the same keys and hears the same channels. No key or channel name changed.
- **Exports:** new files have new names but the same contents, so anything that reads exports by content keeps working.
- **Deletion ledger:** the marker, genesis string, path and binding are unchanged, so existing ledgers still verify. The container test's ledger checks pass.

Not affected: checkpoints, usage counters, the Compose project, volumes and every environment variable keep their names.

## Remaining old-name references

All are intentional:
- **Preserved identifiers:** the table above. About 770 of them across code, tests, CI and docs.
- **Historical records:** past entries in [CHANGELOG.md](CHANGELOG.md), [DECISIONS.md](DECISIONS.md), the [handoff](HANDOFF.md)'s history and the project status history, the live-evaluation reports (`*_LIVE_EVAL.md`, [backend/eval/README.md](../backend/eval/README.md)), quoted approvals and the image-generation prompts in [frontend/README.md](../frontend/README.md). They record what happened under the old name.
- **The Hindi word *saathi*:** in quiz questions ("jeevansaathi"), gendered-language rules ("tumhari saathi") and the identity patterns.
- **Notes about the rename:** in the README, `AGENTS.md`, the diary restore text and this file.
- **Test fixtures:** companions saying "Main Saathi hoon" in the Hindi gender-agreement tests, "my only friend is Saathi" in the dependency tests, and `saathi.example.com` and `saathi-test` in tests.

Needing further work: none in code. The external items follow.

## External configuration still required

None of these have been changed; each needs the owner. Copy-ready text is in the [appendix](#supabase-email-text).

| Where | What |
| --- | --- |
| Supabase › Authentication › Email templates | Subject and body of **Magic link or OTP** and **Confirm sign up**: replace Saathi with JoySide AI (the code must stay `{{ .Token }}`) |
| Supabase › Authentication › SMTP | Sender name "JoySide AI". The sender address waits for a domain and mailbox; none is invented here |
| Supabase › Project settings | Project display name (internal; optional) |
| Supabase › Authentication › URL configuration | Unchanged unless the public domain changes; then update the site URL and allowed redirects |
| Groq and ElevenLabs dashboards | API key and project labels (optional, internal) |
| Production host | The domain in `deploy/.env` and `CORS_ORIGINS`, when one is chosen |
| Store, social and support channels | None exist yet; none are invented |
| GitHub | The repository name, if wanted ([below](#renaming-the-github-repository)) |

### Supabase email text

- **Subject:** `Your JoySide AI code`
- **Sender name:** `JoySide AI`
- **Body:**

```html
<h2>Your JoySide AI code</h2>
<p>Enter this code in JoySide AI to sign in, or to confirm it's you:</p>
<p style="font-size: 24px; letter-spacing: 4px;"><strong>{{ .Token }}</strong></p>
<p>The code expires soon and works once. If you didn't ask for it, you can ignore this email: nobody can use it without access to your inbox.</p>
```

The same email carries every code: signing in, and the confirmation Settings asks for before a data download, signing out other sessions, deleting server context or deleting the account (`create_user: false`, so Supabase sends the **Magic Link** template). It was worded for sign-in only until 28 December 2026.

Use this for both **Magic Link** and **Confirm signup**, in the dashboard (Authentication › Emails › Templates) or with [deploy/supabase/update_email_templates.py](../deploy/supabase/update_email_templates.py).

**What the script does.** The owner runs it from their own terminal with a personal access token from `supabase.com/dashboard/account/tokens`. It sets exactly the text above through the Supabase Management API (`GET` and `PATCH /v1/projects/{ref}/config/auth`):
- **Without `--apply`** it only reads, and shows the current templates beside the new ones.
- **With `--apply`** it asks for the project ref to be typed. It then backs up the four template fields to a private file (mode 0600; Git ignores it), updates them, and checks that Supabase returns what was sent.
- **`--restore`** puts the backup back.
- **`--sender-name "JoySide AI"`** renames the sender too, with custom SMTP only.

**What it guards against:**
- It never prints or stores the rest of the auth configuration, which may hold secrets, or the token.
- It refuses a body without `{{ .Token }}`, or with a sign-in link.
- It explains a refused token, a wrong project ref and Supabase's `entitlement_required`. On the Free plan, projects created on or after 3 June 2026 can't change templates while they use the built-in email service; custom SMTP or a paid plan comes first.

**Testing.** [test_supabase_email_templates.py](../backend/tests/test_supabase_email_templates.py) runs it offline against a stand-in API. It has not been run against a live project.

## Logo assets

No new logo was designed: the leaf mark is unchanged and the wordmark is set in the app's existing serif. If a dedicated logo is wanted later, it needs the owner's approval, and these sizes:

| Asset | Format and size | Used for |
| --- | --- | --- |
| Wordmark | SVG (with a PNG fallback at 2×), on transparent, in light and dark versions | Header, emails, documents |
| App icon | 180×180 PNG (Apple touch icon), 192×192 and 512×512 PNG (manifest; 512 maskable) | Home-screen shortcuts, a future web app manifest |
| Favicon | SVG (current), plus a 32×32 PNG or ICO for older browsers | Browser tabs |
| Social image | 1200×630 PNG, under 1 MB | `og:image` once there's a domain |

## Renaming the GitHub repository

The repository stays `NJ018/saathi` until the owner decides otherwise. If it becomes, for example, `NJ018/joyside-ai`:
- **Links and remotes.** GitHub redirects the old URLs and Git remotes, until a new repository takes the old name. Update `origin` in each checkout anyway (`git remote set-url origin …`).
- **Actions.** They keep working, with the same workflow file and job names. Required checks are by job name, so branch protection is unaffected.
- **Docs.** The many `github.com/NJ018/saathi/...` links in the docs keep working through the redirect. Rewrite them only in current docs, never in historical records.
- **Integrations.** Anything that names the repository, such as deploy keys, a future deploy workflow, webhooks or the Supabase GitHub integration (the "Supabase Preview" check), may need reconnecting.
- **Local folders.** The checkout's folder name (`saathi`) is independent of the repository name, and renaming it doesn't move the databases inside it.

## Verification

27 December 2026, in the worktree, offline, with synthetic data:

| Check | Result |
| --- | --- |
| Backend, `-W error` | 3,865 passed: 3,857 before, plus the 7 compatibility tests and 1 new dependency case |
| Offline evaluations (11 files) | 383 passed |
| PostgreSQL smoke (8 files, disposable PostgreSQL 18.6) | 70 passed in each of 3 runs |
| Chess engine (real Stockfish 19) | 19 passed |
| Frontend | 580 passed (576 before, plus 4 compatibility tests) |
| Production build | Passed; JavaScript unchanged in size apart from the text (795.20 kB main chunk, the usual size warning) |
| Container test, `bash deploy/tests/run.sh` | 101 of 101: 66 container checks and 35 browser checks, through Caddy with the production images |
| Screenshots | 18 at 1440 px and 390 px, light and dark: every screen, the sign-in dialog, Settings and the status page (kept outside the repository) |
| Documentation links | 0 broken |
| `git diff --check` | Clean |
| CI | [run 52105215376](https://github.com/NJ018/saathi/actions/runs/52105215376) on the pull request and [run 52107984459](https://github.com/NJ018/saathi/actions/runs/52107984459) on `main` at `23a841d` passed all five jobs: Backend Tests 3,865, Frontend Tests and Build 580 and the build, Chess Engine 19, PostgreSQL Smoke 70, and Containers 101 of 101 with amd64 images |

The new browser checks (13) cover:
- the landing title, description and favicon;
- each of the nine screens' titles, with no "Saathi" in their visible text;
- the status page;
- a chat saved under the old browser key still showing.

Not verified:
- the live model's answers about the app's name;
- real sign-in emails, which need the Supabase template change;
- Safari, Firefox and a real phone.
