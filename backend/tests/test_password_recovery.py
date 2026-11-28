from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, PasswordReset, SessionRow, User
from conftest import make_user
from test_library import login

H = {"Origin": "http://testserver"}


def _reset(phone, code, pw="brand-new-pass-9"):
    return TestClient(app).post("/api/auth/reset", json={"phone": phone, "code": code, "new_password": pw}, headers=H)


def test_admin_issues_code_student_resets_once_and_old_sessions_end(db):
    make_user(db, phone="01280001001", role="admin"); u = make_user(db, phone="01280001002")
    ac, ah = login("01280001001"); sc, sh = login("01280001002")
    assert sc.post(f"/api/admin/users/{u.id}/reset-code", headers=sh).status_code == 403          # students cannot issue codes
    r = ac.post(f"/api/admin/users/{u.id}/reset-code", headers=ah); assert r.status_code == 200
    code = r.json()["code"]; assert len(code) == 8 and code.isdigit() and r.json()["expires_in_min"] == 30
    row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == u.id)); assert code not in row.code_hash   # only a hash is stored
    log = db.scalars(select(AuditLog).where(AuditLog.action == "reset_code_issued")).all()
    assert log and all(code not in str(a.detail) for a in log)
    assert _reset("01280001002", "00000000").status_code == 422                                      # wrong code
    assert _reset("01280001002", code, "short").status_code == 422                                   # weak password keeps the code valid
    assert _reset("01280001002", code).status_code == 204
    assert _reset("01280001002", code, "another-pass-12345").status_code == 422                      # single use
    assert db.scalar(select(SessionRow).where(SessionRow.user_id == u.id)) is None                   # old sessions ended
    lc = TestClient(app)
    assert lc.post("/api/auth/login", json={"phone": "01280001002", "password": "brand-new-pass-9"}, headers=H).status_code == 200


def test_new_code_cancels_old_expired_code_and_unknown_phone_look_the_same(db):
    make_user(db, phone="01280002001", role="admin"); u = make_user(db, phone="01280002002")
    ac, ah = login("01280002001")
    c1 = ac.post(f"/api/admin/users/{u.id}/reset-code", headers=ah).json()["code"]
    blocked = ac.post(f"/api/admin/users/{u.id}/reset-code", headers=ah)
    assert blocked.status_code == 409 and blocked.json()["detail"] == "reset_code_active"     # no second code while one is valid
    assert next(x for x in ac.get("/api/admin/users").json() if x["id"] == u.id)["reset_active_until"]
    assert _reset("01280002002", c1).status_code == 204                                         # using it frees the slot
    c3 = ac.post(f"/api/admin/users/{u.id}/reset-code", headers=ah).json()["code"]
    for r in db.scalars(select(PasswordReset).where(PasswordReset.user_id == u.id, PasswordReset.used_at.is_(None))):
        r.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    a = _reset("01280002002", c3); b = _reset("01299999999", c3)
    assert a.status_code == b.status_code == 422 and a.json() == b.json() == {"detail": "reset_code_invalid"}


def test_reset_attempts_are_rate_limited(db):
    make_user(db, phone="01280003002")
    codes = [_reset("01280003002", f"{i:08d}").status_code for i in range(7)]
    assert codes[:5] == [422] * 5 and codes[5:] == [429, 429]


def test_same_network_signups_are_counted_for_admin_only_as_a_signal(db):
    make_user(db, phone="01280004001", role="admin")
    for i in range(3):
        r = TestClient(app).post("/api/auth/signup", json={"name": "طالب", "phone": f"0128000410{i}", "password": "student-pass-123", "faculty_id": "dentistry", "level": 2, "stage": "basic"}, headers=H)
        assert r.status_code == 201, r.text
    ac, _ = login("01280004001")
    us = {u["phone"]: u for u in ac.get("/api/admin/users").json()}
    assert all(us[f"0128000410{i}"]["same_network_signups"] >= 3 for i in range(3))
    assert all(u.status != "locked" for u in db.scalars(select(User)).all() if u.phone.startswith("0128000410"))   # signal only, nothing blocked


def test_expiry_frees_the_slot_and_code_lives_30_minutes(db):
    make_user(db, phone="01280005001", role="admin"); u = make_user(db, phone="01280005002")
    ac, ah = login("01280005001")
    ac.post(f"/api/admin/users/{u.id}/reset-code", headers=ah)
    row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == u.id))
    assert 29 * 60 <= (row.expires_at - row.created_at).total_seconds() <= 31 * 60
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1); db.commit()
    assert ac.post(f"/api/admin/users/{u.id}/reset-code", headers=ah).status_code == 200
