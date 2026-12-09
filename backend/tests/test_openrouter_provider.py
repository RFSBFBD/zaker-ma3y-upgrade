"""OpenRouter adapter and its registration, against a MOCKED transport: request shape, model fallback order, error
mapping, cost per model, and joining the chain next to the admin's Cloudflare key.
NOT evidence that a real call works: no real OpenRouter call has been made from this repo."""
import httpx
import pytest

from app.core import secrets
from app.core.settings_store import set_setting
from app.models import AiProviderRow
from app.orchestration import registry
from conftest import make_user
from test_library import login
from app.orchestration.provider import (OPENROUTER_BASE, OpenRouterProvider, ProviderError, TransientProviderError,
                                        openrouter_key)


def ok(req):
    return httpx.Response(200, json={"choices": [{"message": {"content": "نص"}, "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 7, "completion_tokens": 3}})


def make(handler, models=("m-1", "m-2")):
    return OpenRouterProvider("KEY-7", list(models), httpx.Client(transport=httpx.MockTransport(handler)))


def test_request_shape_and_key_only_in_the_header():
    seen = {}

    def h(req):
        seen.update(url=str(req.url), auth=req.headers.get("authorization"), body=req.content.decode())
        return ok(req)
    r = make(h).generate("sys", "hi", json_mode=True)
    assert r.text == "نص" and (r.tokens_in, r.tokens_out) == (7, 3)
    assert seen["url"] == OPENROUTER_BASE + "/chat/completions" and seen["auth"] == "Bearer KEY-7"
    assert "KEY-7" not in seen["url"] and '"m-1"' in seen["body"] and "json_object" in seen["body"]


def test_a_model_that_cannot_serve_falls_through_to_the_next_one():
    bodies = []

    def h(req):
        bodies.append(req.content.decode())
        if len(bodies) == 1:
            return httpx.Response(404, json={"error": {"message": "No endpoints found"}})
        return ok(req)
    p = make(h)
    assert p.generate("s", "p").text == "نص"
    assert '"m-1"' in bodies[0] and '"m-2"' in bodies[1] and p.model == "m-2"


@pytest.mark.parametrize("code,exc", [(429, TransientProviderError), (503, TransientProviderError),
                                      (401, ProviderError), (403, ProviderError)])
def test_rate_limit_and_key_errors_never_switch_model(code, exc):
    tries = []

    def h(req):
        tries.append(1)
        return httpx.Response(code, json={})
    with pytest.raises(exc):
        make(h).generate("s", "p")
    assert len(tries) == 1          # one attempt: another model would fail the same way


def test_every_model_failing_raises_and_an_empty_list_is_refused():
    with pytest.raises(ProviderError):
        make(lambda req: httpx.Response(404, json={})).generate("s", "p")
    with pytest.raises(ValueError):
        OpenRouterProvider("k", [])
    with pytest.raises(ValueError):
        OpenRouterProvider("k", ["  "])


def test_a_cut_off_answer_moves_to_the_next_model():
    bodies = []

    def h(req):
        bodies.append(req.content.decode())
        if len(bodies) == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "x"}, "finish_reason": "length"}]})
        return ok(req)
    assert make(h).generate("s", "p").text == "نص" and len(bodies) == 2


def test_cost_uses_the_model_price_and_a_ceiling_for_an_unknown_model():
    p = make(ok)
    p.model = "openai/gpt-oss-120b"
    assert p.estimate_cost(1_000_000, 1_000_000) == pytest.approx(0.45)
    p.model = "someone/unknown"
    assert p.estimate_cost(1_000_000, 1_000_000) == pytest.approx(1.80)


def test_the_key_comes_from_the_environment_only(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert openrouter_key() == ""
    monkeypatch.setenv("OPENROUTER_API_KEY", "  sk-or-x  ")
    assert openrouter_key() == "sk-or-x"


def _cf_row(db):
    db.add(AiProviderRow(name="cf-live", kind="cloudflare", account_id="acct123", key_enc=secrets.encrypt("cf-key"),
                         model="@cf/openai/gpt-oss-120b", enabled=True, role="primary", priority=100, weight=100))
    db.commit()


def _labels(p) -> list[str]:
    return [c.label for c in p.candidates]


def test_openrouter_joins_the_chain_next_to_cloudflare(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-1")
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(ok)))
    set_setting(db, "ai_openrouter_enabled", "1")   # closed by default now: the admin opens it explicitly
    _cf_row(db)
    p = registry.resolve(db, "qa")
    assert p is not None and "openrouter" in _labels(p) and "cf-live" in _labels(p)


def test_without_the_environment_key_only_the_admin_keys_are_there(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(ok)))
    _cf_row(db)
    p = registry.resolve(db, "qa")
    assert p is not None and _labels(p) == ["cf-live"]
    assert registry.build_openrouter(db) is None


def test_the_admin_can_switch_openrouter_off_and_set_the_model_order(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-1")
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(ok)))
    set_setting(db, "ai_openrouter_enabled", "1")
    set_setting(db, "ai_openrouter_models", "first/model, second/model")
    db.commit()
    p = registry.build_openrouter(db)
    assert p is not None and p.models == ["first/model", "second/model"] and p.model == "first/model"
    set_setting(db, "ai_openrouter_enabled", "0")
    db.commit()
    assert registry.build_openrouter(db) is None


def test_an_admin_row_of_kind_openrouter_reads_the_environment_key(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    row = AiProviderRow(name="or-row", kind="openrouter", model="", enabled=True, role="primary", priority=100, weight=100, daily_usd=1.0)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(ProviderError):
        registry.build(row)                        # no key anywhere: the row cannot be built
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-1")
    p = registry.build(row)
    assert p.name == "openrouter" and p.model == "openai/gpt-oss-120b"   # the configured list, first model leads


def test_the_admin_adds_it_and_tests_the_connection_with_the_environment_key(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-1")
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(ok)))
    make_user(db, phone="01250000088", role="admin")
    ac, ah = login("01250000088")
    r = ac.post("/api/admin/ai/providers", json={"name": "openrouter-live", "kind": "openrouter", "daily_usd": 1.0}, headers=ah)
    assert r.status_code == 201 and r.json()["kind"] == "openrouter" and r.json()["key"] == ""
    pid = r.json()["id"]
    assert ac.post(f"/api/admin/ai/providers/{pid}/test", headers=ah).json() == {"ok": True, "reason": ""}


def test_openrouter_is_closed_by_default(db, monkeypatch):
    """The one provider that can spend real credit: closed until an admin writes "1"."""
    from app.core.settings_store import get_setting
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-1")
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    assert get_setting(db, "ai_openrouter_enabled") == "0"
    assert registry.build_openrouter(db) is None
    from app.orchestration.provider import get_provider
    assert get_provider() is None
