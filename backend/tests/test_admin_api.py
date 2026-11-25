from __future__ import annotations
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, User
from app.lectures import storage
from conftest import make_user


def login(phone):
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": phone, "password": "password123"}).json()
    return c, {"x-csrf-token": me["csrf"]}


def test_admin_activate_lock_quota_and_audit(db):
    make_user(db, phone="01200000001", role="admin")
    s = make_user(db, phone="01200000002")
    ac, h = login("01200000001")
    assert ac.post(f"/api/admin/users/{s.id}/activate", json={"days": 30}, headers=h).status_code == 200
    users = {u["id"]: u for u in ac.get("/api/admin/users", headers=h).json()}
    assert users[s.id]["access"] == "active"
    assert ac.post(f"/api/admin/users/{s.id}/lock", json={}, headers=h).status_code == 200
    assert {u["id"]: u for u in ac.get("/api/admin/users", headers=h).json()}[s.id]["access"] == "locked"
    assert ac.post(f"/api/admin/users/{s.id}/quota", json={"mb": 120}, headers=h).status_code == 200
    db.expire_all()
    assert db.get(User, s.id).quota_bytes == 120 * storage.MB
    assert ac.post(f"/api/admin/users/{s.id}/quota", json={"mb": 999999}, headers=h).status_code == 422
    assert ac.post(f"/api/admin/users/{s.id}/activate", json={"days": 0}, headers=h).status_code == 422
    actions = {a.action for a in db.scalars(select(AuditLog))}
    assert {"user_activated", "user_locked", "quota_changed"} <= actions


def test_student_cannot_use_admin_actions(db):
    make_user(db, phone="01200000003", role="admin")
    s = make_user(db, phone="01200000004")
    sc, h = login("01200000004")
    for path, body in [(f"/api/admin/users/{s.id}/activate", {"days": 30}), (f"/api/admin/users/{s.id}/quota", {"mb": 500})]:
        assert sc.post(path, json=body, headers=h).status_code == 403
    assert sc.get("/api/admin/runs", headers=h).status_code == 403


def test_locked_student_cannot_upload_but_can_delete(db):
    from app.access.service import lock
    from app.lectures import service
    from conftest import LECTURE
    s = make_user(db, phone="01200000005")
    sub = service.create_subject(db, s, "تشريح")
    lec, _ = service.ingest(db, s, sub.id, "قبل القفل", LECTURE.encode())
    lock(db, s); db.commit()
    c, h = login("01200000005")
    assert c.get("/api/me").json()["access"]["state"] == "locked"
    r = c.post("/api/lectures", data={"subject_id": sub.id}, files={"file": ("a.txt", (LECTURE + "x").encode(), "text/plain")}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "locked"
    assert c.delete(f"/api/lectures/{lec.id}", headers=h).status_code == 204


def test_runs_list_reports_approval_and_double_approve_is_refused(db):
    from app.models import AgentRun, Lecture, Subject
    make_user(db, phone="01200000007", role="admin")
    s = make_user(db, phone="01200000008")
    sub = Subject(user_id=s.id, name="x"); db.add(sub); db.flush()
    lec = Lecture(user_id=s.id, subject_id=sub.id, title="t", source="text", status="awaiting_approval", transcript="x")
    db.add(lec); db.flush()
    run = AgentRun(user_id=s.id, goal="study_pack", lecture_id=lec.id, idem_key="k", status="awaiting_approval", state={})
    db.add(run); db.commit()
    c, h = login("01200000007")
    assert c.get("/api/admin/runs", headers=h).json()[0]["approved"] is False
    assert c.post(f"/api/admin/runs/{run.id}/approve", headers=h).status_code == 200
    assert c.get("/api/admin/runs", headers=h).json()[0]["approved"] is True
    assert c.post("/api/admin/runs/99999/approve", headers=h).status_code == 409


def test_full_approval_journey_through_worker_with_nonempty_trace(db):
    from app.core.settings_store import set_setting
    from app.jobs import worker
    from app.lectures import service
    from app.models import AgentRun, Lecture
    from conftest import FakeProvider, GOOD_PACK, LECTURE
    make_user(db, phone="01200000009", role="admin")
    s = make_user(db, phone="01200000010")
    set_setting(db, "approval_cost_threshold_usd", "0"); db.commit()
    sub = service.create_subject(db, s, "مادة")
    lec, _ = service.ingest(db, s, sub.id, "t", LECTURE.encode()); db.commit()
    p = FakeProvider(GOOD_PACK)
    while worker.run_once(db, p):
        pass
    db.expire_all()
    run = db.scalar(select(AgentRun))
    assert run.status == "awaiting_approval" and p.calls == 0 and db.get(Lecture, lec.id).status == "awaiting_approval"
    c, h = login("01200000009")
    assert c.post(f"/api/admin/runs/{run.id}/approve", headers=h).status_code == 200
    while worker.run_once(db, p):
        pass
    db.expire_all()
    assert db.get(Lecture, lec.id).status == "ready" and p.calls == 1
    row = [r for r in c.get("/api/admin/runs", headers=h).json() if r["id"] == run.id][0]
    assert row["status"] == "done" and row["llm_calls"] == 1
    trace = c.get(f"/api/admin/runs/{run.id}", headers=h).json()
    tools = [t["tool"] for t in trace["steps"]]
    assert "generate_pack" in tools and "persist_pack" in tools and len(tools) >= 6
    assert all("text" not in t and "output" not in t for t in trace["steps"])  # no lecture content exposed


def test_whatsapp_number_has_no_default_and_is_validated(db):
    from app.core.settings_store import get_setting
    make_user(db, phone="01200000021", role="admin")
    assert get_setting(db, "whatsapp_number") == ""  # no silent fallback to anyone's personal number
    c, h = login("01200000021")
    for bad in ("+201234567890", "12 34", "abc", "123"):
        assert c.put("/api/admin/settings", json={"values": {"whatsapp_number": bad}}, headers=h).status_code == 422
    assert c.put("/api/admin/settings", json={"values": {"whatsapp_number": "201234567890"}}, headers=h).status_code == 200
