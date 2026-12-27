# The JoySide AI backend: FastAPI with LangGraph, the account-deletion worker and Stockfish, as one Uvicorn worker
# (docs/DEPLOYMENT.md#images). Build from the repository root:
#
#   docker build -f deploy/backend.Dockerfile -t saathi-backend .
#
# No secret, environment file, database or test code is copied in: .dockerignore admits only the app, its
# hash-pinned requirements and the Stockfish installer.

# Pinned by digest (multi-architecture index: amd64 and arm64 both resolve).
ARG PYTHON_IMAGE=python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

# Python packages: exactly requirements.txt (exported from uv.lock), every file checked against its hash. Wheels
# only, except chess, which is published only as source: it is built with the hash-pinned setuptools in
# requirements-build.txt, never with build tools downloaded unpinned. The build tool is removed afterwards.
FROM ${PYTHON_IMAGE} AS packages
COPY backend/requirements-build.txt backend/requirements.txt /tmp/
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check --require-hashes --no-deps \
      -r /tmp/requirements-build.txt \
 && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check --require-hashes --no-deps \
      --no-build-isolation --only-binary=:all: --no-binary=chess -r /tmp/requirements.txt \
 && /opt/venv/bin/pip uninstall --yes --disable-pip-version-check setuptools \
 && /opt/venv/bin/pip check \
 && find /opt/venv -name '__pycache__' -prune -exec rm -rf {} +

# Stockfish 19, the build the Chess tests use, checked against its published SHA-256 by the installer.
FROM ${PYTHON_IMAGE} AS engine
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*
COPY backend/scripts/install_stockfish.sh /build/scripts/install_stockfish.sh
RUN bash /build/scripts/install_stockfish.sh && /build/.engines/stockfish-19/stockfish quit

FROM ${PYTHON_IMAGE}
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAATHI_ENVIRONMENT=production \
    DB_AUTO_MIGRATE=false \
    CHESS_ENGINE_PATH=/opt/stockfish/stockfish \
    ACCOUNT_DELETION_LEDGER_PATH=/var/lib/saathi/ledger/deletions.log \
    ACCOUNT_DELETION_LEDGER_REQUIRE_MOUNT=true \
    AUTH_SIGNUPS=invite \
    MINIMUM_AGE=18
# One unprivileged user. The ledger folder exists in the image only so that a new, empty volume mounted on it
# starts owned by that user with mode 700; without a mounted volume the backend refuses to start.
RUN groupadd --system --gid 10001 saathi \
 && useradd --system --uid 10001 --gid saathi --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin saathi \
 && install -d -o saathi -g saathi -m 700 /var/lib/saathi /var/lib/saathi/ledger
COPY --from=packages /opt/venv /opt/venv
COPY --from=engine /build/.engines/stockfish-19/ /opt/stockfish/
COPY backend/app /app/app
WORKDIR /app
USER saathi:saathi
EXPOSE 8000
# Ready: the database, schema, checkpoints, ledger and Stockfish (docs/DEPLOYMENT.md#health-checks).
HEALTHCHECK --interval=15s --timeout=4s --start-period=40s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3).status != 200)"]
STOPSIGNAL SIGTERM
# One worker: request limits and the one-turn-per-thread guard are kept in this process. Forwarded client
# addresses are trusted only from FORWARDED_ALLOW_IPS (Caddy's fixed address, set by Compose).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--timeout-graceful-shutdown", "30", "--no-access-log", "--no-server-header"]
