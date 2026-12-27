# Continuous integration

[ci.yml](../.github/workflows/ci.yml) checks every change to `main` on GitHub Actions. It tests and builds; it doesn't deploy. Its [first run](https://github.com/NJ018/saathi/actions/runs/48578106749) passed on 10 December 2026.

## What runs

| Job (and check name) | Steps | Runtime | Time limit |
| --- | --- | --- | --- |
| **Frontend Tests and Build** | `npm ci`, `npm test`, `npm run build` in `frontend/` | Node.js 24 | 10 minutes |
| **Backend Tests** | The [hash-checked install](#python-installs), `python -m pip check`, `python -m pytest -q` in `backend/` | Python from [.python-version](../backend/.python-version) (3.13) | 15 minutes |
| **Chess Engine** | The hash-checked install, Stockfish with [install_stockfish.sh](../backend/scripts/install_stockfish.sh), then `python -m pytest -q tests/smoke_chess.py` in `backend/` | The same Python | 10 minutes |
| **PostgreSQL Smoke** | A `postgres:18.7-alpine` service container (pinned by digest, trust authentication, no password), the hash-checked install, the PostgreSQL 18 client tools from the PostgreSQL apt repository, then `python -m pytest -q tests/smoke_postgres*.py` | The same Python | 15 minutes |
| **Containers** | `uv lock --check` and a comparison of both requirement exports with `uv.lock` (uv 0.13.7 pinned by digest), a syntax check of every script in `deploy/ops` and `deploy/tests`, then `bash deploy/tests/run.sh`: both production images, the production-like stack, the smoke test, the browser check through Caddy, and the operations scripts run for real (an update with `deploy.sh`, a backup, a restore drill, a rollback and a refused one) ([local container testing](DEPLOYMENT.md#local-container-testing)) | Node.js 24, Docker, the runner's Chrome | 30 minutes |

- **When.** Pull requests into `main`, pushes to `main`, and **Run workflow** on the Actions tab.
- **Jobs are independent.** Each reports its own result, and any failing step fails its job. Chess Engine [first passed](https://github.com/NJ018/saathi/actions/runs/48651812892) on 11 December 2026. It downloads Stockfish from GitHub and checks its SHA-256, so don't make it a required check: a failed download isn't a fault in the code. Backend Tests covers Chess without Stockfish. PostgreSQL Smoke and Containers (on `main` since `73d552f`; both [passed](https://github.com/NJ018/saathi/actions/runs/52082033657) on their first run, 27 December 2026, and on `main` in [run 52086567346](https://github.com/NJ018/saathi/actions/runs/52086567346)) download images and packages too, and stay unrequired until they have been stable for a while.
- **Superseded runs.** A new push to a pull request cancels the run it replaces. A run on `main` is left to finish, though only the newest one waits behind it.
- **Caches.** npm's is keyed on `package-lock.json`, pip's on `requirements*.txt`. They are separate, and a pull request can't write to the one `main` uses.
- **Versions.** All jobs use `ubuntu-24.04`. Node 24 is the LTS used in development; `jsdom` needs 22.22, 24.15, 26 or newer. The backend needs Python 3.13.
- **No network in backend tests.** `tests/conftest.py` turns on [offline mode](ARCHITECTURE.md#offline-mode), so a test that tried to reach Groq, ElevenLabs or any other host fails before anything is sent, SDK retries included. The workflow holds no secrets. Downloading Stockfish happens in its own step, outside the tests.
- **Not covered.** [saathi/](../saathi/) is an unused starter. The live evaluation (`python -m eval.run --live`) uses paid quota and is never run here; its 143 offline scenarios are part of the backend tests.

## Security and isolation

- **No secrets.** The workflow uses none, so pull requests from forks are safe to test. Don't add `secrets.*` or `pull_request_target` to it: that would hand credentials to code nobody has reviewed. Put deployment in a separate workflow that runs after merge.
- **Least privilege.** The token can only read the repository, and isn't left on disk for later steps. Actions are GitHub's own, pinned to a full commit, with the version in a comment.
- **Public logs.** The repository is public, so anyone can read the logs. Use made-up people and messages in tests.
- **No real services.** [conftest.py](../backend/tests/conftest.py) blanks provider and Supabase credentials and points the app at a database that can't be opened, so a developer's `backend/.env` has no effect on the tests. A test that tries to reach another machine fails, even if the app handles the error. [test_isolation.py](../backend/tests/test_isolation.py) checks all of this. Frontend tests replace `fetch`.

## Release workflow

[release.yml](../.github/workflows/release.yml) is separate from CI, and runs only when someone with write access starts it (Actions › Release › Run workflow) with the full SHA of a commit on `main` whose CI passed. It runs the same container test, then publishes the tested images to GitHub's container registry as `ghcr.io/nj018/joyside-ai-backend:<sha>` and `joyside-ai-web:<sha>` ([releases](DEPLOYMENT.md#releases)).
- **No repository secret.** It logs in to the registry with the run's own token, which this job may use to read Actions results and write this repository's packages, nothing else.
- **Approval.** It runs in the `release` environment; add yourself as its required reviewer.
- **It deploys nothing.** An operator deploys a release on the host with `deploy/ops/deploy.sh <sha>`.
- **Not run yet**: GitHub offers a workflow only once it's on `main`.

## When a check fails

1. Open the failed check from the pull request and read the first red step. Test names and assertions are at the end of its log.
2. Run the same commands locally:

   ```sh
   cd frontend && npm ci && npm test && npm run build
   cd backend && python -m pip install --require-hashes --no-deps -r requirements-build.txt \
     && python -m pip install --require-hashes --no-deps --no-build-isolation -r requirements-dev.txt \
     && python -m pip check && python -m pytest -q
   ```

3. If it passes locally, check these:
   - **File names.** Linux is case-sensitive and macOS isn't, so `import "./Button"` fails for `button.jsx`.
   - **Uncommitted files.** `git status` shows anything the run couldn't see.
   - **Python packages.** Every version is locked in `uv.lock` and installed by hash, so CI installs exactly what the lock says. A "hash mismatch" or "Containers: the export differs" failure means a requirements file wasn't regenerated after `uv lock` ([Python installs](#python-installs)).
   - **"this test tried to reach …".** The test calls a real service. Use the `fake_models` or `local_client` fixture, or replace the client.
   - **"unable to open database file".** The test needs the `local_client` fixture.
4. Use **Re-run failed jobs** only for a failure outside the code, such as a download error. A test that passes on a second try is a bug to fix: it's usually waiting on the clock, or checking something before the app has finished updating.

Never skip or loosen a test to make a check pass.

## Protecting main

Not set up yet. GitHub only offers checks it has seen, and it has now seen the two to require.

**Before turning this on:** it stops direct pushes to `main`, including the owner's. Every change then goes through a pull request.

1. Go to **Settings → Rules → Rulesets → New ruleset → New branch ruleset**.
2. Name it `Protect main`, set **Enforcement status** to **Active**, and leave the bypass list empty.
3. Under **Target branches**, add **Include default branch**.
4. Select these rules:
   - **Restrict deletions**
   - **Require a pull request before merging**, with required approvals at **0**. GitHub doesn't let you approve your own pull request, so 1 would block a sole maintainer. Raise it when someone else joins.
   - **Require status checks to pass**, with **Require branches to be up to date before merging**. Add `Frontend Tests and Build` and `Backend Tests`, choosing **GitHub Actions** as the source.
   - **Block force pushes**
5. Select **Create**, then open a pull request with a failing test and confirm it can't be merged.

Two more settings are worth changing under **Settings → Actions → General**: set workflow permissions to **Read repository contents**, and require actions to be pinned to a full-length commit SHA.

The job names are the required checks. Renaming a job, or adding a `paths` filter to the workflow, leaves pull requests waiting for a check that never arrives.

## Cost

Nothing at present: standard runners are free for public repositories. If the repository becomes private, runs draw on the account's included Actions allowance, at about four minutes each: on 11 December the jobs took 42 seconds, 1 minute and 1 minute 45 seconds, and GitHub rounds each job up to a whole minute ([billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions)). Tests call no paid provider either way.

### Python installs

Every Python install in CI checks each file against `uv.lock`'s hashes:

```sh
python -m pip install --require-hashes --no-deps -r requirements-build.txt
python -m pip install --require-hashes --no-deps --no-build-isolation -r requirements-dev.txt
```

`requirements.txt` and `requirements-dev.txt` are exports of `uv.lock` (`uv export --frozen --no-emit-project [--no-dev] --format requirements-txt`). `requirements-build.txt` pins `setuptools` by hash, because `chess` is published only as source, and `--no-build-isolation` builds it with that copy instead of downloading an unpinned one. The Containers job fails if the lock no longer satisfies `pyproject.toml`, or if either export differs from the lock. After changing a dependency, run `uv lock`, then both exports, from `backend/`.

## Known limitations

- Backend Tests use SQLite. PostgreSQL is covered by PostgreSQL Smoke, and real browsers by the Containers job's browser check (Chrome only). Live email, AI and voice are not covered.
- The Containers job builds linux/amd64 images; arm64 was tested only on the development machine. Its browser check uses the runner's Chrome only.
- Pinned actions and pinned images don't update themselves.

## Possible next steps

In rough order of value. None is set up.

| Addition | How it would fit |
| --- | --- |
| Dependency updates and vulnerability scanning | Dependabot for npm, pip and pinned actions; `npm audit` and `pip-audit` as a weekly job rather than a merge requirement. |
| Secret scanning | GitHub's secret scanning and push protection, in the repository settings. |
| ESLint, Ruff and type checking | Start by reporting only, fix or baseline what they find, then require them. |
| Test coverage | `pytest-cov` and Node's `--experimental-test-coverage`. Report first; set a floor once the numbers are known. |
| Playwright | A separate job against a built frontend and a scratch backend, with fake providers. |
| Container scanning | Scan the two images the Containers job builds (for example with Trivy or Grype), reporting first. |
| Live AI evaluation | A separate, manually started workflow using a protected environment with a required reviewer, a spending cap and its own key. |
| Staging and production deployment | A separate workflow on `main` after CI passes, using protected environments, with the migration as its own step. |
