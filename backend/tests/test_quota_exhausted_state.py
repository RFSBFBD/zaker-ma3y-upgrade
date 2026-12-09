"""A provider that says its daily allowance is spent is its own state, not a generic failure.

The free tier is the one that runs out first (Workers AI's 10,000 neurons a day), and when it does no retry helps until
the provider resets. The admin must see which key is out of allowance and when it comes back, and the student must still
get an answer from the next provider.
"""
from __future__ import annotations
import httpx
from sqlalchemy import delete

from app.orchestration import registry
from app.models import AiCallLog, AiProviderRow
from conftest import make_user
from test_library import login

OK = {"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
SPENT = {"error": {"message": "you have exceeded your daily quota for this model", "type": "quota_exhausted"}}


def _setup(db, monkeypatch, phone="01277771091"):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    db.execute(delete(AiProviderRow)); db.execute(delete(AiCallLog)); db.commit()
    make_user(db, phone=phone, role="admin")
    ac, ah = login(phone)
    ids = []
    for i, n in enumerate(("q-spent", "q-backup")):
        r = ac.post("/api/admin/ai/providers", json={"name": n, "kind": "openai_compat", "base_url": f"https://{n}.example",
                                                     "model": "m", "api_key": f"key-{n}-9999", "priority": 10 + i,
                                                     "daily_usd": 1.0}, headers=ah)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    ac.put(f"/api/admin/ai/providers/{ids[0]}/role", json={"role": "primary"}, headers=ah)
    ac.put(f"/api/admin/ai/providers/{ids[1]}/role", json={"role": "fallback"}, headers=ah)
    return ac, ah, ids


def _client(seen: list, spent_host: str, spent_reply: httpx.Response):
    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.host)
        if req.url.host == spent_host:
            return spent_reply
        return httpx.Response(200, json=OK)
    return lambda: httpx.Client(transport=httpx.MockTransport(h))


def test_a_spent_allowance_is_its_own_state_and_the_next_provider_answers(db, monkeypatch):
    seen: list = []
    monkeypatch.setattr(registry, "client_factory", _client(seen, "q-spent.example", httpx.Response(429, json=SPENT)))
    ac, ah, ids = _setup(db, monkeypatch)
    p = registry.resolve(db, "qa")
    assert p.generate("sys", "q").text == "OK" and p.used == "q-backup"
    # The spent key is asked once: a retry cannot refill an allowance, so it must not burn the transient retry budget.
    assert seen.count("q-spent.example") == 1

    usage = ac.get("/api/admin/ai/usage", headers=ah).json()
    spent = next(x for x in usage["providers"] if x["name"] == "q-spent")
    assert spent["status"] == "quota_exhausted", "a spent allowance must not look like a generic cooldown"
    assert spent["cooldown_reason"] == "quota_exhausted"
    assert spent["resets_at"] and spent["cooldown_until"] == spent["resets_at"], "the admin needs to know when it comes back"
    alert = next(a for a in usage["alerts"] if a["code"] == "provider_quota_exhausted")
    assert alert["provider"] == "q-spent" and alert["resets_at"] == spent["resets_at"], "the alert must say when it comes back"
    # And the student never sees an error while another provider can answer.
    assert next(x for x in usage["providers"] if x["name"] == "q-backup")["status"] == "ok"
    db.execute(delete(AiProviderRow)); db.commit()


def test_a_plain_rate_limit_stays_a_cooldown(db, monkeypatch):
    """A 429 that only asks us to slow down is not a spent allowance: it keeps its own state and the wait it asked for."""
    seen: list = []
    slow = httpx.Response(429, json={"error": "slow down"}, headers={"retry-after": "120"})
    monkeypatch.setattr(registry, "client_factory", _client(seen, "q-spent.example", slow))
    ac, ah, ids = _setup(db, monkeypatch, phone="01277771092")
    assert registry.resolve(db, "qa").generate("sys", "q").text == "OK"
    row = next(x for x in ac.get("/api/admin/ai/usage", headers=ah).json()["providers"] if x["name"] == "q-spent")
    assert row["status"] == "cooling_down" and row["cooldown_reason"] == "rate_limited"
    db.execute(delete(AiProviderRow)); db.commit()
