"""The distribution page's data: what the admin sees per model, and the one save that is refused.

A paid key with no money ceiling of its own is never routed to, so it must be refused when it is saved - not left
looking configured while quietly doing nothing, and not left able to invoice.
"""
import pytest
from app.core import secrets
from app.models import AiProviderRow
from conftest import make_user
from test_library import login


@pytest.fixture()
def admin(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01260000001", role="admin")
    ac, ah = login("01260000001")
    return ac, ah


def _row(db, name="paid-x", kind="gemini", **kw):
    r = AiProviderRow(name=name, kind=kind, model="m", key_enc=secrets.encrypt("k-1234"), key_last4="1234",
                      enabled=True, weight=100, priority=100, **kw)
    db.add(r); db.commit()
    return r


def test_the_list_shows_quality_ceiling_usage_and_why_a_row_is_idle(db, admin):
    ac, ah = admin
    _row(db, name="paid-no-ceiling", daily_usd=0.0)
    _row(db, name="paid-with-ceiling", daily_usd=2.0)
    free = _row(db, name="cf", kind="cloudflare", account_id="0123456789abcdef0123456789abcdef", daily_usd=0.0)
    j = ac.get("/api/admin/ai/providers", headers=ah).json()
    by = {p["name"]: p for p in j["providers"]}
    assert by["paid-no-ceiling"]["disabled_reason"] == "needs_ceiling"
    assert by["paid-with-ceiling"]["disabled_reason"] == ""
    assert by["cf"]["disabled_reason"] == "", "the free tier needs no money ceiling"
    for p in j["providers"]:
        assert "quality" in p and "daily_usd" in p and "today" in p
        assert set(p["today"]) >= {"requests", "tokens", "cost_usd", "success_rate", "last_error"}
    assert by["cf"]["id"] == free.id


def test_a_paid_row_cannot_be_saved_without_a_ceiling(db, admin):
    ac, ah = admin
    r = _row(db, name="paid")
    assert ac.put(f"/api/admin/ai/providers/{r.id}/routing", json={"daily_usd": 0}, headers=ah).json()["detail"] == "needs_ceiling"
    assert ac.post("/api/admin/ai/providers", json={"name": "new-paid", "kind": "openai_compat", "base_url": "https://x.example/v1",
                                                   "api_key": "k-9999"}, headers=ah).json()["detail"] == "needs_ceiling"


def test_weight_quality_and_ceiling_are_editable(db, admin):
    ac, ah = admin
    r = _row(db, name="paid")
    j = ac.put(f"/api/admin/ai/providers/{r.id}/routing",
               json={"weight": 300, "quality": 0.8, "daily_usd": 1.5}, headers=ah).json()
    assert (j["weight"], j["quality"], j["daily_usd"]) == (300, 0.8, 1.5)
    db.expire_all()
    again = db.get(AiProviderRow, r.id)
    assert (again.weight, again.quality, again.daily_usd) == (300, 0.8, 1.5)
    assert ac.put(f"/api/admin/ai/providers/{r.id}/routing", json={"quality": 1.5}, headers=ah).status_code == 422
    assert ac.put(f"/api/admin/ai/providers/{r.id}/routing", json={"weight": -1}, headers=ah).status_code == 422


def test_a_free_row_needs_no_ceiling(db, admin):
    ac, ah = admin
    r = _row(db, name="cf", kind="cloudflare", account_id="0123456789abcdef0123456789abcdef")
    j = ac.put(f"/api/admin/ai/providers/{r.id}/routing", json={"weight": 50, "quality": 1.0}, headers=ah)
    assert j.status_code == 200 and j.json()["weight"] == 50
