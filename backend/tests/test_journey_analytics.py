from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.access import service as access
from app.core import journey
from app.models import JourneyStep
from conftest import make_user


def login(phone):
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": phone, "password": "password123"}).json()
    return c, {"x-csrf-token": me["csrf"]}


def test_report_counts_students_per_step_and_where_they_stopped(db):
    now = datetime(2026, 12, 7, 14, 11, tzinfo=timezone.utc)
    before = {s["step"]: s for s in journey.report(db, now=now)["steps"]}
    a = make_user(db, phone="01200000111")
    b = make_user(db, phone="01200000112")
    journey.reach(db, a.id, "signup", now)
    journey.reach(db, a.id, "upload", now)
    journey.reach(db, a.id, "upload", now)  # a repeat is not counted twice
    journey.reach(db, b.id, "signup", now - timedelta(days=1))
    journey.reach(db, b.id, "qa", now)
    db.commit()
    rep = journey.report(db, now=now)
    after = {s["step"]: s for s in rep["steps"]}
    delta = lambda step, field: after[step][field] - before[step][field]
    assert delta("signup", "reached") == 2 and delta("upload", "reached") == 1 and delta("qa", "reached") == 1
    assert delta("upload", "stopped_here") == 1 and delta("qa", "stopped_here") == 1 and delta("signup", "stopped_here") == 0
    assert sum(x["count"] for x in rep["per_day"] if x["day"] == "2026-12-07" and x["step"] == "upload") >= 1
    text = json.dumps(rep, ensure_ascii=False)
    assert "01200000111" not in text and "01200000112" not in text and "@" not in text


def test_analytics_endpoint_is_admin_only_and_returns_counts_only(db):
    make_user(db, phone="01200000113", role="admin")
    make_user(db, phone="01200000114")
    sc, _ = login("01200000114")
    refused = sc.get("/api/admin/analytics")
    assert refused.status_code == 403 and refused.json()["detail"] == "admin_only"
    assert TestClient(app).get("/api/admin/analytics").status_code == 401
    ac, _ = login("01200000113")
    ok = ac.get("/api/admin/analytics")
    assert ok.status_code == 200
    body = ok.json()
    assert set(body) == {"steps", "per_day", "since", "days"}
    assert [s["step"] for s in body["steps"]] == list(journey.STEPS)
    assert "01200000114" not in ok.text


def test_lock_screen_is_recorded_once_for_a_locked_student(db):
    s = make_user(db, phone="01200000115")
    access.lock(db, s)
    db.commit()
    sc, _ = login("01200000115")
    assert sc.get("/api/me").status_code == 200
    assert sc.get("/api/me").status_code == 200
    db.expire_all()
    rows = db.scalars(select(JourneyStep).where(JourneyStep.user_id == s.id, JourneyStep.step == "lock_screen")).all()
    assert len(rows) == 1
