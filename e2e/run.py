"""The browser end-to-end run: a throwaway Postgres, the real API serving the built web app, and Playwright.

No key, no network call, no external service: the model is the scripted provider in
``backend/app/orchestration/e2e_provider.py`` and the database is a temporary pgserver instance. The point is to prove
the critical path still works (login -> upload -> extract -> cards -> question -> cited answer), not that the model is
good at medicine.

    python3 e2e/run.py

Exit code 0 means the whole path passed. It takes about a minute locally; the CI budget is five.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHONE = "01000000001"
PASSWORD = "password123"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_health(base: str, seconds: int = 90) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=3) as r:
                if r.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(1)
    raise SystemExit("the API did not answer /api/health in time")


def main() -> None:
    sys.path.insert(0, str(ROOT / "backend"))
    import pgserver

    data_dir = tempfile.mkdtemp(prefix="e2e-pg-")
    pg = pgserver.get_server(data_dir, cleanup_mode="stop")
    db_url = pg.get_uri().replace("postgresql://", "postgresql+psycopg2://")
    os.environ["MSP_DATABASE_URL"] = db_url
    os.environ["MSP_INLINE_JOBS"] = "1"                 # conversion runs in-process: no worker to start
    os.environ["MSP_AI_PROVIDER"] = "e2e-fake"
    os.environ["MSP_ALLOW_E2E_PROVIDER"] = "1"          # both switches must agree or the app reports "AI not connected"
    os.environ["MSP_MEDIA_DIR"] = tempfile.mkdtemp(prefix="e2e-media-")
    os.environ["MSP_SECRET_KEY"] = "e2e-only-not-a-secret"

    from app.core import db as dbm
    from app.core.db import Base
    from app.core.settings_store import set_setting
    from app.identity.service import SignupInput, signup

    engine = dbm.init_engine(db_url)
    Base.metadata.create_all(engine)
    s = dbm.new_session()
    set_setting(s, "require_phone_verification", "0")   # the account is created already verified, like an admin Allow
    set_setting(s, "monthly_global_budget_usd", "100")
    signup(s, SignupInput(name="طالب E2E", phone=PHONE, password=PASSWORD, faculty_id="pharmacy",
                          faculty_other=None, level=2, stage="basic"))
    s.commit()

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    # Keep the server's own output: when a step fails, the traceback here is the only place that says why.
    api_log = open(ROOT / "e2e" / "api.log", "wb")
    api = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port),
                            "--log-level", "info"],
                           cwd=str(ROOT / "backend"), env={**os.environ}, stdout=api_log, stderr=subprocess.STDOUT)
    try:
        wait_health(base)
        env = {**os.environ, "E2E_BASE": base, "E2E_PHONE": PHONE, "E2E_PASSWORD": PASSWORD}
        test = subprocess.run(["npx", "playwright", "test", "-c", "playwright.e2e.config.ts"],
                              cwd=str(ROOT / "web"), env=env)
        raise SystemExit(test.returncode)
    finally:
        api.terminate()
        try:
            api.wait(timeout=10)
        except subprocess.TimeoutExpired:
            api.kill()
        shutil.rmtree(data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
