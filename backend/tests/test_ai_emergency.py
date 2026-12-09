"""The admin's emergency stop must reach the student: capabilities.ai goes false at once, so the UI closes its AI controls
instead of offering a button that fails. Found in the preview testing round."""
from conftest import make_user
from test_library import login

P = {"name": "gem-emergency", "kind": "gemini", "model": "gemini-x", "api_key": "k-emergency-1234", 'daily_usd': 1.0}


def test_emergency_stop_closes_ai_for_students(db, monkeypatch):
    from app.orchestration import registry

    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01240000011", role="admin")
    make_user(db, phone="01240000012")
    ac, ah = login("01240000011")
    sc, sh = login("01240000012")

    pid = ac.post("/api/admin/ai/providers", json=P, headers=ah).json()["id"]
    ac.put(f"/api/admin/ai/providers/{pid}/role", json={"role": "primary"}, headers=ah)
    assert sc.get("/api/me").json()["capabilities"]["ai"] is True
    assert registry.resolve(db, "qa") is not None

    assert ac.post("/api/admin/ai/emergency", json={"off": True, "reason": "test"}, headers=ah).json()["ai_enabled"] == "0"
    assert sc.get("/api/me").json()["capabilities"]["ai"] is False   # the student sees AI as unavailable immediately
    assert registry.resolve(db, "qa") is None and registry.resolve(db, "summary") is None

    assert ac.post("/api/admin/ai/emergency", json={"off": False}, headers=ah).json()["ai_enabled"] == "1"
    assert sc.get("/api/me").json()["capabilities"]["ai"] is True
    assert registry.resolve(db, "qa") is not None
