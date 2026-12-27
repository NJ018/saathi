"""Start a scratch JoySide AI backend for browser checks. It can't reach anything outside this machine.

    python scripts/offline_server.py --data /path/to/scratch --port 18437 --origin http://localhost:15437

Offline mode (SAATHI_OFFLINE=1, app/core/egress.py) is always on, so Groq, ElevenLabs, Supabase and every
other host are refused before a request is sent, SDK retries included. The database and checkpoint file
are created in --data, which must be outside the repository, so backend/saathi.db and checkpoints.db are
never opened. Startup migrates that scratch database only. Provider keys, Supabase and the metrics token
are emptied, so nothing in backend/.env is used for them. The effective settings are printed before
Uvicorn starts.

Signing in needs a session row in the scratch database (Supabase is off), as the browser checks add.
"""
import argparse
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPOSITORY = BACKEND.parent


def environment(data: Path, origin: str) -> dict[str, str]:
    data = Path(data).resolve()
    if data == REPOSITORY or REPOSITORY in data.parents:
        raise SystemExit(f"--data must be outside the repository, not {data}")
    env = dict(os.environ)
    env.update(
        SAATHI_OFFLINE="1",
        DATABASE_URL=f"sqlite+aiosqlite:///{data / 'app.db'}", CHECKPOINT_PATH=str(data / "checkpoints.db"),
        DB_AUTO_MIGRATE="true",
        GROQ_API_KEY="", ELEVENLABS_API_KEY="", DEFAULT_VOICE_ID="", SUPABASE_URL="", SUPABASE_PUBLISHABLE_KEY="",
        METRICS_TOKEN="", CORS_ORIGINS=f'["{origin}"]', AUTH_COOKIE_SECURE="false",
    )
    return env


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True, help="scratch folder for the database and checkpoints")
    parser.add_argument("--port", type=int, default=18437)
    parser.add_argument("--origin", default="http://localhost:15437", help="the frontend's origin, for CORS")
    args = parser.parse_args()
    args.data.mkdir(parents=True, exist_ok=True)
    env = environment(args.data, args.origin)
    print(f"offline mode: {env['SAATHI_OFFLINE']}\ndatabase: {env['DATABASE_URL']}\n"
          f"checkpoints: {env['CHECKPOINT_PATH']}\norigin: {args.origin}\nport: {args.port}", flush=True)
    os.chdir(BACKEND)
    os.execve(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                               "--port", str(args.port)], env)


if __name__ == "__main__":
    main()
