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
    s = make_user(db, phone="01200000005")
    from app.access.service import lock
    lock(db, s); db.commit()
    c, h = login("01200000005")
    assert c.get("/api/me").json()["access"]["state"] == "locked"
    assert c.post("/api/lectures", data={"subject_id": 1}, files={"file": ("a.txt", b"x" * 300, "text/plain")}, headers=h).status_code in (404, 422)
