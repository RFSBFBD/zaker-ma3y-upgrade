from __future__ import annotations
import json
import tempfile
import pytest
import pgserver
from sqlalchemy import text

from app.core import db as dbm
from app.models import Base  # noqa: F401  (ensures models are imported)
from app.core.db import Base as B
from app.identity.service import SignupInput, signup
from app.orchestration.provider import GenResult


@pytest.fixture(autouse=True)
def _no_inline_jobs(monkeypatch):
    """Jobs must not start background threads inside tests: the queue and the worker are exercised explicitly."""
    monkeypatch.setenv("MSP_INLINE_JOBS", "0")


@pytest.fixture(scope="session")
def pg_url():
    d = tempfile.mkdtemp()
    server = pgserver.get_server(d, cleanup_mode="stop")
    uri = server.get_uri().replace("postgresql://", "postgresql+psycopg2://")
    yield uri
    server.cleanup()


@pytest.fixture(scope="session")
def _schema(pg_url):
    """Build the schema once for the whole session.

    It used to be dropped and recreated for every single test: DDL for ~100 tables, 900 times. The schema is identical
    for every test either way, so only the data has to be empty between them and TRUNCATE does that far more cheaply.
    Measured on 2026-12-09: the full suite went from ~270 s to ~219 s (about 19% faster) with the same 902 passed and
    7 skipped. It is not the whole story: the rest of the time is mostly argon2id hashing in the signup fixtures, which
    is deliberately expensive in production. Making the test fixtures hash cheaply is the next step (roadmap C1).
    """
    engine = dbm.init_engine(pg_url)
    B.metadata.drop_all(engine)
    B.metadata.create_all(engine)
    yield engine


_TRUNCATE = "TRUNCATE " + ", ".join(f'"{t.name}"' for t in B.metadata.sorted_tables) + " RESTART IDENTITY CASCADE"


@pytest.fixture()
def db(pg_url, _schema):
    engine = dbm.init_engine(pg_url)
    with engine.begin() as c:      # one statement, no DDL: tables and indexes stay exactly as created
        c.execute(text(_TRUNCATE))
    s = dbm.new_session()
    # The monthly money ceiling ships closed (0 = no paid spending). Tests that exercise paid routing open it here, the
    # same way an admin would; test_budget_guards pins the closed default on its own.
    from app.core.settings_store import set_setting
    set_setting(s, "monthly_global_budget_usd", "100")
    s.commit()
    yield s
    s.close()


def make_user(db, phone="01012345678", faculty="pharmacy", role="student", **kw):
    u = signup(db, SignupInput(name=kw.get("name", "طالب تجريبي"), phone=phone, password="password123", faculty_id=faculty,
                               faculty_other=kw.get("other"), level=2, stage="basic"))
    u.role = role
    db.commit()
    return u


class FakeProvider:
    """TEST-ONLY scripted provider. The app never imports it; without a key the app says 'AI not connected'."""
    name, model = "fake-test", "fake-test"

    def __init__(self, replies, fail_times=0, transient=True):
        self.replies = list(replies) if isinstance(replies, list) else [replies]
        self.calls = 0
        self.prompts: list[str] = []
        self.fail_times = fail_times
        self.transient = transient

    def estimate_cost(self, tokens_in, tokens_out, audio=False):
        return (tokens_in + tokens_out) / 1e6

    def generate(self, system, prompt, json_mode=False):
        from app.orchestration.provider import TransientProviderError, ProviderError
        self.calls += 1
        self.prompts.append(prompt)
        if self.calls <= self.fail_times:
            raise (TransientProviderError("x") if self.transient else ProviderError("x"))
        r = self.replies[min(self.calls - 1 - self.fail_times, len(self.replies) - 1)]
        return GenResult(r if isinstance(r, str) else json.dumps(r, ensure_ascii=False), 1000, 500)

    def transcribe(self, audio, mime):
        self.calls += 1
        return GenResult("نص تفريغ تجريبي عن الموضوع", 100, 50)


LECTURE = (
    "المحاضرة دي عن وحدة الكتل الخيالية. أول فكرة إن الكتلة الخيالية بتتقاس بوحدة اسمها زورب.\n\n"
    "التانية إن الزورب بيتحسب من عدد اللمعان في الثانية. ثالثًا الجهاز الأزرق بيسجل اللمعان كل دقيقة.\n\n"
    "وفي الآخر المحاضر قال إن الاختبار الأخير بيتم بالجهاز الأزرق مرتين."
)
GOOD_PACK = {
    "summary": [{"text": "الكتلة الخيالية بتتقاس بوحدة اسمها زورب", "cites": [1]}],
    "explanation": [{"title": "الزورب", "text": "الزورب بيتحسب من عدد اللمعان في الثانية", "cites": [1]}],
    "map": {"root": "الكتل الخيالية", "nodes": [{"id": "a", "label": "الزورب", "parent": "root"}, {"id": "b", "label": "اللمعان", "parent": "a"}]},
    "brainstorm": ["إيه الفرق بين اللمعان والزورب؟"],
}


def purge_now(db, uid):
    """Test helper: age a deleted account past the grace period and run the purge."""
    from datetime import datetime, timedelta, timezone
    from app.identity import service as ident
    from app.models import User
    u = db.get(User, uid)
    u.deleted_at = datetime.now(timezone.utc) - timedelta(days=ident.DELETED_RETENTION_DAYS + 1)
    db.commit()
    assert ident.purge_expired_deleted(db) >= 1
    db.commit()
    db.expire_all()


@pytest.fixture(autouse=True)
def _phone_verification_off_by_default(request):
    """The product default is ON (new signups wait for the admin). Most tests are about other things and sign up directly,
    so they run with it off; tests/test_phone_verification.py switches it on explicitly."""
    if "db" in request.fixturenames:
        db = request.getfixturevalue("db")
        from app.core.settings_store import set_setting
        set_setting(db, "require_phone_verification", "0")
        db.commit()
    yield


@pytest.fixture(autouse=True)
def _router_state_fresh_per_test():
    """The weighted distribution and the provider health board live in the process, so one test's routing must not
    steer the next one. Reset both around every test."""
    from app.orchestration import health
    from app.orchestration import router as router_mod
    router_mod.reset_wrr()
    health.BOARD.reset()
    yield
    router_mod.reset_wrr()
    health.BOARD.reset()
