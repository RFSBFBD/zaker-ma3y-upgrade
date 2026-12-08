from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, PasswordReset, User
from app.core.settings_store import set_setting
from conftest import make_user
from test_library import login

H = {"Origin": "http://testserver"}
BODY = {"name": "طالب", "password": "student-pass-123", "faculty_id": "dentistry", "level": 2, "stage": "basic"}


def _signup(phone):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={**BODY, "phone": phone}, headers=H)
    assert r.status_code == 202, r.text
    # signup answers 202 with no session now: sign in exactly like the page does, then use that session.
    lr = c.post("/api/auth/login", json={"phone": phone, "password": BODY["password"]}, headers=H)
    assert lr.status_code == 200, lr.text
    return c, {"x-csrf-token": lr.json()["csrf"], **H}, lr.json()


def test_new_signup_is_pending_locked_and_trial_has_not_started(db):
    set_setting(db, "require_phone_verification", "1"); db.commit()
    c, h, me = _signup("01290001001")
    assert me["access"]["state"] == "locked" and me["access"]["reason"] == "phone_unverified"
    u = db.scalar(select(User).where(User.phone == "01290001001")); assert u.phone_pending
    assert c.post("/api/subjects", json={"name": "مادة"}, headers=h).status_code != 201               # cannot study while pending


def test_admin_allow_lets_student_in_and_starts_the_trial(db):
    set_setting(db, "require_phone_verification", "1"); db.commit()
    make_user(db, phone="01290002000", role="admin")
    c, h, _ = _signup("01290002001")
    u = db.scalar(select(User).where(User.phone == "01290002001")); u.trial_started_at = datetime.now(timezone.utc) - timedelta(days=9); db.commit()
    sc, sh = login("01290002000"); ac = sc
    assert c.post(f"/api/admin/users/{u.id}/phone-allow", headers=h).status_code in (401, 403)       # students cannot allow themselves
    ah = sh
    assert ac.post(f"/api/admin/users/{u.id}/phone-allow", headers=ah).status_code == 200
    me = c.get("/api/me").json()
    assert me["access"]["state"] == "trial" and me["access"]["days_left"] >= 2                        # trial started now, not 9 days ago
    assert ac.post(f"/api/admin/users/{u.id}/phone-allow", headers=ah).status_code == 409            # already verified


def test_code_flow_single_use_hashed_expiry_one_active_and_rate_limit(db):
    set_setting(db, "require_phone_verification", "1"); db.commit()
    make_user(db, phone="01290003000", role="admin")
    c, h, _ = _signup("01290003001")
    u = db.scalar(select(User).where(User.phone == "01290003001"))
    ac, ah = login("01290003000")
    r = ac.post(f"/api/admin/users/{u.id}/verify-code", headers=ah); assert r.status_code == 200
    code = r.json()["code"]; assert len(code) == 8 and code.isdigit() and r.json()["expires_in_min"] == 30
    row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == u.id, PasswordReset.purpose == "verify")); assert code not in row.code_hash
    assert all(code not in str(a.detail) for a in db.scalars(select(AuditLog).where(AuditLog.action == "verify_code_issued")))
    b = ac.post(f"/api/admin/users/{u.id}/verify-code", headers=ah); assert b.status_code == 409 and b.json()["detail"] == "verify_code_active"
    assert next(x for x in ac.get("/api/admin/users").json() if x["id"] == u.id)["verify_active_until"]
    assert c.post("/api/me/verify", json={"code": "00000000"}, headers=h).status_code == 422
    assert c.post("/api/me/verify", json={"code": code}, headers=h).status_code == 204
    assert c.get("/api/me").json()["access"]["state"] == "trial"
    assert c.post("/api/subjects", json={"name": "مادة"}, headers=h).status_code == 201               # works after verification
    assert c.post("/api/me/verify", json={"code": code}, headers=h).status_code == 422                # no longer pending
    assert ac.post(f"/api/admin/users/{u.id}/verify-code", headers=ah).status_code == 409


def test_expired_code_refused_and_slot_freed(db):
    set_setting(db, "require_phone_verification", "1"); db.commit()
    make_user(db, phone="01290004000", role="admin")
    c, h, _ = _signup("01290004001"); u = db.scalar(select(User).where(User.phone == "01290004001"))
    ac, ah = login("01290004000")
    code = ac.post(f"/api/admin/users/{u.id}/verify-code", headers=ah).json()["code"]
    row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == u.id, PasswordReset.purpose == "verify")); row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1); db.commit()
    assert c.post("/api/me/verify", json={"code": code}, headers=h).status_code == 422
    assert ac.post(f"/api/admin/users/{u.id}/verify-code", headers=ah).status_code == 200


def test_verification_attempts_are_rate_limited_and_a_verify_code_cannot_reset_a_password(db):
    set_setting(db, "require_phone_verification", "1"); db.commit()
    make_user(db, phone="01290005000", role="admin")
    c, h, _ = _signup("01290005001"); u = db.scalar(select(User).where(User.phone == "01290005001"))
    ac, ah = login("01290005000")
    code = ac.post(f"/api/admin/users/{u.id}/verify-code", headers=ah).json()["code"]
    r = TestClient(app).post("/api/auth/reset", json={"phone": "01290005001", "code": code, "new_password": "other-pass-12345"}, headers=H)
    assert r.status_code == 422                                                                       # purposes are separate
    codes = [c.post("/api/me/verify", json={"code": f"{i:08d}"}, headers=h).status_code for i in range(6)]
    assert codes[:4] == [422] * 4 and 429 in codes[4:]


def test_setting_off_means_signup_is_not_pending_and_admin_and_existing_users_are_unaffected(db):
    set_setting(db, "require_phone_verification", "0"); db.commit()
    _, _, me = _signup("01290006001")
    assert me["access"]["state"] == "trial"
    set_setting(db, "require_phone_verification", "1"); db.commit()
    u = make_user(db, phone="01290006002")
    assert not u.phone_pending
    ac, ah = login("01290006002"); assert ac.get("/api/me").json()["access"]["state"] == "trial"
