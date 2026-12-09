from __future__ import annotations
import json
from sqlalchemy import select

from app.models import AiProviderRow, AuditLog
from conftest import make_user
from test_library import login

KEY = "sk-test-SECRETVALUE9999"
P = {"name": "gem", "kind": "gemini", "model": "gemini-x", "api_key": KEY, "daily_usd": 1.0}   # a paid row needs its own ceiling


def test_providers_keys_roles_routes_audit(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01240000001", role="admin"); make_user(db, phone="01240000002")
    ac, ah = login("01240000001"); sc, sh = login("01240000002")
    assert sc.get("/api/admin/ai/providers").status_code == 403 and sc.post("/api/admin/ai/providers", json=P, headers=sh).status_code == 403
    r = ac.post("/api/admin/ai/providers", json=P, headers=ah); assert r.status_code == 201
    pid = r.json()["id"]
    assert KEY not in json.dumps(r.json()) and r.json()["key"] == "••••9999"
    lst = ac.get("/api/admin/ai/providers"); assert KEY not in lst.text and lst.json()["can_store_keys"] is True
    row = db.scalar(select(AiProviderRow).where(AiProviderRow.id == pid)); db.refresh(row)
    assert KEY not in row.key_enc and row.key_enc                                        # encrypted at rest
    assert ac.post("/api/admin/ai/providers", json=P, headers=ah).status_code == 409     # name unique
    assert ac.post("/api/admin/ai/providers", json={**P, "name": "x1", "kind": "openai_compat", "daily_usd": 1.0}, headers=ah).json()["detail"] == "base_url_required"
    assert ac.post("/api/admin/ai/providers", json={**P, "name": "x2", "kind": "openai_compat", "base_url": "http://evil", "daily_usd": 1.0}, headers=ah).json()["detail"] == "base_url_must_be_https"
    p2 = ac.post("/api/admin/ai/providers", json={"name": "cf", "kind": "cloudflare", "account_id": "a1", "api_key": "tok-ABCD1234"}, headers=ah).json()["id"]
    assert ac.put(f"/api/admin/ai/providers/{pid}/role", json={"role": "primary"}, headers=ah).json()["role"] == "primary"
    assert ac.put(f"/api/admin/ai/providers/{p2}/role", json={"role": "primary"}, headers=ah).status_code == 200   # takes over primary
    roles = {p["name"]: p["role"] for p in ac.get("/api/admin/ai/providers").json()["providers"]}
    assert roles == {"gem": "none", "cf": "primary"}
    ac.put(f"/api/admin/ai/providers/{pid}/role", json={"role": "fallback"}, headers=ah)
    e = ac.put(f"/api/admin/ai/providers/{pid}", json={**P, "api_key": "", "model": "gemini-y", "enabled": False}, headers=ah).json()   # empty key keeps the old one
    assert e["key"] == "••••9999" and e["model"] == "gemini-y" and e["role"] == "none"                  # disabling drops the role
    assert ac.put(f"/api/admin/ai/providers/{pid}/role", json={"role": "primary"}, headers=ah).json()["detail"] == "provider_disabled"
    assert ac.put("/api/admin/ai/routes/summary", json={"provider_id": p2, "model": "m1"}, headers=ah).status_code == 200
    assert ac.put("/api/admin/ai/routes/bogus", json={}, headers=ah).status_code == 404
    assert ac.put("/api/admin/ai/routes/qa", json={"provider_id": 9999}, headers=ah).status_code == 404
    assert ac.get("/api/admin/ai/providers").json()["routes"]["summary"] == {"provider_id": p2, "model": "m1"}
    assert ac.delete(f"/api/admin/ai/providers/{p2}", headers=ah).status_code == 204
    assert ac.get("/api/admin/ai/providers").json()["routes"]["summary"]["provider_id"] is None            # route cleared with the provider
    log = json.dumps([a.detail for a in db.scalars(select(AuditLog).where(AuditLog.action.like("ai_%")))])
    assert "ai_provider_added" in {a for a in db.scalars(select(AuditLog.action))} and KEY not in log and "ABCD1234" not in log


def test_without_master_secret_a_key_is_refused_not_stored_in_plain_text(db, monkeypatch):
    monkeypatch.delenv("MSP_SECRET_KEY", raising=False)
    make_user(db, phone="01240000003", role="admin")
    ac, ah = login("01240000003")
    assert ac.get("/api/admin/ai/providers").json()["can_store_keys"] is False
    assert ac.post("/api/admin/ai/providers", json=P, headers=ah).json()["detail"] == "secret_key_not_configured"
    assert ac.post("/api/admin/ai/providers", json={**P, "api_key": ""}, headers=ah).status_code == 201   # no key: allowed (key can be added later)


def test_usage_report_from_ledger_is_admin_only_and_sums(db):
    from app.models import LedgerEntry
    u = make_user(db, phone="01240000004"); make_user(db, phone="01240000005", role="admin")
    db.add_all([LedgerEntry(user_id=u.id, kind="question", cost_usd=0.01, status="done", provider="gemini", model="m1", tokens_in=100, tokens_out=50),
                LedgerEntry(user_id=u.id, kind="process", cost_usd=0.02, status="done", provider="gemini", model="m1", tokens_in=200, tokens_out=100),
                LedgerEntry(user_id=u.id, kind="question", cost_usd=0.5, status="done", cache_hit=True, tokens_in=1, tokens_out=1),
                LedgerEntry(user_id=u.id, kind="question", cost_usd=0.0, status="released")]); db.commit()
    sc, sh = login("01240000004"); ac, ah = login("01240000005")
    assert sc.get("/api/admin/ai/usage").status_code == 403
    r = ac.get("/api/admin/ai/usage").json()
    assert r["month"]["requests"] >= 2 and r["month"]["released_or_failed"] >= 1
    assert {"key": "question", "requests": 1, "tokens": 150, "cost_usd": 0.01} in r["by_service"]      # cache hits do not count
    assert any(x["key"] == u.id and x["requests"] == 2 for x in r["by_student"])


def test_usage_report_includes_latency_and_error_classes_without_secrets(db):
    from app.models import AiCallLog
    make_user(db, phone="01240000006", role="admin")
    db.add_all([AiCallLog(task="qa", provider="gemini", model="m", ms=100, ok=True), AiCallLog(task="qa", provider="gemini", model="m", ms=300, ok=False, error="TransientProviderError")]); db.commit()
    ac, ah = login("01240000006")
    r = ac.get("/api/admin/ai/usage").json()
    g = [x for x in r["latency"] if x["provider"] == "gemini"][0]; assert g["calls"] >= 2 and g["avg_ms"] > 0
    assert any(e["error"] == "TransientProviderError" for e in r["errors"]) and r["recent_errors"][0]["task"] == "qa"


def test_per_student_ai_limits_overrides_and_block(db):
    from app.core.settings_store import set_setting
    from app.orchestration import budget
    from app.models import LedgerEntry
    make_user(db, phone="01240000007", role="admin"); u = make_user(db, phone="01240000008"); v = make_user(db, phone="01240000009")
    ac, ah = login("01240000007"); sc, sh = login("01240000008")
    assert sc.put(f"/api/admin/ai/students/{u.id}/limits", json={"requests": 1}, headers=sh).status_code == 403
    assert budget.reserve(db, u, "question", 1, 0.001, "l1").ok
    assert budget.reserve(db, u, "question", 1, 0.001, "l2").ok                                      # no limit set yet
    assert ac.put(f"/api/admin/ai/students/{u.id}/limits", json={"requests": 2}, headers=ah).json()["limits"] == {"requests": 2}
    assert [x["ai_limits"] for x in ac.get("/api/admin/users").json() if x["id"] == u.id] == [{"requests": 2}]   # the admin screen reads it here
    db.refresh(u)
    assert budget.reserve(db, u, "question", 1, 0.001, "l3").reason == "daily_requests"              # 2 already used today
    assert budget.reserve(db, u, "question", 1, 0.001, "l1").duplicate                              # a retry is not a new request
    assert budget.reserve(db, v, "question", 1, 0.001, "v1").ok                                      # other students unaffected
    ac.put(f"/api/admin/ai/students/{u.id}/limits", json={"requests": 0, "tokens": 100}, headers=ah); db.refresh(u)
    e = db.scalars(__import__("sqlalchemy").select(LedgerEntry).where(LedgerEntry.idem_key == "l1")).one(); e.tokens_in, e.tokens_out = 80, 30; db.flush()
    assert budget.reserve(db, u, "question", 1, 0.001, "l4").reason == "daily_tokens"
    ac.put(f"/api/admin/ai/students/{u.id}/limits", json={"blocked": True}, headers=ah); db.refresh(u)
    assert budget.reserve(db, u, "question", 1, 0.001, "l5").reason == "ai_blocked" and budget.REASON_AR["ai_blocked"]
    assert ac.put(f"/api/admin/ai/students/{u.id}/limits", json={}, headers=ah).json()["limits"] is None; db.refresh(u)
    set_setting(db, "ai_daily_requests_per_student", "2"); db.flush()
    assert budget.reserve(db, u, "question", 1, 0.001, "l6").reason == "daily_requests"              # global default applies again
    set_setting(db, "ai_daily_requests_per_student", "0")
    assert ac.put("/api/admin/ai/students/999999/limits", json={}, headers=ah).status_code == 404


def test_alerts_for_budget_and_old_keys(db, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.models import LedgerEntry
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01240000010", role="admin"); u = make_user(db, phone="01240000011")
    ac, ah = login("01240000010")
    pid = ac.post("/api/admin/ai/providers", json={"name": "old-key", "kind": "gemini", "api_key": "abcd-old-1234", "daily_usd": 1.0}, headers=ah).json()["id"]
    assert not [a for a in ac.get("/api/admin/ai/usage").json()["alerts"] if a["code"] == "rotate_key"]       # fresh key: no reminder
    row = db.get(AiProviderRow, pid); row.key_set_at = datetime.now(timezone.utc) - timedelta(days=95); db.commit()
    a = ac.get("/api/admin/ai/usage").json()["alerts"]
    assert {"code": "rotate_key", "provider": "old-key", "age_days": 95} in a
    ac.post("/api/admin/ai/providers", json={"name": "old-key", "kind": "gemini", "daily_usd": 1.0}, headers=ah)               # 409, key unchanged
    ac.put(f"/api/admin/ai/providers/{pid}", json={"name": "old-key", "kind": "gemini", "api_key": "new-key-5678", "daily_usd": 1.0}, headers=ah)
    assert not [x for x in ac.get("/api/admin/ai/usage").json()["alerts"] if x["code"] == "rotate_key" and x["provider"] == "old-key"]   # rotating resets the age
    from app.core.settings_store import set_setting
    set_setting(db, "daily_global_budget_usd", "2"); db.commit()   # the cap is open by default now; the admin switches it back on
    db.add(LedgerEntry(user_id=u.id, kind="process", cost_usd=1.7, status="done", tokens_in=1, tokens_out=1)); db.commit()
    assert any(x["code"] == "daily_budget_80" for x in ac.get("/api/admin/ai/usage").json()["alerts"])      # cap set to $2 by the admin


def test_connection_failure_keeps_the_adapter_reason(db, monkeypatch):
    """A failing provider test must name the reason (http_401 vs http_404 ...), or an admin cannot tell a wrong key
    from a model id that does not exist for the account."""
    from app.orchestration import registry
    from app.orchestration.provider import ProviderError
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01240000011", role="admin")
    ac, ah = login("01240000011")
    pid = ac.post("/api/admin/ai/providers", json={"name": "cf2", "kind": "cloudflare", "account_id": "a1", "api_key": "tok-ABCD1234"}, headers=ah).json()["id"]

    class Boom:
        def generate(self, system, prompt, json_mode=False):
            raise ProviderError("http_401")

    monkeypatch.setattr(registry, "build", lambda row, model="": Boom())
    r = ac.post(f"/api/admin/ai/providers/{pid}/test", headers=ah)
    assert r.status_code == 200 and r.json() == {"ok": False, "reason": "provider_error:http_401"}
    assert "ABCD1234" not in r.text and "tok-" not in r.text
