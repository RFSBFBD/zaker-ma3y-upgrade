"""Claude (Anthropic Messages API) adapter against a MOCKED transport: request shape, error mapping, cut-off answers, and use
through the admin registry, plus the equal-priority load spreading. NO real Anthropic call is made here: this is not evidence
that a real key or model id works."""
import httpx
import pytest

from app.orchestration import registry
from app.orchestration.provider import ANTHROPIC_VERSION, ClaudeProvider, ProviderError, TransientProviderError
from conftest import make_user
from test_library import login


def make(handler, model="claude-sonnet-4-5"):
    return ClaudeProvider("KEY-9", model, httpx.Client(transport=httpx.MockTransport(handler)))


def ok(req):
    return httpx.Response(200, json={"content": [{"type": "text", "text": "نص"}], "stop_reason": "end_turn",
                                     "usage": {"input_tokens": 7, "output_tokens": 3}})


def test_request_shape_key_in_header_system_top_level_and_tokens_read():
    seen = {}

    def h(req):
        seen.update(url=str(req.url), key=req.headers.get("x-api-key"), ver=req.headers.get("anthropic-version"),
                    auth=req.headers.get("authorization"), body=req.content.decode())
        return ok(req)
    r = make(h).generate("sys", "hi")
    assert r.text == "نص" and (r.tokens_in, r.tokens_out) == (7, 3)
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["key"] == "KEY-9" and seen["ver"] == ANTHROPIC_VERSION and seen["auth"] is None   # the key never rides in Authorization
    assert '"system"' in seen["body"] and "sys" in seen["body"] and '"max_tokens"' in seen["body"]
    assert "KEY-9" not in seen["body"] and "KEY-9" not in seen["url"]


@pytest.mark.parametrize("code,exc", [(429, TransientProviderError), (502, TransientProviderError), (401, ProviderError), (404, ProviderError)])
def test_error_mapping(code, exc):
    with pytest.raises(exc):
        make(lambda req: httpx.Response(code, json={})).generate("s", "p")


def test_cut_off_and_bad_shapes_fail_closed():
    bodies = ({"content": [{"type": "text", "text": "x"}], "stop_reason": "max_tokens"},
              {"content": [], "stop_reason": "end_turn"},
              {"content": [{"type": "text", "text": "  "}], "stop_reason": "end_turn"},
              {})
    for body in bodies:
        with pytest.raises(ProviderError):
            make(lambda req, b=body: httpx.Response(200, json=b)).generate("s", "p")

    def boom(req):
        raise httpx.ConnectError("x")
    with pytest.raises(TransientProviderError):
        make(boom).generate("s", "p")
    with pytest.raises(ProviderError):
        make(ok).transcribe(b"x", "audio/wav")


def test_only_text_blocks_are_read_and_model_is_required():
    def h(req):
        return httpx.Response(200, json={"content": [{"type": "thinking", "thinking": "hidden"}, {"type": "text", "text": "الجواب"}],
                                         "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 2}})
    assert make(h).generate("s", "p").text == "الجواب"      # reasoning blocks are dropped, never stored or shown
    with pytest.raises(ValueError):
        ClaudeProvider("k", "")


def test_cost_is_a_conservative_ceiling():
    assert abs(make(ok).estimate_cost(1_000_000, 1_000_000) - 36.0) < 1e-9


def test_admin_can_add_a_claude_key_and_it_is_used(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    calls = []

    def h(req):
        calls.append(str(req.url))
        return ok(req)
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(h)))
    make_user(db, phone="01250000091", role="admin")
    ac, ah = login("01250000091")
    res = ac.post("/api/admin/ai/providers", json={"name": "claude-1", "kind": "anthropic", "model": "claude-sonnet-4-5", "api_key": "sk-ant-1234", "daily_usd": 1.0}, headers=ah)
    assert res.status_code == 201
    pid = res.json()["id"]
    assert res.json()["key"] == "••••1234" and "sk-ant-1234" not in res.text   # the key is never returned after saving
    assert ac.post(f"/api/admin/ai/providers/{pid}/test", headers=ah).json() == {"ok": True, "reason": ""}
    ac.put(f"/api/admin/ai/providers/{pid}/role", json={"role": "primary"}, headers=ah)
    p = registry.resolve(db, "summary")
    assert p.primary.name == "anthropic" and p.generate("s", "p").text == "نص"
    assert calls and all(c == "https://api.anthropic.com/v1/messages" for c in calls)


def test_keys_with_the_same_priority_share_the_load(db, monkeypatch):
    """Two keys at the same priority: the one used less today goes first, so the requests split between them instead of
    the first key taking everything. A key at a worse priority is only reached when the first ones fail."""
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.setattr(registry, "client_factory", lambda: httpx.Client(transport=httpx.MockTransport(ok)))
    make_user(db, phone="01250000092", role="admin")
    ac, ah = login("01250000092")
    a = ac.post("/api/admin/ai/providers", json={"name": "cl-a", "kind": "anthropic", "api_key": "k-aaaa", "priority": 50, "daily_usd": 1.0}, headers=ah).json()["id"]
    b = ac.post("/api/admin/ai/providers", json={"name": "cl-b", "kind": "anthropic", "api_key": "k-bbbb", "priority": 50, "daily_usd": 1.0}, headers=ah).json()["id"]
    ac.put(f"/api/admin/ai/providers/{a}/role", json={"role": "primary"}, headers=ah)
    ac.put(f"/api/admin/ai/providers/{b}/role", json={"role": "fallback"}, headers=ah)
    usage = {"cl-a": 5, "cl-b": 1}
    monkeypatch.setattr(registry, "today_usage", lambda db_, label: (usage.get(label, 0), 0))
    p = registry.resolve(db, "summary")
    assert getattr(p.primary, "label") == "cl-b"
    usage.update({"cl-a": 1, "cl-b": 6})                      # usage moves: so does the first key
    assert getattr(registry.resolve(db, "summary").primary, "label") == "cl-a"


def test_a_cut_answer_escalates_before_it_fails():
    import json as _json
    budgets = []

    def h(req):
        budgets.append(_json.loads(req.content.decode())["max_tokens"])
        if len(budgets) == 1:
            return httpx.Response(200, json={"content": [], "stop_reason": "max_tokens", "usage": {}})
        return ok(req)

    r = make(h).generate("sys", "hi")
    assert budgets == [4000, 8000] and r.text == "نص"
