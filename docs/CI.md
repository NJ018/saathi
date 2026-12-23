# Continuous integration

[ci.yml](../.github/workflows/ci.yml) checks every change to `main` on GitHub Actions. It tests and builds; it doesn't deploy. Its [first run](https://github.com/NJ018/saathi/actions/runs/48578106749) passed on 10 December 2026.

## What runs

| Job (and check name) | Steps | Runtime | Time limit |
| --- | --- | --- | --- |
| **Frontend Tests and Build** | `npm ci`, `npm test`, `npm run build` in `frontend/` | Node.js 24 | 10 minutes |
| **Backend Tests** | `python -m pip install -r requirements-dev.txt`, `python -m pip check`, `python -m pytest -q` in `backend/` | Python from [.python-version](../backend/.python-version) (3.13) | 15 minutes |
| **Chess Engine** | Installs Stockfish with [install_stockfish.sh](../backend/scripts/install_stockfish.sh), then `python -m pytest -q tests/smoke_chess.py` in `backend/` | The same Python | 10 minutes |

- **When.** Pull requests into `main`, pushes to `main`, and **Run workflow** on the Actions tab.
- **Jobs are independent.** Each reports its own result, and any failing step fails its job. Chess Engine [first passed](https://github.com/NJ018/saathi/actions/runs/48651812892) on 11 December 2026. It downloads Stockfish from GitHub and checks its SHA-256, so don't make it a required check: a failed download isn't a fault in the code. Backend Tests covers Chess without Stockfish.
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

## When a check fails

1. Open the failed check from the pull request and read the first red step. Test names and assertions are at the end of its log.
2. Run the same commands locally:

   ```sh
   cd frontend && npm ci && npm test && npm run build
   cd backend && python -m pip install -r requirements-dev.txt && python -m pip check && python -m pytest -q
   ```

3. If it passes locally, check these:
   - **File names.** Linux is case-sensitive and macOS isn't, so `import "./Button"` fails for `button.jsx`.
   - **Uncommitted files.** `git status` shows anything the run couldn't see.
   - **New Python packages.** [requirements.txt](../backend/requirements.txt) sets minimum versions only, so CI installs the newest releases. Compare the "Successfully installed" line with the last passing run. If a release broke something, fix the code or add an upper limit in `requirements.txt` with a comment saying why.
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

## Known limitations

- Python dependencies are not locked, so a new release can fail a run with no change here. `backend/uv.lock` exists but doesn't include pytest, and CI doesn't use it.
- Tests use SQLite. PostgreSQL, real browsers, live email, AI and voice are not covered.
- Pinned actions don't update themselves.

## Possible next steps

In rough order of value. None is set up.

| Addition | How it would fit |
| --- | --- |
| Locked Python dependencies | Add pytest to `pyproject.toml` as a development group, then install from `uv.lock`. Removes the first limitation above. |
| Dependency updates and vulnerability scanning | Dependabot for npm, pip and pinned actions; `npm audit` and `pip-audit` as a weekly job rather than a merge requirement. |
| Secret scanning | GitHub's secret scanning and push protection, in the repository settings. |
| Disposable PostgreSQL and Alembic checks | Run [smoke_postgres.py](../backend/tests/smoke_postgres.py) in a job of its own, like Chess Engine. See [the proposal](#proposed-postgresql-job). SQLite migrations are already tested. |
| ESLint, Ruff and type checking | Start by reporting only, fix or baseline what they find, then require them. |
| Test coverage | `pytest-cov` and Node's `--experimental-test-coverage`. Report first; set a floor once the numbers are known. |
| Playwright | A separate job against a built frontend and a scratch backend, with fake providers. |
| Docker images and container scanning | Build without pushing once a Dockerfile exists, then scan the image. |
| Live AI evaluation | A separate, manually started workflow using a protected environment with a required reviewer, a spending cap and its own key. |
| Staging and production deployment | A separate workflow on `main` after CI passes, using protected environments, with the migration as its own step. |

### Proposed PostgreSQL job

Not added: changing the workflow needs the project owner's approval. [smoke_postgres.py](../backend/tests/smoke_postgres.py) runs Group Chats' migration and locking on a real PostgreSQL and fails unless `SAATHI_TEST_POSTGRES_URL` names a `postgresql+psycopg` database whose name contains "test". A job of its own would keep the two required checks as they are:

```yaml
  postgres:
    name: PostgreSQL
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    services:
      postgres:
        image: postgres:18          # pin by digest, like the actions
        env:
          POSTGRES_USER: saathi_test
          POSTGRES_PASSWORD: saathi_test   # a throwaway container, not a secret
          POSTGRES_DB: saathi_test
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U saathi_test" --health-interval 5s --health-timeout 5s --health-retries 10
    defaults:
      run:
        working-directory: backend
    env:
      SAATHI_TEST_POSTGRES_URL: postgresql+psycopg://saathi_test:saathi_test@localhost:5432/saathi_test
    steps:
      # checkout and setup-python as in Backend Tests, then:
      - run: python -m pip install -r requirements-dev.txt
      - run: python -m pytest -q tests/smoke_postgres.py
```

It needs no secrets and no new dependency (psycopg is already in `requirements.txt`). Each test makes and drops its own schema. The deadlock it found on 22 December failed 10 of 65 runs before the fix (none of 50 after), so a single green run is weak evidence for a locking change: run it a few times by hand as well. Make it a required check only after it has been stable for a while.
