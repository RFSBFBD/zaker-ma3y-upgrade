"""Backup and restore drill for migration 0042, plus the real start-up cost of the two deploy-time packs.

Runs against a throwaway Postgres cluster, in the order a real deploy happens:
 1. a database at 0041 holding today's kind of data (an admin, the library pack, a student with notes and
    notebooks), because that is what production is the moment before the upgrade,
 2. a full pg_dump of it - the backup,
 3. the 0041 -> 0042 upgrade, timed, with every table counted before and after,
 4. that dump restored onto an empty database, with the same per-table comparison, then upgraded to head,
 5. the packs timed: first run and repeat run on a database that already holds their data, and on a cold one.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

import pgserver
from sqlalchemy import create_engine, text

# The server pgserver starts is 16.x; the system pg_dump here is 14 and refuses to dump it. Use the client that
# ships with the server, which is also what production needs (the dump must come from a matching or newer client).
PG_BIN = os.path.join(os.path.dirname(pgserver.__file__), "pginstall", "bin")
PG_DUMP = os.path.join(PG_BIN, "pg_dump")
PG_RESTORE = os.path.join(PG_BIN, "pg_restore")
PSQL = os.path.join(PG_BIN, "psql")
from sqlalchemy.engine import make_url

ROOT = os.path.expanduser("~/work/zaker/backend")
BASE_ENV = dict(os.environ, PYTHONPATH=ROOT, MSP_MEDIA_DIR="/tmp/drill-media",
                MSP_ADMIN_PHONE="01000000001", MSP_ADMIN_PASSWORD="drill-password-123",
                MSP_INLINE_JOBS="0")
OUT: dict = {}


def run(args, env_extra=None, check=True):
    env = dict(BASE_ENV, **(env_extra or {}))
    t = time.time()
    p = subprocess.run(args, cwd=ROOT, env=env, capture_output=True, text=True)
    dt = round(time.time() - t, 2)
    if check and p.returncode != 0:
        print("FAILED:", " ".join(args))
        print(p.stdout[-2500:])
        print(p.stderr[-2500:])
        sys.exit(1)
    return dt, p


def counts(url: str) -> dict:
    eng = create_engine(url)
    with eng.connect() as c:
        tables = [r[0] for r in c.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"))]
        out = {t: c.execute(text(f'SELECT count(*) FROM "{t}"')).scalar() for t in tables}
    eng.dispose()
    return out


def populate(url: str) -> dict:
    """Today's data shape: a student, their notes and notebooks. Library items come from the pack."""
    os.environ["MSP_DATABASE_URL"] = url
    sys.path.insert(0, ROOT)
    from app.core import db as dbm
    from app.identity.service import SignupInput, signup
    from app.models import Note, Notebook, User

    eng = dbm.init_engine(url)
    s = dbm.new_session()
    made = {}
    try:
        u = signup(s, SignupInput(name="طالب الحفر", phone="01000000002", password="password123",
                                  faculty_id="pharmacy", faculty_other=None, level=3, stage="basic"))
        for i in range(5):
            s.add(Note(user_id=u.id, title=f"نوتة {i}", body="نص " * 200, tags=["فارما"], scene=[]))
        for i in range(2):
            s.add(Notebook(owner_id=u.id, title=f"نوتبوك {i}", document={"pages": []}, doc_version=1))
        s.commit()
        made = {"users": s.query(User).count(), "notes": s.query(Note).count(),
                "notebooks": s.query(Notebook).count()}
    finally:
        s.close()
        eng.dispose()
    return made


def main() -> None:
    d = tempfile.mkdtemp(prefix="drill-pg-")
    srv = pgserver.get_server(d, cleanup_mode="stop")
    base = make_url(srv.get_uri())
    admin_url = base.set(database="postgres").render_as_string(hide_password=False)

    def create(name):
        eng = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with eng.connect() as c:
            c.execute(text(f"CREATE DATABASE {name}"))
        eng.dispose()
        return base.set(database=name)

    def s(url):
        return url.render_as_string(hide_password=False)

    prod = create("app_prod")
    restored = create("app_restored")
    empty = create("app_empty")

    # 1. production the moment before the upgrade
    OUT["prod_migrate_to_0041_s"], _ = run([sys.executable, "-m", "alembic", "upgrade", "0041"],
                                           {"MSP_DATABASE_URL": s(prod)})
    run([sys.executable, "-m", "app.bootstrap_admin"], {"MSP_DATABASE_URL": s(prod)})
    OUT["library_pack_first_s"], lp = run([sys.executable, "-m", "app.library_pack", "--publish"],
                                          {"MSP_DATABASE_URL": s(prod)})
    OUT["library_pack_log"] = lp.stdout.strip().splitlines()
    OUT["populated"] = populate(s(prod))

    before = counts(s(prod))
    OUT["tables"] = len(before)
    OUT["rows_before_0042"] = sum(before.values())
    OUT["nonempty_tables_before"] = {k: v for k, v in before.items() if v}

    # 2. the backup
    dump = os.path.join(tempfile.mkdtemp(prefix="drill-dump-"), "prod.dump")
    OUT["dump_s"], _ = run([PG_DUMP, "-Fc", "-f", dump, s(prod)])
    OUT["dump_mb"] = round(os.path.getsize(dump) / 1e6, 2)

    # 3. the upgrade
    OUT["upgrade_0042_s"], _ = run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                   {"MSP_DATABASE_URL": s(prod)})
    after = counts(s(prod))
    OUT["rows_after_0042"] = sum(after.values())
    OUT["counts_equal_after_upgrade"] = after == before
    OUT["version_after"] = subprocess.run([PSQL, s(prod), "-tAc", "SELECT version_num FROM alembic_version"],
                                          capture_output=True, text=True).stdout.strip()
    OUT["key_length_after"] = subprocess.run(
        [PSQL, s(prod), "-tAc",
         "SELECT character_maximum_length FROM information_schema.columns "
         "WHERE table_name='atlas_structures' AND column_name='key'"],
        capture_output=True, text=True).stdout.strip()

    # 4. restore the dump onto an empty database and compare table by table
    OUT["restore_s"], _ = run([PG_RESTORE, "--no-owner", "--no-acl", "-d", s(restored), dump])
    back = counts(s(restored))
    OUT["rows_restored"] = sum(back.values())
    OUT["restore_matches_backup"] = back == before
    OUT["restore_diffs"] = {k: (before.get(k), back.get(k)) for k in set(before) | set(back)
                            if before.get(k) != back.get(k)}
    OUT["restored_version"] = subprocess.run(
        [PSQL, s(restored), "-tAc", "SELECT version_num FROM alembic_version"],
        capture_output=True, text=True).stdout.strip()
    OUT["restored_upgrade_s"], _ = run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                       {"MSP_DATABASE_URL": s(restored)})
    OUT["restored_matches_prod_after_upgrade"] = counts(s(restored)) == after

    # 5. the packs, on a database that already holds their data (what every boot pays)
    OUT["atlas_pack_first_s"], ap = run([sys.executable, "-m", "app.atlas_pack"], {"MSP_DATABASE_URL": s(prod)})
    OUT["atlas_pack_log"] = ap.stdout.strip().splitlines()
    after_first_pack = counts(s(prod))
    OUT["atlas_pack_again_s"], _ = run([sys.executable, "-m", "app.atlas_pack"], {"MSP_DATABASE_URL": s(prod)})
    OUT["atlas_pack_is_idempotent"] = counts(s(prod)) == after_first_pack
    OUT["library_pack_again_s"], _ = run([sys.executable, "-m", "app.library_pack", "--publish"],
                                         {"MSP_DATABASE_URL": s(prod)})
    OUT["rows_added_by_atlas_pack"] = sum(after_first_pack.values()) - sum(after.values())

    # 6. a cold database: every migration, then the packs in render-start.sh order
    OUT["cold_migrate_s"], _ = run([sys.executable, "-m", "alembic", "upgrade", "head"],
                                   {"MSP_DATABASE_URL": s(empty)})
    OUT["empty_library_pack_s"], _ = run([sys.executable, "-m", "app.library_pack", "--publish"],
                                         {"MSP_DATABASE_URL": s(empty)})
    OUT["empty_atlas_pack_no_user_s"], eap = run([sys.executable, "-m", "app.atlas_pack"],
                                                 {"MSP_DATABASE_URL": s(empty)})
    OUT["empty_atlas_pack_log"] = eap.stdout.strip().splitlines()
    run([sys.executable, "-m", "app.bootstrap_admin"], {"MSP_DATABASE_URL": s(empty)})
    OUT["empty_atlas_pack_with_admin_s"], _ = run([sys.executable, "-m", "app.atlas_pack"],
                                                  {"MSP_DATABASE_URL": s(empty)})

    print(json.dumps(OUT, ensure_ascii=False, indent=1))
    srv.cleanup()


if __name__ == "__main__":
    main()
