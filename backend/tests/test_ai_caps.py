"""Abuse caps on the AI: a per-account hourly ceiling, admin alerts on anomalies, and the emergency switch."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

import pytest

from app.core.settings_store import set_setting
from app.models import AuditLog, LedgerEntry
from app.orchestration import budget
from conftest import make_user
from test_library import login


@pytest.fixture(autouse=True)
def _daily_cap_off(db):
    """The hourly rule is what these tests exercise; the daily cap (40 a day by default) would answer first."""
    set_setting(db, "ai_daily_calls_per_student", "0")
    db.commit()


def _entries(db, user, n, minutes_ago: int = 0, kind: str = "question", source: str = "user") -> None:
    now = datetime.now(timezone.utc)
    for i in range(n):
        db.add(LedgerEntry(user_id=user.id, kind=kind, units=1, cost_usd=0.0, idem_key=f"cap:{user.id}:{minutes_ago}:{source}:{i}",
                           status="done", created_at=now - timedelta(minutes=minutes_ago), source=source))
    db.commit()


def test_the_sixty_first_call_in_an_hour_is_refused_with_a_clear_message(db):
    u = make_user(db, phone="01241000001")
    _entries(db, u, 60)
    r = budget.reserve(db, u, "question", 1, 0.0, "cap:k1")
    assert r.ok is False and r.reason == "hourly_requests"
    assert budget.REASON_AR["hourly_requests"] == "وصلت حد الاستخدام دلوقتي، جرّب بعد شوية."


def test_the_call_under_the_ceiling_goes_through(db):
    u = make_user(db, phone="01241000002")
    _entries(db, u, 59)
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:k2").ok is True


def test_calls_older_than_an_hour_do_not_count(db):
    u = make_user(db, phone="01241000003")
    _entries(db, u, 60, minutes_ago=61)
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:k3").ok is True


def test_the_ceiling_is_off_when_it_is_set_to_zero(db):
    from app.core.settings_store import set_setting
    u = make_user(db, phone="01241000004")
    _entries(db, u, 60)
    set_setting(db, "ai_hourly_requests_per_student", "0")
    db.commit()
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:k4").ok is True


def test_admin_sees_an_alert_for_a_student_at_the_ceiling(db):
    make_user(db, phone="01241000005", role="admin")
    u = make_user(db, phone="01241000006", name="طالب شاطر")
    _entries(db, u, 60)
    ac, ah = login("01241000005")
    got = ac.get("/api/admin/ai/usage").json()
    hit = [a for a in got["alerts"] if a.get("code") == "student_hourly_at_cap"]
    assert hit and hit[0]["user_id"] == u.id and hit[0]["requests_last_hour"] == 60 and hit[0]["cap"] == 60
    assert got["ai_enabled"] == "1" and got["hourly_cap"] == 60


def test_admin_sees_a_burst_alert_for_one_account(db):
    make_user(db, phone="01241000007", role="admin")
    u = make_user(db, phone="01241000008")
    _entries(db, u, 25)                      # all inside the last minute
    ac, ah = login("01241000007")
    codes = [a["code"] for a in ac.get("/api/admin/ai/usage").json()["alerts"]]
    assert "student_burst" in codes


def test_the_emergency_switch_stops_ai_and_puts_it_back(db):
    make_user(db, phone="01241000009", role="admin")
    u = make_user(db, phone="01241000010")
    ac, ah = login("01241000009")
    assert ac.post("/api/admin/ai/emergency", json={"off": True, "reason": "استهلاك غريب"}, headers=ah).json()["ai_enabled"] == "0"
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:k5").reason == "ai_disabled"
    assert "ai_emergency" in {a for a in db.scalars(select(AuditLog.action))}
    assert ac.post("/api/admin/ai/emergency", json={"off": False}, headers=ah).json()["ai_enabled"] == "1"
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:k6").ok is True


def test_a_student_cannot_touch_the_switch(db):
    make_user(db, phone="01241000011")
    sc, sh = login("01241000011")
    assert sc.post("/api/admin/ai/emergency", json={"off": True}, headers=sh).status_code == 403


def _cap(db, value: int) -> None:
    from app.core.settings_store import set_setting
    set_setting(db, "ai_hourly_requests_per_student", str(value))
    db.commit()


def test_processing_a_lecture_does_not_eat_the_students_hourly_allowance(db):
    """A student uploads a lecture (study_pack = background model calls) and then asks questions. The background
    calls are the platform's work: with a cap of 2 the student still gets both questions."""
    u = make_user(db, phone="01241000010")
    _cap(db, 2)
    _entries(db, u, 5, kind="process", source="background")
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:bg1").ok is True
    assert budget.reserve(db, u, "question", 1, 0.0, "cap:bg2").ok is True
    r = budget.reserve(db, u, "question", 1, 0.0, "cap:bg3")
    assert r.ok is False and r.reason == "hourly_requests"


def test_the_students_own_calls_still_count(db):
    u = make_user(db, phone="01241000011")
    _cap(db, 2)
    _entries(db, u, 2)
    r = budget.reserve(db, u, "question", 1, 0.0, "cap:own1")
    assert r.ok is False and r.reason == "hourly_requests"


def test_a_reservation_records_who_asked(db):
    u = make_user(db, phone="01241000012")
    r = budget.reserve(db, u, "process", 1, 0.0, "cap:src1", source="background")
    assert r.ok is True
    row = db.scalar(select(LedgerEntry).where(LedgerEntry.id == r.id))
    assert row is not None and row.source == "background"


def test_a_cap_answers_429_and_a_broken_step_still_answers_422(db):
    from fastapi import HTTPException
    from app.api.student import _run_failed

    u = make_user(db, phone="01241000013")

    class Run:
        def __init__(self, error: str):
            self.error, self.lecture_id = error, None

    try:
        _run_failed(db, u, Run("hourly_requests"))
        assert False, "should have raised"
    except HTTPException as e:
        assert e.status_code == 429 and e.detail["code"] == "hourly_requests"
        assert e.detail["message"] == budget.REASON_AR["hourly_requests"]
    try:
        _run_failed(db, u, Run("bad_response_shape"))
        assert False, "should have raised"
    except HTTPException as e:
        assert e.status_code == 422
