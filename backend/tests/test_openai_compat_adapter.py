"""openai_compat adapter against a MOCKED transport: request shape, error mapping, URL safety, and use through the admin registry.
NOT evidence that any real vendor works: no real vendor was called."""
import httpx
import pytest

from app.core import secrets
from app.orchestration import registry
from app.orchestration.provider import OpenAICompatProvider, ProviderError, TransientProviderError
from conftest import make_user
from test_library import login

BASE = "https://api.vendor.example/v1"


def make(handler, base=BASE, model="m-1"):
    return OpenAICompatProvider("KEY-9", base, model, httpx.Client(transport=httpx.MockTransport(handler)))


def ok(req):
    return httpx.Response(200, json={"choices": [{"message": {"content": "نص"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}})


def test_request_shape_key_only_in_header_and_tokens_read():
    seen = {}

    def h(req):
        seen.update(url=str(req.url), auth=req.headers.get("authorization"), body=req.content.decode())
        return ok(req)
    r = make(h, base=BASE + "/").generate("sys", "hi", json_mode=True)
    assert r.text == "نص" and (r.tokens_in, r.tokens_out) == (7, 3)
    assert seen["url"] == BASE + "/chat/completions" and seen["auth"] == "Bearer KEY-9" and "KEY-9" not in seen["url"]
    assert "json_object" in seen["body"] and '"m-1"' in seen["body"]


@pytest.mark.parametrize("code,exc", [(429, TransientProviderError), (502, TransientProviderError), (401, ProviderError), (404, ProviderError)])
def test_error_mapping(code, exc):
    with pytest.raises(exc):
        make(lambda req: httpx.Response(code, json={})).generate("s", "p")


def test_truncated_and_bad_shapes_fail_closed():
    for body in ({"choices": [{"message": {"content": "x"}, "finish_reason": "length"}]}, {"choices": []}, {"choices": [{"message": {"content": ""}}]}, {}):
        with pytest.raises(ProviderError):
            make(lambda req, b=body: httpx.Response(200, json=b)).generate("s", "p")

    def boom(req):
        raise httpx.ConnectError("x")
    with pytest.raises(TransientProviderError):
        make(boom).generate("s", "p")
    with pytest.raises(ProviderError):
        make(ok).transcribe(b"x", "audio/wav")


@pytest.mark.parametrize("base", ["http://api.vendor.example/v1", "https://localhost/v1", "https://127.0.0.1/v1", "https://10.0.0.5/v1", "https://192.168.1.2/v1",
                                  "https://169.254.169.254/latest", "https://[::1]/v1", "https://x.internal/v1", "https://user:pw@api.vendor.example/v1", "", "ftp://a.example"])
def test_unsafe_base_urls_are_refused(base):
    with pytest.raises(ValueError):
        OpenAICompatProvider("k", base, "m")


def test_model_required_and_cost_is_a_conservative_ceiling():
    with pytest.raises(ValueError):
        OpenAICompatProvider("k", BASE, "")
    assert abs(make(ok).estimate_cost(1_000_000, 1_000_000) - 1.80) < 1e-9


def test_admin_connection_test_and_routing_use_the_adapter(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    calls = []

    def h(req):
        calls.append((str(req.url), req.headers.get("authorization")))
        return ok(req)
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(h)))
    make_user(db, phone="01250000077", role="admin")
    ac, ah = login("01250000077")
    pid = ac.post("/api/admin/ai/providers", json={"name": "oai-live", "kind": "openai_compat", "base_url": BASE, "model": "m-2", "api_key": "k-oai-1234", "daily_usd": 1.0}, headers=ah).json()["id"]
    assert ac.post(f"/api/admin/ai/providers/{pid}/test", headers=ah).json() == {"ok": True, "reason": ""}
    assert calls[0] == (BASE + "/chat/completions", "Bearer k-oai-1234")
    ac.put(f"/api/admin/ai/providers/{pid}/role", json={"role": "primary"}, headers=ah)
    p = registry.resolve(db, "summary")
    assert p.primary.name == "openai_compat" and p.generate("s", "p").text == "نص"
    bad = ac.post("/api/admin/ai/providers", json={"name": "oai-bad", "kind": "openai_compat", "base_url": "https://127.0.0.1/v1", "model": "m", "api_key": "k-bad-1234", "daily_usd": 1.0}, headers=ah)
    assert bad.status_code == 422 and "base_url_private_host" in bad.text    # a private address is now refused when the admin saves it; nothing is sent
    assert len(calls) == 2
