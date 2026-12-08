"""Cloudflare adapter against a MOCKED transport: request shape and error mapping only. NOT evidence the real service works."""
import httpx
import pytest
from app.orchestration.provider import CloudflareProvider, ProviderError, TransientProviderError


def make(handler, model="@cf/openai/gpt-oss-120b", acct="abc123"):
    return CloudflareProvider("TOKEN-1", acct, model, httpx.Client(transport=httpx.MockTransport(handler)))


def ok(request):
    return httpx.Response(200, json={"choices": [{"message": {"content": "نص"}}], "usage": {"prompt_tokens": 12, "completion_tokens": 5}})


def test_success_shape_and_cost():
    p = make(ok); r = p.generate("sys", "hi", json_mode=True)
    assert r.text == "نص" and r.tokens_in == 12 and r.tokens_out == 5
    assert abs(p.estimate_cost(1_000_000, 1_000_000) - 1.10) < 1e-9          # 0.35 + 0.75 from the official pricing page


def test_token_in_header_not_url_and_json_mode_body():
    seen = {}

    def h(req):
        seen.update(url=str(req.url), auth=req.headers.get("authorization"), body=req.content.decode())
        return ok(req)
    make(h).generate("sys", "hi", json_mode=True)
    assert "TOKEN-1" not in seen["url"] and seen["auth"] == "Bearer TOKEN-1"
    assert seen["url"] == "https://api.cloudflare.com/client/v4/accounts/abc123/ai/v1/chat/completions"
    assert "json_object" in seen["body"] and "gpt-oss-120b" in seen["body"]


@pytest.mark.parametrize("code,exc", [(429, TransientProviderError), (503, TransientProviderError), (401, ProviderError), (400, ProviderError)])
def test_error_mapping(code, exc):
    with pytest.raises(exc):
        make(lambda req: httpx.Response(code, json={})).generate("s", "p")


def test_transport_error_and_bad_shapes_fail_closed():
    def boom(req):
        raise httpx.ConnectError("x")
    with pytest.raises(TransientProviderError):
        make(boom).generate("s", "p")
    for payload in ({}, {"choices": []}, {"choices": [{"message": {"content": None}}]}):
        with pytest.raises(ProviderError):
            make(lambda req, p=payload: httpx.Response(200, json=p)).generate("s", "p")
    with pytest.raises(ProviderError):
        make(lambda req: httpx.Response(200, text="not json")).generate("s", "p")


def test_account_id_cannot_inject_into_url_and_no_transcribe():
    with pytest.raises(ValueError):
        CloudflareProvider("t", "../evil", "m")
    with pytest.raises(ProviderError):
        make(ok).transcribe(b"x", "audio/mp3")


def test_get_provider_selection(monkeypatch):
    from app.core import config
    from app.orchestration import provider
    base = dict(ai_provider="cloudflare", cloudflare_api_token=None, cloudflare_account_id="a1", gemini_api_key=None, cloudflare_model="m")
    monkeypatch.setattr(provider, "get_settings", lambda: type("S", (), base)())
    assert provider.get_provider() is None                                   # no token: honest "AI not connected"
    monkeypatch.setattr(provider, "get_settings", lambda: type("S", (), {**base, "cloudflare_api_token": "t"})())
    assert provider.get_provider().name == "cloudflare"


def test_observed_real_shape_synthetic_equivalent_drops_reasoning():
    """Synthetic body with the field layout of the one real diagnostic response. Contents are made up; no real output or secret."""
    body = {"id": "id-1", "object": "chat.completion", "created": 1, "model": "@cf/openai/gpt-oss-120b",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": '{"summary": "ملخص", "parts": ["A", "B"]}', "refusal": None, "annotations": None,
                "audio": None, "function_call": None, "reasoning": "HIDDEN-THINKING", "reasoning_content": "HIDDEN-THINKING"}}],
            "usage": {"prompt_tokens": 140, "completion_tokens": 175, "total_tokens": 315, "neurons": 16.39}}
    r = make(lambda req: httpx.Response(200, json=body)).generate("s", "p", json_mode=True)
    assert r.tokens_in == 140 and r.tokens_out == 175
    assert "HIDDEN" not in r.text and "HIDDEN" not in repr(r)
    import json
    assert json.loads(r.text)["parts"] == ["A", "B"]


def test_truncated_or_empty_content_fails_closed_without_leaking_reasoning():
    cut = {"choices": [{"finish_reason": "length", "message": {"content": '{"summary": "نص نا', "reasoning": "SECRET-THOUGHT"}}], "usage": {}}
    empty = {"choices": [{"finish_reason": "stop", "message": {"content": None, "reasoning": "SECRET-THOUGHT"}}], "usage": {}}
    for body in (cut, empty):
        with pytest.raises(ProviderError) as e:
            make(lambda req, b=body: httpx.Response(200, json=b)).generate("s", "p")
        assert "SECRET-THOUGHT" not in str(e.value)


def test_a_budget_cut_escalates_to_a_bigger_budget_and_answers():
    """A reasoning model can spend the whole output budget on hidden thinking. The adapter asks again with more room
    instead of failing the student after the whole wait: the cut attempt is never parsed, only the finished one."""
    import json as _json
    budgets = []

    def h(req):
        budgets.append(_json.loads(req.content.decode())["max_tokens"])
        if len(budgets) == 1:
            return httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {"content": '{"summary": "نص نا'}}], "usage": {}})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": '{"summary": "تام"}'}}],
                                         "usage": {"prompt_tokens": 9, "completion_tokens": 40}})

    r = make(h).generate("s", "p", json_mode=True)
    assert budgets == [4000, 8000]                      # one escalation step, not an unbounded loop
    assert r.text == '{"summary": "تام"}' and (r.tokens_in, r.tokens_out) == (9, 40)


def test_a_cut_that_survives_every_budget_still_fails_closed():
    def h(req):
        return httpx.Response(200, json={"choices": [{"finish_reason": "length", "message": {"content": '{"sum'}}], "usage": {}})

    with pytest.raises(ProviderError) as e:
        make(h).generate("s", "p", json_mode=True)
    assert str(e.value) == "truncated"
