from fastapi.testclient import TestClient

from app.main import app


def test_api_responses_are_not_sniffable_or_cacheable(db):
    r = TestClient(app).get("/api/meta")
    assert r.status_code == 200
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "same-origin"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"


def test_health_also_carries_the_headers(db):
    r = TestClient(app).get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff"


def test_hsts_only_when_secure_cookies_are_on(db, monkeypatch):
    from app.core import config
    s = config.get_settings()
    monkeypatch.setattr(s, "secure_cookies", True, raising=False)
    r = TestClient(app).get("/api/health")
    assert r.headers["strict-transport-security"].startswith("max-age=31536000")
