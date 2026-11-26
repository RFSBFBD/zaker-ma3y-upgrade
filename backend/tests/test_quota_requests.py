from __future__ import annotations
from sqlalchemy import select

from app.models import AuditLog
from conftest import make_user
from test_library import login


def test_quota_request_flow_is_private_single_and_admin_resolved(db):
    make_user(db, phone="01230000001", role="admin")
    make_user(db, phone="01230000002")
    make_user(db, phone="01230000003")
    ac, ah = login("01230000001"); sc, sh = login("01230000002"); oc, oh = login("01230000003")
    assert sc.get("/api/quota-request").json() == {"status": None}
    assert sc.post("/api/quota-request", json={"note": "محتاج مساحة"}).status_code in (401, 403)            # CSRF required
    assert sc.post("/api/quota-request", json={"note": "محتاج مساحة"}, headers=sh).status_code == 201
    assert sc.post("/api/quota-request", json={}, headers=sh).status_code == 409                          # one open request
    assert sc.post("/api/quota-request", json={"note": "x" * 301}, headers=sh).status_code == 422
    assert oc.get("/api/quota-request").json() == {"status": None}                                         # not shared with others
    assert sc.get("/api/admin/quota-requests").status_code == 403                                          # students cannot list
    lst = ac.get("/api/admin/quota-requests").json()
    assert len(lst) == 1 and lst[0]["note"] == "محتاج مساحة"
    assert sc.post(f"/api/admin/quota-requests/{lst[0]['id']}/done", headers=sh).status_code == 403
    assert ac.post(f"/api/admin/quota-requests/{lst[0]['id']}/bogus", headers=ah).status_code == 404
    assert ac.post(f"/api/admin/quota-requests/{lst[0]['id']}/done", headers=ah).status_code == 200
    assert ac.get("/api/admin/quota-requests").json() == []
    assert sc.get("/api/quota-request").json() == {"status": "done"}
    assert sc.post("/api/quota-request", json={}, headers=sh).status_code == 201                           # may ask again later
    assert db.scalars(select(AuditLog.action).where(AuditLog.action == "quota_request_done")).first()
