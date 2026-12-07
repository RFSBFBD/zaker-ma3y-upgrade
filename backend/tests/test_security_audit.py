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
