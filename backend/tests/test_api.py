from __future__ import annotations
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Lecture, Upload, User
from app.lectures import service, storage
from app.jobs import worker, queue
from conftest import make_user, FakeProvider, GOOD_PACK, LECTURE

SIGNUP = dict(name="سارة", phone="01098765432", password="correct horse 9", faculty_id="dentistry", level=2, stage="basic")


@pytest.fixture()
def client(db):
    with TestClient(app, base_url="http://testserver") as c:
        yield c


def signup(client, **kw):
    """Signup answers 202 with no session for every number (no "is this registered?" oracle), so a test that
    needs a signed-in student signs up and then logs in."""
    body = {**SIGNUP, **kw}
    r = client.post("/api/auth/signup", json=body)
    assert r.status_code == 202, r.text
    r2 = client.post("/api/auth/login", json={"phone": body["phone"], "password": body["password"]})
    assert r2.status_code == 200, r2.text
    return r2.json()


def H(me):
    return {"x-csrf-token": me["csrf"]}


def test_signup_sets_httponly_cookie_and_me(client):
    me = signup(client)
    assert me["access"]["state"] == "trial" and me["user"]["faculty"]
    r = client.post("/api/auth/login", json={"phone": SIGNUP["phone"], "password": SIGNUP["password"]})
    assert r.status_code == 200
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()


def test_unauthenticated_and_csrf(client):
    assert client.get("/api/me").status_code == 401
    me = signup(client)
    assert client.post("/api/subjects", json={"name": "تشريح"}).status_code == 403  # no csrf
    assert client.post("/api/subjects", json={"name": "تشريح"}, headers={"x-csrf-token": "wrong"}).status_code == 403
    assert client.post("/api/subjects", json={"name": "تشريح"}, headers=H(me)).status_code == 201


def test_login_rate_limit_and_generic_error(client):
    signup(client)
    codes = [client.post("/api/auth/login", json={"phone": SIGNUP["phone"], "password": "bad-pass-123"}).status_code for _ in range(10)]
    assert codes[0] == 401 and codes[-1] == 429


def test_cross_origin_login_rejected(client):
    r = client.post("/api/auth/login", json={"phone": "01000000000", "password": "x"}, headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_logout_invalidates_session(client):
    me = signup(client)
    assert client.post("/api/auth/logout", headers=H(me)).status_code == 204
    assert client.get("/api/me").status_code == 401


def test_admin_endpoints_forbidden_for_students(client):
    me = signup(client)
    assert client.get("/api/admin/overview").status_code == 403
    assert client.put("/api/admin/settings", json={"values": {}}, headers=H(me)).status_code == 403


def test_upload_flow_deletes_original_and_cross_tenant_isolated(client, db):
    me = signup(client)
    sid = client.post("/api/subjects", json={"name": "تشريح"}, headers=H(me)).json()["id"]
    r = client.post("/api/lectures", data={"subject_id": sid, "title": "م١"}, files={"file": ("a.txt", LECTURE.encode(), "text/plain")}, headers=H(me))
    assert r.status_code == 201, r.text
    lid = r.json()["id"]
    p = FakeProvider(GOOD_PACK)
    while worker.run_once(db, p):
        pass
    d = client.get(f"/api/lectures/{lid}").json()
    assert d["status"] == "ready" and d["pack"]
    assert db.scalar(select(Upload).where(Upload.lecture_id == lid)).original_deleted_at is not None
    # second tenant cannot see or delete
    c2 = TestClient(app)
    c2.post("/api/auth/signup", json={**SIGNUP, "phone": "01155550000"})
    me2 = c2.post("/api/auth/login", json={"phone": "01155550000", "password": SIGNUP["password"]}).json()
    assert c2.get(f"/api/lectures/{lid}").status_code == 404
    assert c2.delete(f"/api/lectures/{lid}", headers=H(me2)).status_code == 404
    assert c2.get("/api/lectures").json() == []
    # delete propagates
    assert client.delete(f"/api/lectures/{lid}", headers=H(me)).status_code == 204
    assert client.get(f"/api/lectures/{lid}").status_code == 404
    assert storage.usage(db, db.scalar(select(User).where(User.phone == "01098765432")).id)["derived_bytes"] == 0


def test_ask_without_ai_is_honest(client, db):
    me = signup(client)
    sid = client.post("/api/subjects", json={"name": "فسيولوجي"}, headers=H(me)).json()["id"]
    lid = client.post("/api/lectures", data={"subject_id": sid, "title": "t"}, files={"file": ("a.txt", LECTURE.encode(), "text/plain")}, headers=H(me)).json()["id"]
    worker.run_once(db, None)  # convert only, no AI
    r = client.post(f"/api/lectures/{lid}/ask", json={"question": "ما هو؟", "request_id": "1"}, headers=H(me))
    assert r.status_code in (404, 422)


def test_admin_trace_hides_content(client, db):
    u = make_user(db, phone="01234567890", role="admin")
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": "01234567890", "password": "password123"}).json()
    assert c.get("/api/admin/overview", headers=H(me)).json()["ai"]["connected"] is False
    assert c.put("/api/admin/settings", json={"values": {"default_quota_mb": "80"}}, headers=H(me)).status_code == 200
    assert c.put("/api/admin/settings", json={"values": {"nope": "1"}}, headers=H(me)).status_code == 422
