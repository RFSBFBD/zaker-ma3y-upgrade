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


def test_health_reports_the_build_version(monkeypatch):
    """A deploy you cannot identify is a deploy you cannot verify: Render serves an image id, not a commit, so /api/health
    carries the commit the image was built from. No GIT_SHA in the environment (local, tests) -> null, never a guess."""
    from app.main import create_app
    monkeypatch.delenv("GIT_SHA", raising=False)
    assert TestClient(create_app()).get("/api/health").json() == {"ok": True, "version": None}
    monkeypatch.setenv("GIT_SHA", "a5b279d3349ef5d17527e577fc9befa3ae36394d")
    assert TestClient(create_app()).get("/api/health").json()["version"] == "a5b279d3349ef5d17527e577fc9befa3ae36394d"
