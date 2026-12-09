"""P2b: several providers with automatic failover, early quota warnings for the admin. Fake HTTP providers only (no real vendor)."""
from __future__ import annotations
import json
import httpx
from sqlalchemy import delete, select

from app.orchestration import registry
from app.models import AiCallLog, AiProviderRow, ErrorLog
from conftest import make_user
from test_library import login

OK = {"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}


def _world(behaviour, seen):
    def h(req: httpx.Request) -> httpx.Response:
        host = req.url.host
        seen.append((host, json.loads(req.content)["messages"][1]["content"]))
        code = behaviour.get(host, 200)
        return httpx.Response(code, json=OK if code == 200 else {"error": "x"})
    return lambda: httpx.Client(transport=httpx.MockTransport(h))


def _setup(db, monkeypatch, phone, names=("fo-a", "fo-b", "fo-c")):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    db.execute(delete(AiProviderRow)); db.execute(delete(AiCallLog)); db.commit()
    make_user(db, phone=phone, role="admin")
    ac, ah = login(phone)
    ids = []
    for i, n in enumerate(names):
        r = ac.post("/api/admin/ai/providers", json={"name": n, "kind": "openai_compat", "base_url": f"https://{n}.example", "model": "m",
                                                      "api_key": f"key-{n}-9999", "priority": 10 + i, "daily_usd": 1.0}, headers=ah)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    ac.put(f"/api/admin/ai/providers/{ids[0]}/role", json={"role": "primary"}, headers=ah)
    for i in ids[1:]:
        assert ac.put(f"/api/admin/ai/providers/{i}/role", json={"role": "fallback"}, headers=ah).status_code == 200   # several fallbacks allowed
    return ac, ah, ids


def test_quota_hit_moves_to_the_next_provider_with_the_same_prompt_and_skips_it_afterwards(db, monkeypatch):
    seen: list = []
    beh = {"fo-a.example": 429}
    monkeypatch.setattr(registry, "client_factory", _world(beh, seen))
    ac, ah, ids = _setup(db, monkeypatch, "01277770051")
    p = registry.resolve(db, "qa")
    assert p.generate("sys", "the same prompt").text == "OK" and p.used == "fo-b"
    assert [h for h, _ in seen] == ["fo-a.example", "fo-b.example"] and len({x for _, x in seen}) == 1   # identical prompt to both
    db.expire_all()
    assert db.get(AiProviderRow, ids[0]).cooldown_until is not None
    seen.clear()
    p2 = registry.resolve(db, "qa")
    assert p2.generate("sys", "again").text == "OK"
    assert [h for h, _ in seen] == ["fo-b.example"]            # the exhausted provider is not even tried while it cools down
    u = ac.get("/api/admin/ai/usage").json()
    a = next(x for x in u["providers"] if x["name"] == "fo-a")
    assert a["status"] == "cooling_down" and a["cooldown_until"]
    assert {"code": "provider_cooling_down", "provider": "fo-a", "percent_used": None} in u["alerts"]
    codes = [e["code"] for e in ac.get("/api/admin/errors?status=open").json()]
    assert "quota_out:fo-a" in codes
    ac.put(f"/api/admin/ai/providers/{ids[0]}", json={"name": "fo-a", "kind": "openai_compat", "base_url": "https://fo-a.example", "model": "m", "api_key": "key-new-8888", "daily_usd": 1.0}, headers=ah)
    db.expire_all(); assert db.get(AiProviderRow, ids[0]).cooldown_until is None      # a new key is tried at once
    db.execute(delete(AiProviderRow)); db.commit()


def test_admin_gets_an_early_warning_and_the_full_provider_is_skipped(db, monkeypatch):
    seen: list = []
    monkeypatch.setattr(registry, "client_factory", _world({}, seen))
    ac, ah, ids = _setup(db, monkeypatch, "01277770052")
    ac.put(f"/api/admin/ai/providers/{ids[0]}", json={"name": "fo-a", "kind": "openai_compat", "base_url": "https://fo-a.example", "model": "m", "priority": 10, "daily_requests": 5, "daily_usd": 1.0}, headers=ah)
    for _ in range(4):
        registry.resolve(db, "qa").generate("s", "p")
    u = ac.get("/api/admin/ai/usage").json()
    a = next(x for x in u["providers"] if x["name"] == "fo-a")
    assert a["requests_today"] == 4 and a["remaining_requests"] == 1 and a["percent_used"] == 80 and a["status"] == "warning"
    assert any(x["code"] == "provider_warning" and x["provider"] == "fo-a" for x in u["alerts"])
    assert "quota_80:fo-a" in [e["code"] for e in ac.get("/api/admin/errors?status=open").json()]      # also lands in the problem log, before anything fails
    registry.resolve(db, "qa").generate("s", "p")                      # 5th call: the limit is reached
    seen.clear()
    p = registry.resolve(db, "qa"); p.generate("s", "p")
    assert [h for h, _ in seen] == ["fo-b.example"] and p.used == "fo-b"      # over its own daily limit: moves on before it can fail
    a = next(x for x in ac.get("/api/admin/ai/usage").json()["providers"] if x["name"] == "fo-a")
    assert a["status"] == "out" and a["remaining_requests"] == 0
    db.execute(delete(AiProviderRow)); db.commit()


def test_all_down_raises_and_is_flagged_and_single_provider_warns_no_backup(db, monkeypatch):
    seen: list = []
    monkeypatch.setattr(registry, "client_factory", _world({"fo-a.example": 500, "fo-b.example": 429, "fo-c.example": 500}, seen))
    ac, ah, ids = _setup(db, monkeypatch, "01277770053")
    p = registry.resolve(db, "qa")
    try:
        p.generate("s", "p"); raise AssertionError("should fail")
    except registry.TransientProviderError:
        pass
    assert len({h for h, _ in seen}) == 3                                 # all three were tried
    assert "all_providers_failed:qa" in [e["code"] for e in ac.get("/api/admin/errors?status=open").json()]
    for i in ids[1:]:
        ac.put(f"/api/admin/ai/providers/{i}/role", json={"role": "none"}, headers=ah)
    u = ac.get("/api/admin/ai/usage").json()
    assert any(x["code"] == "no_backup_provider" for x in u["alerts"])
    db.execute(delete(AiProviderRow)); db.commit()
