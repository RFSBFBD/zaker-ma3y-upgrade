from __future__ import annotations
import httpx
import pytest

from app.orchestration import registry
from app.core import secrets
from app.core.settings_store import set_setting
from app.models import AiProviderRow, AiRoute
from conftest import make_user
from test_library import login


@pytest.fixture(autouse=True)
def _no_auto_preset(db):
    """These tests exercise the resolution chain itself. The admin's recommended split would pin task routes and hide
    the chain behind a single provider, so it is switched off here (it has its own tests in test_ai_preset.py)."""
    set_setting(db, "ai_preset_auto", "0")
    db.commit()

KEY_A, KEY_B = "key-A-1111", "key-B-2222"


def _mock(calls):
    def h(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url) + "|" + req.headers.get("authorization", "") + req.headers.get("x-goog-api-key", ""))
        if "generativelanguage" in str(req.url):
            return httpx.Response(500, json={"error": "boom"})                 # gemini (primary) fails
        return httpx.Response(200, json={"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 3, "completion_tokens": 1}})
    return lambda: httpx.Client(transport=httpx.MockTransport(h))


def test_runtime_uses_db_providers_routing_fallback_and_connection_test(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    calls: list[str] = []
    monkeypatch.setattr(registry, "client_factory", _mock(calls))
    make_user(db, phone="01250000001", role="admin")
    ac, ah = login("01250000001")
    g = ac.post("/api/admin/ai/providers", json={"name": "gem-r", "kind": "gemini", "model": "gm", "api_key": KEY_A, "daily_usd": 1.0}, headers=ah).json()["id"]
    c = ac.post("/api/admin/ai/providers", json={"name": "cf-r", "kind": "cloudflare", "account_id": "acct1", "model": "cm", "api_key": KEY_B}, headers=ah).json()["id"]
    o = ac.post("/api/admin/ai/providers", json={"name": "oai-r", "kind": "openai_compat", "base_url": "https://x.example", "api_key": "k-oooo", "daily_usd": 1.0}, headers=ah).json()["id"]
    ac.put(f"/api/admin/ai/providers/{g}/role", json={"role": "primary"}, headers=ah)
    ac.put(f"/api/admin/ai/providers/{c}/role", json={"role": "fallback"}, headers=ah)
    p = registry.resolve(db, "summary")
    r = p.generate("s", "p")
    assert r.text == "OK" and p.used == "cf-r"                          # primary failed, fallback answered
    assert any("generativelanguage" in x for x in calls) and any("cloudflare" in x for x in calls)
    db.add(AiRoute(task="qa", provider_id=c, model="cm2")); db.commit()
    q = registry.resolve(db, "qa")
    from app.models import AiCallLog
    from sqlalchemy import select
    logs = db.scalars(select(AiCallLog).where(AiCallLog.task == "summary")).all()
    assert {(l.provider, l.ok, l.error) for l in logs} >= {("gem-r", False, "TransientProviderError"), ("cf-r", True, "")}   # latency and error class recorded
    assert q.primary.name == "cloudflare" and q.primary.model == "cm2"       # per-task route wins, with its model
    t = ac.post(f"/api/admin/ai/providers/{c}/test", headers=ah).json(); assert t == {"ok": True, "reason": ""}
    t = ac.post(f"/api/admin/ai/providers/{g}/test", headers=ah).json(); assert t == {"ok": False, "reason": "provider_error:http_500"}
    t = ac.post(f"/api/admin/ai/providers/{o}/test", headers=ah).json(); assert t["reason"].startswith("provider_error")   # adapter exists now; this row has no model, so it is refused before any call
    assert KEY_A not in str(t) and KEY_B not in str(t)
    ac.put(f"/api/admin/ai/providers/{g}", json={"name": "gem-r", "kind": "gemini", "enabled": False, "daily_usd": 1.0}, headers=ah)
    ac.put(f"/api/admin/ai/providers/{c}", json={"name": "cf-r", "kind": "cloudflare", "account_id": "acct1", "enabled": False}, headers=ah)
    sentinel = object()
    monkeypatch.setattr(registry, "get_provider", lambda: sentinel)
    assert registry.resolve(db, "summary") is sentinel                        # none enabled: the old environment provider is used



def test_a_single_service_can_be_switched_off_by_the_admin(db, monkeypatch):
    from app.core.settings_store import set_setting
    sentinel = object()
    monkeypatch.setattr(registry, "get_provider", lambda: sentinel)
    assert registry.resolve(db, "quiz") is sentinel
    set_setting(db, "ai_off_quiz", "1"); db.commit()
    assert registry.resolve(db, "quiz") is None and registry.resolve(db, "qa") is sentinel     # only that service
    set_setting(db, "ai_off_quiz", "0"); db.commit()
    assert registry.resolve(db, "quiz") is sentinel
