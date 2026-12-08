"""Security regression tests added by the audit (rate-limit window bug, proxy IP, production secrets)."""
from __future__ import annotations
import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from app.core.security import rate_limit
from app.models import RateEvent


def test_short_window_limiter_does_not_erase_long_window_events(db):
    # 8 failed logins inside a 600 s window, then someone calls a 60 s limiter: login counter must survive.
    old = datetime.now(timezone.utc) - timedelta(seconds=300)
    for _ in range(8):
        db.add(RateEvent(key="login:01000000000", ts=old))
    db.commit()
    assert rate_limit(db, "quiz:1", 20, 60) is True
    db.commit()
    assert rate_limit(db, "login:01000000000", 8, 600) is False, "login limit was reset by an unrelated limiter"


def test_rate_limit_still_expires_own_old_events(db):
    old = datetime.now(timezone.utc) - timedelta(seconds=700)
    for _ in range(8):
        db.add(RateEvent(key="login:01000000001", ts=old))
    db.commit()
    assert rate_limit(db, "login:01000000001", 8, 600) is True


def test_client_ip_uses_forwarded_only_when_trusted(monkeypatch):
    from starlette.requests import Request
    from app.core import config
    from app.api.deps import client_ip

    def req(xff):
        return Request({"type": "http", "headers": [(b"x-forwarded-for", xff.encode())], "client": ("172.18.0.5", 1234), "method": "GET", "path": "/"})
    s = config.get_settings()
    monkeypatch.setattr(s, "trust_proxy", False)
    assert client_ip(req("1.2.3.4")) == "172.18.0.5"
    monkeypatch.setattr(s, "trust_proxy", True)
    assert client_ip(req("1.2.3.4")) == "1.2.3.4"
    assert client_ip(req("6.6.6.6, 1.2.3.4")) == "1.2.3.4"   # the proxy-appended hop wins over a client-supplied one


def test_production_requires_real_tombstone_secret():
    from app.core.config import Settings, check_production_secrets
    check_production_secrets(Settings(secure_cookies=False))
    with pytest.raises(RuntimeError):
        check_production_secrets(Settings(secure_cookies=True))
    check_production_secrets(Settings(secure_cookies=True, tombstone_secret="x" * 32))


# ---------------------------------------------------------------- accounts and limits

def test_forged_forwarded_ip_from_a_public_peer_is_ignored(monkeypatch):
    """The Render URL is public: without the peer check, anyone could pick their own rate-limit key."""
    from starlette.requests import Request
    from app.core import config
    from app.api.deps import client_ip

    def req(peer, cf):
        return Request({"type": "http", "headers": [(b"cf-connecting-ip", cf.encode())], "client": (peer, 1234), "method": "GET", "path": "/"})
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    assert client_ip(req("8.8.8.8", "1.2.3.4")) == "8.8.8.8"        # public peer: the header is a forgery, ignored
    assert client_ip(req("172.18.0.5", "1.2.3.4")) == "1.2.3.4"     # the bundled nginx / Docker network
    assert client_ip(req("104.16.1.1", "1.2.3.4")) == "1.2.3.4"     # a Cloudflare edge address


def test_password_rules_block_the_three_obvious_passwords():
    from app.core.security import password_problem
    assert password_problem("01012345678", "01012345678")   # the student's own number
    assert password_problem("12345678901")                  # digits only
    assert password_problem("aaaaaaaaaa")                   # one character repeated
    assert password_problem("password123") is None


def test_duplicate_signup_does_not_confirm_the_number(db):
    """Before: 422 «الرقم ده مسجل قبل كده» told anyone which numbers have accounts."""
    from fastapi.testclient import TestClient
    from sqlalchemy import func, select
    from app.main import app
    from app.models import AuditLog, User

    body = dict(name="سارة", phone="01098765001", password="correct horse 9", faculty_id="dentistry", level=2, stage="basic")
    with TestClient(app, base_url="http://testserver") as c:
        first = c.post("/api/auth/signup", json=body)
        r = c.post("/api/auth/signup", json={**body, "name": "شخص تاني"})
    # Identical status, body and headers: nothing in the answer tells a fresh number from a registered one.
    assert first.status_code == r.status_code == 202
    assert first.json() == r.json() == {"status": "pending"}
    assert ("set-cookie" in first.headers) is False and ("set-cookie" in r.headers) is False
    assert db.scalar(select(func.count()).select_from(User).where(User.phone == "01098765001")) == 1
    log = db.scalars(select(AuditLog).where(AuditLog.action == "signup_duplicate_attempt")).all()
    assert len(log) == 1 and "01098765001" not in str(log[0].detail), "the audit row keeps a hash, not the number"


def test_signup_attempts_are_capped_per_number(db):
    """A per-number cap is what makes signup useless as a mass enumeration oracle."""
    from fastapi.testclient import TestClient
    from app.main import app

    body = dict(name="سارة", phone="01098765002", password="correct horse 9", faculty_id="dentistry", level=2, stage="basic")
    with TestClient(app, base_url="http://testserver") as c:
        codes = [c.post("/api/auth/signup", json=body).status_code for _ in range(4)]
    assert codes[0] == 202 and codes[3] == 429
