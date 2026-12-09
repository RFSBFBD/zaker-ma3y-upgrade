"""A 429 benches the key for as long as the provider asked, not a flat 15 minutes.

A free tier of 20 requests a minute was going out of service for a quarter of an hour after one busy second.
"""
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.models import AiProviderRow
from app.orchestration import registry, router as router_mod
from app.orchestration.provider import OpenAICompatProvider, RateLimited, TransientProviderError, _retry_after
from test_ai_router import _setup


def _resp(headers: dict) -> httpx.Response:
    return httpx.Response(429, headers=headers, json={})


def test_retry_after_reads_plain_seconds():
    assert _retry_after(_resp({"retry-after": "12"})) == 12.0


def test_retry_after_reads_the_openai_style_reset_header():
    assert _retry_after(_resp({"x-ratelimit-reset-requests": "6m0s"})) == 360.0
    assert _retry_after(_resp({"x-ratelimit-reset-tokens": "1h"}) ) == 3600.0


def test_retry_after_is_none_when_the_provider_says_nothing():
    assert _retry_after(_resp({})) is None


def test_a_429_carries_the_wait_it_asked_for():
    p = OpenAICompatProvider("k", "https://x.example", "m",
                             client=httpx.Client(transport=httpx.MockTransport(lambda req: _resp({"retry-after": "7"}))))
    with pytest.raises(RateLimited) as ei:
        p.generate("s", "p")
    assert str(ei.value) == "http_429" and ei.value.retry_after == 7.0


def test_the_router_benches_the_key_for_the_wait_it_asked_for(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771111", [("k1", "openai_compat", {"base_url": "https://one.example", "model": "m"})])
    p = registry.resolve(db, "qa", user_id=uid)
    cand = p.candidates[0]
    t0 = datetime.now(timezone.utc)
    router_mod.Router._cool_down_after(cand, RateLimited("http_429", 12))
    db.expire_all()
    row = db.get(AiProviderRow, cand.row_id)
    wait = (row.cooldown_until - t0).total_seconds()
    assert 10 <= wait <= 14, wait          # 12 seconds, not 15 minutes


def test_a_429_without_a_header_keeps_the_old_default(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771112", [("k2", "openai_compat", {"base_url": "https://two.example", "model": "m"})])
    p = registry.resolve(db, "qa", user_id=uid)
    cand = p.candidates[0]
    t0 = datetime.now(timezone.utc)
    router_mod.Router._cool_down_after(cand, TransientProviderError("http_429"))
    db.expire_all()
    row = db.get(AiProviderRow, cand.row_id)
    wait = (row.cooldown_until - t0).total_seconds()
    assert 14 * 60 <= wait <= 16 * 60, wait
