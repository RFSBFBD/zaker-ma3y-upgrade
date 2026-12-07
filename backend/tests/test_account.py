import os
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.lectures import service
from app.main import app
from app.models import AgentRun, Lecture, Subject, Upload, User, SessionRow
from app.jobs import worker
from conftest import LECTURE, make_user, purge_now

PH = "01200000101"


def login(phone, pw="password123"):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"phone": phone, "password": pw})
    assert r.status_code == 200
    return c, {"x-csrf-token": r.json()["csrf"]}


def test_profile_edit_validates_and_cannot_change_phone(db):
    make_user(db, phone=PH)
    c, h = login(PH)
    ok = c.patch("/api/me/profile", json={"name": "اسم جديد", "faculty_id": "dentistry", "level": 3, "stage": "clinical"}, headers=h)
    assert ok.status_code == 200 and ok.json()["user"]["name"] == "اسم جديد" and ok.json()["user"]["level"] == 3
    assert c.patch("/api/me/profile", json={"name": "x", "faculty_id": "dentistry", "level": 3, "stage": "clinical"}, headers=h).status_code == 422
    assert c.patch("/api/me/profile", json={"name": "اسم", "faculty_id": "nope", "level": 3, "stage": "clinical"}, headers=h).status_code == 422
    assert c.patch("/api/me/profile", json={"name": "اسم", "faculty_id": "dentistry", "level": 99, "stage": "clinical"}, headers=h).status_code == 422
    c.patch("/api/me/profile", json={"name": "اسم", "faculty_id": "dentistry", "level": 3, "stage": "clinical", "phone": "01999999999"}, headers=h)
    assert c.get("/api/me").status_code == 200 and db.scalar(select(User).where(User.phone == PH))  # phone unchanged
    assert TestClient(app).patch("/api/me/profile", json={}).status_code in (401, 403)  # needs auth


def test_profile_edit_requires_csrf(db):
    make_user(db, phone=PH)
    c, _ = login(PH)
    assert c.patch("/api/me/profile", json={"name": "اسم", "faculty_id": "dentistry", "level": 3, "stage": "clinical"}).status_code == 403


def test_password_change_needs_current_password_and_ends_other_sessions(db):
    make_user(db, phone=PH)
    c1, h1 = login(PH)
    c2, h2 = login(PH)
    assert c1.post("/api/me/password", json={"current_password": "WRONG-pass", "new_password": "newpassword1"}, headers=h1).status_code == 403
    assert c1.post("/api/me/password", json={"current_password": "password123", "new_password": "short"}, headers=h1).status_code == 422
    assert c1.post("/api/me/password", json={"current_password": "password123", "new_password": "newpassword1"}, headers=h1).status_code == 204
    assert c1.get("/api/me").status_code == 200  # this session stays
    assert c2.get("/api/me").status_code == 401  # the other one is ended
    assert TestClient(app).post("/api/auth/login", json={"phone": PH, "password": "password123"}).status_code == 401
    assert TestClient(app).post("/api/auth/login", json={"phone": PH, "password": "newpassword1"}).status_code == 200


def test_password_change_is_rate_limited(db):
    make_user(db, phone=PH)
    c, h = login(PH)
    codes = [c.post("/api/me/password", json={"current_password": "bad-pass-1", "new_password": "newpassword1"}, headers=h).status_code for _ in range(7)]
    assert codes[:5] == [403] * 5 and 429 in codes[5:]


def test_account_deletion_erases_content_and_blocks_login(db):
    u = make_user(db, phone=PH)
    sub = service.create_subject(db, u, "مادة")
    lec, _ = service.ingest(db, u, sub.id, "t", LECTURE.encode())
    db.commit()
    while worker.run_once(db, None):
        pass
    c, h = login(PH)
    assert c.post("/api/flashcards", json={"front": "q", "back": "a"}, headers=h).status_code == 201
    assert c.post("/api/quota-request", json={}, headers=h).status_code == 201
    assert c.post("/api/me/delete", json={"password": "password123", "confirm": "غلط"}, headers=h).status_code == 422
    assert c.post("/api/me/delete", json={"password": "wrong-pass", "confirm": "احذف حسابي"}, headers=h).status_code == 403
    assert c.get("/api/me").status_code == 200  # nothing deleted by the refused attempts
    assert c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h).status_code == 204
    db.expire_all()
    assert c.get("/api/me").status_code == 401
    r = TestClient(app).post("/api/auth/login", json={"phone": PH, "password": "password123"})
    assert r.status_code == 403 and r.json()["detail"] == "account_deleted_restorable"           # correct password: told it is restorable
    assert TestClient(app).post("/api/auth/login", json={"phone": PH, "password": "wrong-password"}).status_code == 401
    uid = u.id
    assert db.scalar(select(Lecture).where(Lecture.user_id == uid)) is not None                  # grace period: nothing erased yet
    purge_now(db, uid)
    assert TestClient(app).post("/api/auth/login", json={"phone": PH, "password": "password123"}).status_code == 401
    from app.models import Flashcard, FlashcardReview, QuotaRequest
    for model in (Lecture, Subject, Upload, AgentRun, SessionRow, Flashcard, FlashcardReview, QuotaRequest):
        assert db.scalar(select(model).where(model.user_id == uid)) is None
    tomb = db.get(User, uid)
    assert tomb.role == "deleted" and tomb.name == "[محذوف]" and tomb.phone != PH and PH not in tomb.phone


def test_deleted_files_are_removed_from_disk(db):
    u = make_user(db, phone=PH)
    sub = service.create_subject(db, u, "مادة")
    lec, _ = service.ingest(db, u, sub.id, "t", LECTURE.encode())
    db.commit()
    path = db.scalar(select(Upload).where(Upload.user_id == u.id)).temp_path
    assert os.path.exists(path)
    c, h = login(PH)
    c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h)
    assert os.path.exists(path)                                                                   # still there during the grace period
    purge_now(db, u.id)
    assert not os.path.exists(path)


def test_admin_cannot_self_delete_and_other_students_are_untouched(db):
    make_user(db, phone="01200000102", role="admin")
    other = make_user(db, phone="01200000103")
    sub = service.create_subject(db, other, "مادة")
    service.ingest(db, other, sub.id, "t", LECTURE.encode()); db.commit()
    ca, ha = login("01200000102")
    assert ca.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=ha).status_code == 403
    make_user(db, phone=PH)
    c, h = login(PH)
    c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h)
    db.expire_all()
    assert db.scalar(select(Lecture).where(Lecture.user_id == other.id)) is not None


def test_reregistering_after_deletion_does_not_reset_the_trial(db):
    from datetime import datetime, timedelta, timezone
    u = make_user(db, phone=PH)
    u.trial_started_at = datetime.now(timezone.utc) - timedelta(days=10)
    db.commit()
    c, h = login(PH)
    c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h)
    purge_now(db, u.id)
    r = TestClient(app).post("/api/auth/signup", json={"name": "نفس الشخص", "phone": PH, "password": "password123", "faculty_id": "pharmacy", "level": 2, "stage": "basic"},
                             headers={"origin": "http://testserver"})
    assert r.status_code == 201, r.text
    assert r.json()["access"]["state"] == "locked" and r.json()["access"]["reason"] == "trial_ended"


def test_deleted_accounts_are_hidden_from_admin_list(db):
    make_user(db, phone="01200000102", role="admin")
    make_user(db, phone=PH)
    c, h = login(PH)
    c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h)
    ca, ha = login("01200000102")
    rows = ca.get("/api/admin/users", headers=ha).json()
    assert [x for x in rows if x["phone"] == PH and x["deleted_at"] and x["purge_at"]]            # visible to the admin during the grace period
    purge_now(db, db.scalar(select(User).where(User.phone == PH)).id)
    names = [x["name"] for x in ca.get("/api/admin/users", headers=ha).json()]
    assert "[محذوف]" not in names


def test_admin_restores_a_deleted_account_within_the_grace_period(db):
    from datetime import datetime, timedelta, timezone
    make_user(db, phone="01200000102", role="admin")
    u = make_user(db, phone=PH); uid = u.id
    sub = service.create_subject(db, u, "مادة"); db.commit()
    c, h = login(PH)
    c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h)
    ca, ha = login("01200000102")
    assert c.post(f"/api/admin/users/{uid}/restore", headers=h).status_code in (401, 403)         # the student cannot restore himself
    assert ca.post(f"/api/admin/users/{uid}/reset-code", headers=ha).status_code == 409           # no recovery code for a deleted account
    assert ca.post(f"/api/admin/users/{uid}/restore", headers=ha).status_code == 200
    assert ca.post(f"/api/admin/users/{uid}/restore", headers=ha).status_code == 409              # already restored
    c2, h2 = login(PH)                                                                            # can log in again with the old password
    assert c2.get("/api/me").status_code == 200 and [s["name"] for s in c2.get("/api/subjects").json()] == ["مادة"]
    from app.models import AuditLog
    assert db.scalar(select(AuditLog).where(AuditLog.action == "account_restored"))


def test_purge_only_erases_accounts_past_15_days_and_cannot_be_restored_after(db):
    from datetime import datetime, timedelta, timezone
    from app.identity import service as ident
    make_user(db, phone="01200000102", role="admin")
    u = make_user(db, phone=PH); keep = make_user(db, phone="01200000104")
    c, h = login(PH); c.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h)
    db.expire_all(); db.get(User, u.id).deleted_at = datetime.now(timezone.utc) - timedelta(days=14, hours=23); db.commit()
    assert ident.purge_expired_deleted(db) == 0 and db.get(User, u.id).role == "student"          # day 14: still kept
    db.get(User, u.id).deleted_at = datetime.now(timezone.utc) - timedelta(days=15, minutes=1); db.commit()
    assert ident.purge_expired_deleted(db) == 1 and db.get(User, u.id).role == "deleted" and db.get(User, keep.id).role == "student"
    db.commit()
    ca, ha = login("01200000102")
    assert ca.post(f"/api/admin/users/{u.id}/restore", headers=ha).status_code == 409

def test_purge_erases_notifications_push_devices_reset_codes_and_error_log(db):
    """Erasing an account must leave nothing behind: the notifications, the devices allowed to receive push,
    the admin-issued reset codes and the error log entries all belong to the student."""
    from datetime import datetime, timedelta, timezone
    from app.models import ErrorLog, Notification, PasswordReset, PushSub
    u = make_user(db, phone="01200000110")
    other = make_user(db, phone="01200000111")
    db.add_all([
        Notification(user_id=u.id, text="محاضرتك جاهزة"),
        PushSub(user_id=u.id, endpoint="https://push.example.test/abc", p256dh="key", auth="secret"),
        PasswordReset(user_id=u.id, code_hash="a" * 64, expires_at=datetime.now(timezone.utc) + timedelta(days=1)),
        ErrorLog(user_id=u.id, source="ai", code="provider_error", detail="upstream 401"),
        Notification(user_id=other.id, text="بتاع طالب تاني"),
        PushSub(user_id=other.id, endpoint="https://push.example.test/xyz", p256dh="key2", auth="secret2"),
    ])
    db.commit()
    purge_now(db, u.id)
    for model in (Notification, PushSub, PasswordReset, ErrorLog):
        assert db.scalar(select(model).where(model.user_id == u.id)) is None, model.__name__
    assert db.scalar(select(Notification).where(Notification.user_id == other.id)) is not None
    assert db.scalar(select(PushSub).where(PushSub.user_id == other.id)) is not None
