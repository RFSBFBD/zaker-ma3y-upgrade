"""Route-by-route authorization sweep. Scoped local check: it proves every registered API route refuses
anonymous callers, that students cannot reach admin routes, and that writes need the CSRF token.
It is not a penetration test."""
import re
import pytest
from fastapi.testclient import TestClient

from app.main import app
from conftest import make_user

# Not session-based: this route is guarded by the internal key header instead of a login and a CSRF token.
# It is covered by tests/test_inline_jobs.py (403 without the key, 200 with it).
INTERNAL = {("POST", "/api/internal/tick")}
PUBLIC = {("GET", "/api/meta"), ("POST", "/api/auth/signup"), ("POST", "/api/auth/login"), ("POST", "/api/auth/reset"), ("GET", "/api/health"), ("GET", "/api/ready")}


def routes():
    out = []
    for path, ops in app.openapi()["paths"].items():
        for m in ops:
            if m.upper() in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                out.append((m.upper(), re.sub(r"\{[^}]+\}", "1", path)))
    return sorted(set(out))


def test_the_sweep_actually_sees_routes():
    assert len(routes()) >= 30


@pytest.mark.parametrize("method,path", routes())
def test_anonymous_is_refused_everywhere_except_public_routes(method, path, db):
    if (method, path) in PUBLIC:
        pytest.skip("public by design")
    if (method, path) in INTERNAL:
        pytest.skip("internal key, not a session: covered by test_inline_jobs.py")
    r = TestClient(app).request(method, path, json={})
    assert r.status_code in (401, 403), (method, path, r.status_code)


@pytest.mark.parametrize("method,path", [r for r in routes() if r[1].startswith("/api/admin")])
def test_student_cannot_use_admin_routes(method, path, db):
    make_user(db, phone="01299990001")
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": "01299990001", "password": "password123"}).json()
    r = c.request(method, path, json={}, headers={"x-csrf-token": me["csrf"]})
    assert r.status_code == 403, (method, path, r.status_code)


@pytest.mark.parametrize("method,path", [r for r in routes() if r[0] in ("POST", "PUT", "PATCH", "DELETE") and r not in PUBLIC and r not in INTERNAL and r[1] != "/api/auth/logout"])
def test_writes_need_the_csrf_token(method, path, db):
    make_user(db, phone="01299990002")
    c = TestClient(app)
    c.post("/api/auth/login", json={"phone": "01299990002", "password": "password123"})
    assert c.request(method, path, json={}).status_code == 403  # logged in, but no CSRF header


def test_session_cookie_flags(db):
    make_user(db, phone="01299990003")
    r = TestClient(app).post("/api/auth/login", json={"phone": "01299990003", "password": "password123"})
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=lax" in sc


def test_api_docs_are_off_by_default():
    assert TestClient(app).get("/api/docs").status_code in (404, 401)
    assert TestClient(app).get("/api/openapi.json").status_code in (404, 401)


def test_login_error_does_not_reveal_whether_the_number_exists(db):
    make_user(db, phone="01299990004")
    a = TestClient(app).post("/api/auth/login", json={"phone": "01299990004", "password": "wrong-password"})
    b = TestClient(app).post("/api/auth/login", json={"phone": "01299990099", "password": "wrong-password"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
