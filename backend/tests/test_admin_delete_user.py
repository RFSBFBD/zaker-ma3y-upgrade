"""An admin can remove an account from the panel, and cannot remove their own.

The panel had activate / lock / quota / restore and no delete, so an orphan test account could only be removed by hand in
the database. The delete is the same soft delete the student's own flow uses (15-day grace, restorable), and it refuses
the one target that would lock the panel for everybody.
"""
from __future__ import annotations

from sqlalchemy import select

from app.models import AuditLog, User
from conftest import make_user
from test_library import login

ADMIN = "01000000001"


def admin_client(db):
    admin = make_user(db, phone=ADMIN, role="admin")
    client, headers = login(ADMIN)
    return admin, client, headers


def test_admin_deletes_an_orphan_account_with_an_audit_line(db):
    admin, client, headers = admin_client(db)
    orphan = make_user(db, phone="01000000077")
    client, headers = login(ADMIN)          # log in after the users exist

    r = client.post(f"/api/admin/users/{orphan.id}/delete", headers=headers)

    assert r.status_code == 200 and r.json()["id"] == orphan.id
    db.expire_all()
    assert db.get(User, orphan.id).deleted_at is not None
    row = db.scalar(select(AuditLog).where(AuditLog.action == "account_deleted_by_admin"))
    assert row is not None and row.actor_id == admin.id and row.detail["user_id"] == orphan.id


def test_an_admin_cannot_delete_their_own_account(db):
    admin, client, headers = admin_client(db)

    r = client.post(f"/api/admin/users/{admin.id}/delete", headers=headers)

    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "self_delete"
    db.expire_all()
    assert db.get(User, admin.id).deleted_at is None


def test_deleting_twice_is_refused_and_a_student_cannot_delete_anyone(db):
    admin, client, headers = admin_client(db)
    orphan = make_user(db, phone="01000000078")
    client, headers = login(ADMIN)
    assert client.post(f"/api/admin/users/{orphan.id}/delete", headers=headers).status_code == 200
    assert client.post(f"/api/admin/users/{orphan.id}/delete", headers=headers).status_code == 409

    student = make_user(db, phone="01000000079")
    sc, sh = login(student.phone)
    assert sc.post(f"/api/admin/users/{orphan.id}/delete", headers=sh).status_code in (401, 403)
