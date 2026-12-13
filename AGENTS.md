# Saathi development instructions

## Permanent rules

1. Read [PROJECT_STATUS.md](docs/PROJECT_STATUS.md) and [HANDOFF.md](docs/HANDOFF.md) before starting a new task. Read the other project documentation when relevant.
2. Never remove or rewrite existing working functionality unnecessarily.
3. Inspect existing components, helpers, tests, and API contracts before creating new ones.
4. Maintain the existing UI design, coding conventions, and architecture.
5. Preserve backward compatibility wherever possible. Treat account IDs, persona aliases, history keys, cookie behavior, and browser storage keys as data contracts.
6. Never expose, overwrite, or commit environment secrets or API keys. Use the tracked `.env.example` files as the configuration reference. Keep credentials and user data out of logs, fixtures, documentation, and handoff notes.
7. Run relevant tests, linting, type checking, and build verification after implementation. Report which checks ran and any unavailable checks.
8. Update relevant documentation after completing each significant feature. Record important changes in [CHANGELOG.md](docs/CHANGELOG.md) and architectural choices in [DECISIONS.md](docs/DECISIONS.md).
9. Update [HANDOFF.md](docs/HANDOFF.md) with unfinished tasks, known bugs, next steps, and validation results.
10. Ask for approval before destructive changes, major architectural changes, or database migrations.
11. Keep documentation concise, accurate, and synchronized with the codebase.
12. Never claim a feature is implemented without verifying it in source code. Distinguish tested behavior, source-reviewed behavior, and plans. State explicitly when a live integration is unverified.

## Working in this repository

- Use [frontend/](frontend/) for the React app and [backend/](backend/) for FastAPI. The separate [saathi/](saathi/) directory is an unused Vite starter.
- Reuse the shared layout, companion eligibility, API client, and voice capture code. Preserve Saathi’s warm palette, serif headings, realistic companion portraits, responsive navigation, and accessibility conventions.
- Preserve authentication and account scoping for private data. Keep character histories separate and preserve the difference between browser history, server conversation checkpoints, and consented saved details.
- Build new backend features as router, schema, service and repository modules using `app/api/deps.py`. Scope every private query by the signed-in account. Make schema changes only through reviewed Alembic revisions ([migrations](docs/DATABASE.md#migrations)).
- Preserve the turn contract: every chat request carries a client `turn_id`, retries reuse it, the server replays answered turns and allows one turn per thread (`app.services.turns`), and browser messages keep their `turnId`/`status`/`failure` fields. Return complete, checked replies (no unchecked streaming).
- Reserve budget through `app.services.usage` before any new Groq or ElevenLabs call. Never log message, transcript, diary, mood or saved-detail content.
- Game rules, computer moves (companions' quiz answers included) and results come only from the engines in `backend/app/games/`. Never let a model change a board, choose an authoritative move or decide a result, and keep core gameplay free of provider calls. Clients send only the intended move. Don't show players Table talk message counts or limits. In Truth or Dare, moves still make no provider call: each companion line comes from `/speak` as a budgeted chat turn, and the match's conversation is erased when it ends ([Truth or Dare](docs/TRUTH_OR_DARE.md)). Would You Rather works the same way, with one exception: each companion's side comes from its own chat turn (`selected_option`), accepted only as A or B for the round and try asked for, never guessed, and hidden until every choice is in. It decides no result. Ending the match erases every individual choice ([Would You Rather](docs/WOULD_YOU_RATHER.md)).
- Pace companions' turns and lines in the browser only, as Ludo ([ludoPace.js](frontend/src/lib/games/ludoPace.js)), Chess and Would You Rather (`CHOICE_PACE`) do. The server answers at once and never sleeps, and pacing makes no request and never changes a move, choice or result. Vary pauses by step or line number through `vary`, not `Math.random`, so tests stay predictable and can shorten them. Skipping or moving on shows whatever is waiting at once, a pause holds it, and leaving or restarting drops the timer.
- Keep quiz answers on the server. Send a question with its choices only, and reveal the answer, everyone's choices and companions' plans only after the question closes. Timed games take deadlines from the server's clock, never the browser's. Data that decides results, such as the quiz banks, lives beside its engine in `backend/app/games/<game>/`, never in `frontend/public/`. Exclude a bad question in `review.json` rather than editing a bank, and keep question history in saved matches unless a migration is approved ([Quiz Battle](docs/QUIZ.md)).
- Keep unfinished features visibly labelled as previews. Keep user-entered diary and mood text out of companion requests unless an explicit sharing action is implemented and authorized.

Run `npm test` and `npm run build` from `frontend/`. Run `python -m pytest -q` from `backend/` using its development environment (`backend/.venv` has no pytest; the [validation baseline](docs/HANDOFF.md#validation-baseline) has a command that works without changing it). GitHub Actions runs the same checks on pull requests and `main` ([CI](docs/CI.md)); tests must need no credentials or network, and the workflow must stay free of secrets. Check the run after a push. Never skip or loosen a test to make it pass, and keep the names of the two jobs branch protection will rely on, `Frontend Tests and Build` and `Backend Tests`. The active application has no configured lint or type-check command. See the [README](README.md) for setup and [project status](docs/PROJECT_STATUS.md) for the latest results.
