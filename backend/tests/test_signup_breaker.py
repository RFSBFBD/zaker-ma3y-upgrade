"""Platform-wide signup circuit breaker: a flood from rotating addresses must stop at the endpoint, not per IP."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.main import app
from app.models import RateEvent

BODY = {"name": "طالب", "phone": "01280009901", "password": "student-pass-123",
        "faculty_id": "pharmacy", "level": 2, "stage": "basic"}


def _fill_global(db, n: int) -> None:
    now = datetime.now(timezone.utc)
    for i in range(n):
        db.add(RateEvent(key="signup:global", ts=now - timedelta(seconds=i)))
    db.commit()


def test_global_breaker_blocks_signup_even_from_a_brand_new_ip(db):
    _fill_global(db, 300)
    r = TestClient(app).post("/api/auth/signup", json={**BODY, "phone": "01280009911"},
                             headers={"cf-connecting-ip": "203.0.113.77"})
    assert r.status_code == 429 and r.json()["detail"] == "rate_limited", r.text


def test_under_the_ceiling_signup_still_works_and_counts(db):
    _fill_global(db, 299)
    r = TestClient(app).post("/api/auth/signup", json={**BODY, "phone": "01280009912"},
                             headers={"cf-connecting-ip": "203.0.113.78"})
    assert r.status_code == 201, r.text
    n = db.scalar(select(func.count()).select_from(RateEvent).where(RateEvent.key == "signup:global")) or 0
    assert n == 300


def test_breaker_does_not_replace_the_per_ip_limit(db):
    # 10 signups already recorded for one address: the per-IP cap still answers, with the global counter nearly empty.
    now = datetime.now(timezone.utc)
    # trust_proxy is off in tests, so client_ip falls back to the socket peer ("testclient") — that is the key
    # the per-IP limiter uses here.
    for _ in range(10):
        db.add(RateEvent(key="signup:testclient", ts=now))
    db.commit()
    r = TestClient(app).post("/api/auth/signup", json={**BODY, "phone": "01280009913"})
    assert r.status_code == 429, r.text
