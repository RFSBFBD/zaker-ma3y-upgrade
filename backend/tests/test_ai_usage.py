from __future__ import annotations
from sqlalchemy import func, select

from app.core.settings_store import set_setting
from app.models import LedgerEntry
from app.orchestration import budget
from conftest import make_user
from test_library import login


def test_student_sees_own_usage_limit_cache_savings_and_reset_time(db):
    make_user(db, phone="01290000001", role="admin"); u = make_user(db, phone="01290000002"); o = make_user(db, phone="01290000003")
    ac, ah = login("01290000001"); sc, sh = login("01290000002"); oc, oh = login("01290000003")
    assert ac.put(f"/api/admin/ai/students/{u.id}/limits", json={"requests": 5, "tokens": 1000}, headers=ah).status_code == 200
    db.refresh(u)
    assert budget.reserve(db, u, "question", 1, 0.001, "us1").ok and budget.reserve(db, u, "question", 1, 0.001, "us2").ok
    budget.record_cache_hit(db, u, "question", None); db.commit()
    assert budget.reserve(db, o, "question", 1, 0.001, "us3").ok; db.commit()
    r = sc.get("/api/ai-usage"); assert r.status_code == 200
    j = r.json()
    assert j["requests_used"] == 2 and j["requests_limit"] == 5 and j["tokens_limit"] == 1000 and j["answers_from_cache_today"] == 1       # his own numbers only
    assert j["blocked"] is False
    # the quota comes back at the student's own midnight in Cairo, not at 00:00 UTC (2-3 AM for him)
    from datetime import datetime
    from zoneinfo import ZoneInfo
    assert datetime.fromisoformat(j["resets_at"]).astimezone(ZoneInfo("Africa/Cairo")).strftime("%H:%M") == "00:00"
    assert oc.get("/api/ai-usage").json()["requests_used"] == 1 and oc.get("/api/ai-usage").json()["requests_limit"] != 5     # not his numbers
    ac.put(f"/api/admin/ai/students/{u.id}/limits", json={"blocked": True}, headers=ah)
    assert sc.get("/api/ai-usage").json()["blocked"] is True
    assert make_client_anon().get("/api/ai-usage").status_code in (401, 403)
    ac.put(f"/api/admin/ai/students/{u.id}/limits", json={}, headers=ah)


def make_client_anon():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def test_global_daily_request_guard_stops_everyone_and_the_message_is_clear(db):
    u = make_user(db, phone="01290000011"); v = make_user(db, phone="01290000012")
    existing = db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.cache_hit.is_(False), LedgerEntry.status != "released")) or 0
    try:
        set_setting(db, "ai_daily_requests_global", str(max(1, existing))); db.flush()
        reasons = [budget.reserve(db, x, "question", 1, 0.0001, f"gg{i}").reason for i, x in enumerate((u, v, u))]
        assert reasons[-1] == "daily_global_requests"                    # the platform-wide cap bites for any student
        assert budget.REASON_AR["daily_global_requests"]
    finally:
        set_setting(db, "ai_daily_requests_global", "0"); db.commit()
    assert budget.reserve(db, u, "question", 1, 0.0001, "gg-after").ok          # off again


def test_admin_usage_by_student_shows_names(db):
    make_user(db, phone="01290000021", role="admin"); u = make_user(db, phone="01290000022", name="طالب ظاهر الاسم")
    ac, ah = login("01290000021")
    e = budget.reserve(db, u, "question", 1, 0.001, "nm1"); budget.finalize(db, e.id, 0.001, "gemini", "m", 10, 5); db.commit()
    rows = ac.get("/api/admin/ai/usage").json()["by_student"]
    assert any(r["key"] == u.id and r["name"] == "طالب ظاهر الاسم" for r in rows)
