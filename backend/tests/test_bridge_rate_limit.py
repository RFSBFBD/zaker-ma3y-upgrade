"""Network rate limits are flood breakers, not per-student quotas.

Launch blocker this pins down: behind the Pages bridge every signup shared one address, so ten attempts from
anybody locked signup for the whole site for an hour. The limits that protect against abuse are the per-number
ones (signupphone, login:{phone}) and CSRF; the network limits only have to stop a flood.
"""
from fastapi.testclient import TestClient

from app.core import config
from app.main import app

BODY = {"name": "طالب", "password": "student-pass-123", "faculty_id": "pharmacy", "level": 2, "stage": "basic"}


def _shared_address(monkeypatch, ip: str = "41.33.10.50") -> dict[str, str]:
    """Every request arrives with the same address, the way a campus NAT or a proxy looks to the app."""
    s = config.get_settings()
    monkeypatch.setattr(s, "trust_proxy", True)
    monkeypatch.setattr(s, "proxy_secret", "s3cret")
    return {"x-nibras-client-ip": ip, "x-nibras-proxy-secret": "s3cret"}


def _signup(client: TestClient, phone: str, headers: dict[str, str]):
    return client.post("/api/auth/signup", headers=headers, json={**BODY, "phone": phone})


def test_eleven_signups_from_one_address_all_pass(monkeypatch, db):
    headers = _shared_address(monkeypatch)
    c = TestClient(app)
    codes = [_signup(c, f"0109000{i:04d}", headers).status_code for i in range(11)]
    assert codes == [202] * 11, codes


def test_a_fourth_attempt_on_the_same_number_is_refused(monkeypatch, db):
    """The per-number limit is what makes signup useless as an "is this phone registered?" oracle."""
    headers = _shared_address(monkeypatch)
    c = TestClient(app)
    codes = [_signup(c, "01093000001", headers).status_code for _ in range(4)]
    assert codes[:3] == [202] * 3 and codes[3] == 429, codes


def test_thirty_logins_from_one_address_are_not_blocked(monkeypatch, db):
    headers = _shared_address(monkeypatch)
    c = TestClient(app)
    codes = [c.post("/api/auth/login", headers=headers,
                    json={"phone": f"0109400{i:04d}", "password": "wrong-pass-123"}).status_code for i in range(30)]
    assert 429 not in codes, codes
