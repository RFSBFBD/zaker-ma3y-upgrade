"""One daily cap for every model call, whatever the feature, plus the admin's view of refusals."""
from __future__ import annotations
from sqlalchemy import func, select

import pytest

from app.core.settings_store import set_setting
from app.models import AuditLog
from app.orchestration import budget
from conftest import make_user
from test_library import login


@pytest.fixture(autouse=True)
def _restore_the_call_cap(db):
    """This file turns the per-student daily call cap on and commits it. The setting is a row in the database, not a
    fixture, so without this it leaks into every later test in the same process: a full-suite run then fails in
    test_budget_guards with reason 'daily_calls' while the same test passes in a smaller batch. CI caught it."""
    yield
    set_setting(db, "ai_daily_calls_per_student", "0")
    db.commit()


def test_one_daily_cap_covers_every_kind(db):
    set_setting(db, "ai_daily_calls_per_student", "2")
    db.commit()
    u = make_user(db)
    assert budget.reserve(db, u, "question", 1, 0.0, "k1").ok
    db.commit()
    assert budget.reserve(db, u, "process", 0, 0.0, "k2").ok      # a different kind, the same one counter
    db.commit()
    r = budget.reserve(db, u, "question", 1, 0.0, "k3")
    assert not r.ok and r.reason == "daily_calls"
    from app.api.student import ERROR_AR
    assert "daily_calls" in budget.REASON_AR and "daily_calls" in ERROR_AR   # a message the student can act on
    db.commit()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "ai_cap_rejected")) == 1


def test_cap_is_off_by_default_and_admins_are_exempt(db):
    u = make_user(db)
    for i in range(5):                                            # 0 = off: nothing is capped
        assert budget.reserve(db, u, "question", 1, 0.0, f"k{i}").ok
        db.commit()
    a = make_user(db, phone="01099887766", role="admin")
    set_setting(db, "ai_daily_calls_per_student", "1")
    db.commit()
    assert budget.reserve(db, a, "question", 1, 0.0, "admin-1").ok


def test_admin_overview_shows_the_rejected_counter(db):
    make_user(db, phone="01099887767", role="admin")
    u = make_user(db, phone="01099887768")
    set_setting(db, "ai_daily_calls_per_student", "1")
    db.commit()
    assert budget.reserve(db, u, "question", 1, 0.0, "k1").ok
    db.commit()
    assert budget.reserve(db, u, "question", 1, 0.0, "k2").ok is False
    db.commit()
    c, _ = login("01099887767")
    ov = c.get("/api/admin/overview").json()
    assert ov["ai_cap_rejections_today"]["total"] >= 1
    assert ov["ai_cap_rejections_today"]["by_reason"].get("daily_calls", 0) >= 1
