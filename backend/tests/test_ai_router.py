"""The AI router: lanes and difficulty, health-based order, racing, failover, and the numbers the admin sees.

Every provider here is a fake HTTP endpoint (httpx.MockTransport): no real vendor is called, no key is real.
"""
from __future__ import annotations
import time

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.settings_store import set_setting
from app.models import AiCallLog, AiProviderRow, AiRoute, ErrorLog
from app.orchestration import health, registry
from app.orchestration import router as router_mod
from app.orchestration.provider import ProviderError, TransientProviderError
from conftest import make_user
from test_library import login

OK_BODY = {"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


@pytest.fixture(autouse=True)
def _fresh_router(db):
    """Health and race counters live in the process: every test starts from an empty board."""
    health.BOARD.reset()
    router_mod.reset_race_stats()
    set_setting(db, "ai_preset_auto", "0")      # these tests exercise the router, not the admin's automatic split
    db.commit()
    yield
    health.BOARD.reset()
    router_mod.reset_race_stats()


def _world(behaviour: dict | None = None, seen: list | None = None, delay: dict | None = None):
    """A fake provider world: a host -> status code, or a list of codes consumed in order, plus an optional delay."""
    queues = {k: (list(v) if isinstance(v, list) else [v]) for k, v in (behaviour or {}).items()}

    def handler(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        if seen is not None:
            seen.append(host)
        if delay and delay.get(host):
            time.sleep(delay[host])
        q = queues.get(host)
        code = q.pop(0) if q else 200
        return httpx.Response(code, json=OK_BODY if code == 200 else {"error": "x"})
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def _setup(db, monkeypatch, phone, specs):
    """An admin plus the providers in ``specs`` [(name, kind, extra body)], created through the real admin API."""
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    db.execute(delete(AiCallLog)); db.execute(delete(AiProviderRow)); db.execute(delete(AiRoute)); db.commit()
    u = make_user(db, phone=phone, role="admin")
    ac, ah = login(phone)
    ids = {}
    for name, kind, extra in specs:
        body = {"name": name, "kind": kind, "api_key": f"key-{name}-9999", "priority": 100, **extra}
        if body["kind"] in ("gemini", "openai_compat", "anthropic", "openrouter") and "daily_usd" not in body:
            body["daily_usd"] = 1.0   # a paid row needs a money ceiling before it can be saved
        r = ac.post("/api/admin/ai/providers", json=body, headers=ah)
        assert r.status_code == 201, r.text
        ids[name] = r.json()["id"]
    # A provider only takes part once it has a role: the first one is primary, the rest are fallbacks.
    first = specs[0][0]
    for name, _kind, _extra in specs:
        role = "primary" if name == first else "fallback"
        assert ac.put(f"/api/admin/ai/providers/{ids[name]}/role", json={"role": role}, headers=ah).status_code == 200
    return ac, ah, ids, u.id


def _logs(db):
    db.expire_all()
    return list(db.scalars(select(AiCallLog).order_by(AiCallLog.id)))


def test_heavy_work_is_escalated_to_the_paid_tier_and_light_work_stays_on_the_primary(db, monkeypatch):
    """The escalation itself: light work follows the primary, heavy work goes to the paid tier.

    The scope is opened to "all" here on purpose: this test is about escalation, and under the default policy (student
    content never on a training tier) the free key would not serve a summary at all — that rule has its own tests in
    test_free_tier_policy.py."""
    seen: list[str] = []
    monkeypatch.setattr(registry, "client_factory", _world({}, seen))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771001", [
        ("free-k", "cloudflare", {"account_id": "acct1", "model": "cm"}),
        ("paid-k", "openai_compat", {"base_url": "https://paid.example", "model": "m"}),
    ])
    set_setting(db, "ai_free_scope", "all")
    db.commit()
    p = registry.resolve(db, "summary", user_id=uid)
    assert isinstance(p, router_mod.Router)
    p.generate("s", "سؤال قصير")                       # light: the admin's primary (the free key) leads
    assert seen == ["api.cloudflare.com"]
    seen.clear()
    p2 = registry.resolve(db, "summary", user_id=uid)
    p2.generate("s", "نص طويل جدا " * 1000)             # heavy (over ai_router_heavy_chars): escalated to the paid tier
    assert seen == ["paid.example"]
    rows = _logs(db)
    assert [r.difficulty for r in rows] == ["light", "heavy"]
    assert rows[0].lane == "content"


def test_a_key_that_fails_is_cooled_down_and_the_next_one_answers(db, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(registry, "client_factory", _world({"bad.example": 429}, seen))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771002", [
        ("bad-k", "openai_compat", {"base_url": "https://bad.example", "model": "m"}),
        ("good-k", "openai_compat", {"base_url": "https://good.example", "model": "m"}),
    ])
    p = registry.resolve(db, "qa", user_id=uid)
    assert p.generate("s", "نفس السؤال").text == "OK" and p.used == "good-k"
    assert seen == ["bad.example", "good.example"]        # the same prompt, the next key
    rows = _logs(db)
    # a 429 is logged by its own class name now, so the admin can tell a rate limit from a dropped connection
    assert [(r.provider, r.ok, r.error) for r in rows] == [("bad-k", False, "RateLimited"), ("good-k", True, "")]
    good = rows[1]
    assert good.lane == "answer" and good.difficulty in ("light", "standard", "heavy")
    assert (good.tokens_in, good.tokens_out, good.tokens) == (10, 5, 15)
    assert good.cost_usd > 0 and good.user_id == uid and good.provider_id == ids["good-k"]
    db.expire_all()
    assert db.get(AiProviderRow, ids["bad-k"]).cooldown_until is not None     # a 429 cools the key down, it is not retried at once
    assert "quota_out:bad-k" in [e.code for e in db.scalars(select(ErrorLog).where(ErrorLog.status == "open"))]
    plan = registry.resolve(db, "qa", user_id=uid).plan()
    assert plan[-1]["provider"] == "bad-k" and plan[-1]["skipped"] is True    # still there as a last resort, but last


def test_a_silent_key_is_raced_and_the_first_good_answer_is_returned(db, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(registry, "client_factory", _world({}, seen, delay={"slow.example": 5.0}))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771003", [
        ("slow-k", "openai_compat", {"base_url": "https://slow.example", "model": "m"}),
        ("fast-k", "openai_compat", {"base_url": "https://fast.example", "model": "m"}),
    ])
    set_setting(db, "ai_router_race_ms", "300")
    db.commit()
    p = registry.resolve(db, "qa", user_id=uid)
    assert p.may_race() is True
    t0 = time.monotonic()
    r = p.generate("s", "سؤال")
    took = time.monotonic() - t0
    assert r.text == "OK" and p.used == "fast-k"
    # The student must not wait for the slow key. The margin is deliberately huge (the race fires at 300ms, the slow key
    # takes 5s): a loaded machine can stretch the race by a second without turning this into a flaky test, which is what
    # a 1.2s limit against a 1.5s fake did. The structural assertions below are the real proof.
    assert took < 4.0, took
    assert set(seen) == {"slow.example", "fast.example"}       # both keys got the same prompt
    stats = router_mod.race_stats()
    assert stats["started"] == 1 and stats["second_won"] == 1
    # The losing call still finishes and is still counted: wait for its row instead of guessing a sleep. A fixed sleep
    # tuned to the fake's delay is the other half of what made this test flaky under load.
    deadline = time.monotonic() + 15.0
    rows = _logs(db)
    while {r.provider for r in rows} != {"slow-k", "fast-k"} and time.monotonic() < deadline:
        time.sleep(0.05)
        rows = _logs(db)
    assert {r.provider for r in rows} == {"slow-k", "fast-k"} and all(r.raced for r in rows)


def test_a_transient_failure_is_retried_once_on_the_same_key(db, monkeypatch):
    monkeypatch.setattr(registry, "client_factory", _world({"only.example": [500, 200]}))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771004", [("only-k", "openai_compat", {"base_url": "https://only.example", "model": "m"})])
    p = registry.resolve(db, "qa", user_id=uid)
    assert p.generate("s", "p").text == "OK"
    rows = _logs(db)
    assert [(r.ok, r.attempt) for r in rows] == [(False, 1), (True, 2)]


def test_every_key_failing_raises_one_clear_error_and_tells_the_admin(db, monkeypatch):
    monkeypatch.setattr(registry, "client_factory", _world({"a.example": 500, "b.example": 500}))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771005", [
        ("a-k", "openai_compat", {"base_url": "https://a.example", "model": "m"}),
        ("b-k", "openai_compat", {"base_url": "https://b.example", "model": "m"}),
    ])
    set_setting(db, "ai_router_retry_transient", "0")
    db.commit()
    with pytest.raises((ProviderError, TransientProviderError)):
        registry.resolve(db, "qa", user_id=uid).generate("s", "p")
    codes = [e.code for e in db.scalars(select(ErrorLog).where(ErrorLog.status == "open"))]
    assert any(c.startswith("all_providers_failed:") for c in codes)   # one note for the task, naming the last error
    assert {r.provider for r in _logs(db)} == {"a-k", "b-k"}


def test_independent_calls_run_in_parallel(db, monkeypatch):
    monkeypatch.setattr(registry, "client_factory", _world({}, delay={"one.example": 0.4}))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771006", [("one-k", "openai_compat", {"base_url": "https://one.example", "model": "m"})])
    set_setting(db, "ai_router_max_parallel", "4")
    db.commit()
    p = registry.resolve(db, "summary", user_id=uid)
    t0 = time.monotonic()
    out = p.parallel([1, 2, 3, 4], lambda i: p.generate("s", f"جزء {i}").text)
    took = time.monotonic() - t0
    assert out == ["OK"] * 4
    assert took < 1.2, took                                    # 4 x 0.4 s in a queue would be 1.6 s
    assert len(_logs(db)) == 4


def test_the_admin_sees_per_key_and_per_account_numbers_and_can_steer_the_router(db, monkeypatch):
    monkeypatch.setattr(registry, "client_factory", _world({}))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771007", [("num-k", "openai_compat", {"base_url": "https://num.example", "model": "m"})])
    registry.resolve(db, "qa", user_id=uid).generate("s", "p")
    registry.resolve(db, "summary", user_id=uid).generate("s", "p")
    j = ac.get("/api/admin/ai/router", headers=ah).json()
    key = next(k for k in j["keys"] if k["name"] == "num-k")
    assert key["requests_today"] == 2 and key["tokens_today"] == 30 and key["cost_today_usd"] > 0
    assert key["avg_ms"] >= 0 and key["error_rate"] == 0 and key["live"]["samples"] == 2
    acc = next(a for a in j["accounts"] if a["user_id"] == uid)
    assert acc["requests_today"] == 2 and acc["tokens_today"] == 30
    assert any(ln["code"] == "answer" and "qa" in ln["tasks"] for ln in j["lanes"])
    assert j["settings"]["race_ms"] == 4000 and j["recent"] and j["recent"][0]["provider"] == "num-k"
    r = ac.put("/api/admin/ai/router/settings", json={"race_ms": 1500, "max_parallel": 2}, headers=ah)
    assert r.status_code == 200 and r.json()["race_ms"] == 1500 and r.json()["max_parallel"] == 2
    assert ac.put("/api/admin/ai/router/settings", json={"light_chars": 9000, "heavy_chars": 100}, headers=ah).status_code == 422
    assert ac.put("/api/admin/ai/router/settings", json={}, headers=ah).status_code == 422
    plan = ac.get("/api/admin/ai/router/plan?task=qa&difficulty=heavy", headers=ah).json()
    assert plan["lane"] == "answer" and plan["difficulty"] == "heavy" and plan["order"][0]["provider"] == "num-k"
    assert ac.get("/api/admin/ai/router/plan?task=nope", headers=ah).status_code == 404


def test_switching_the_router_off_returns_the_plain_priority_chain(db, monkeypatch):
    monkeypatch.setattr(registry, "client_factory", _world({}))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771008", [
        ("first-k", "openai_compat", {"base_url": "https://first.example", "model": "m", "priority": 10}),
        ("second-k", "openai_compat", {"base_url": "https://second.example", "model": "m", "priority": 20}),
    ])
    set_setting(db, "ai_router_enabled", "0")
    db.commit()
    p = registry.resolve(db, "qa", user_id=uid)
    assert isinstance(p, registry.FallbackProvider)
    assert p.generate("s", "p").text == "OK" and p.used == "first-k"
