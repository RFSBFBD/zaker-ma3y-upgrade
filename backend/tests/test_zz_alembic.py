"""Real migration run: a fresh database upgraded with Alembic to head must match the models (no drift)."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pgserver
from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[1]


def test_alembic_upgrade_head_matches_models():
    d = tempfile.mkdtemp()
    server = pgserver.get_server(d, cleanup_mode="stop")
    try:
        url = server.get_uri().replace("postgresql://", "postgresql+psycopg2://")
        env = {**os.environ, "MSP_DATABASE_URL": url, "PYTHONPATH": str(BACKEND)}
        r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=100)
        assert r.returncode == 0, r.stderr[-1500:]
        eng = create_engine(url)
        with eng.connect() as c:
            rev = c.execute(text("select version_num from alembic_version")).scalar()
            from alembic.migration import MigrationContext
            from alembic.autogenerate import compare_metadata
            from app.core.db import Base
            import app.models  # noqa: F401
            diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
        heads = sorted(p.name for p in (BACKEND / "migrations" / "versions").glob("[0-9]*.py"))
        assert rev and heads[-1].startswith(rev.split("_")[0][:4])
        assert diff == [], diff[:8]
    finally:
        server.cleanup()
