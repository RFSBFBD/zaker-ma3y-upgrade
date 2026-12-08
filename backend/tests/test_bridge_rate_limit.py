"""The signup rate limit keys on the student's address, not on the shared address Render's proxy shows.

Launch blocker this pins down: every signup that came through the Pages bridge shared one bucket, so ten
attempts from anybody locked signup for the whole site for an hour.
"""
from fastapi.testclient import TestClient

from app.core import config
from app.main import app


def _bridge(monkeypatch, ip: str = "41.33.10.50", secret: str = "s3cret") -> dict[str, str]:
    s = config.get_settings()
    monkeypatch.setattr(s, "trust_proxy", True)
    monkeypatch.setattr(s, "proxy_secret", secret)
    return {"x-nibras-client-ip": ip, "x-nibras-proxy-secret": secret}


def _signup(client: TestClient, phone: str, headers: dict[str, str]):
    return client.post("/api/auth/signup", headers=headers, json={
        "name": "طالب", "phone": phone, "password": "student-pass-123",
        "faculty_id": "pharmacy", "level": 2, "stage": "basic"})


def test_eleven_signups_through_the_bridge_hit_the_limit_on_the_eleventh(monkeypatch, db):
    headers = _bridge(monkeypatch)
    c = TestClient(app)
    codes = [_signup(c, f"0109000{i:04d}", headers).status_code for i in range(11)]
    assert 429 not in codes[:10], codes
    assert codes[10] == 429, codes


def test_a_different_student_through_the_bridge_is_not_blocked(monkeypatch, db):
    """One student exhausting their own bucket must not lock out the next one."""
    first = _bridge(monkeypatch, ip="41.33.10.50")
    c = TestClient(app)
    for i in range(10):
        _signup(c, f"0109100{i:04d}", first)
    other = _bridge(monkeypatch, ip="41.33.10.51")
    assert _signup(c, "01092000001", other).status_code == 202
