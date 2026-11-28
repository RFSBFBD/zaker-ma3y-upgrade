"""Gemini adapter against a MOCKED HTTP transport. This checks request shape and error mapping only.
It is NOT evidence that the real provider works; that needs a real key and a real call."""
import httpx
import pytest

from app.orchestration.provider import GeminiProvider, ProviderError, TransientProviderError


def make(handler):
    return GeminiProvider("KEY-123", "gemini-3.1-flash-lite", httpx.Client(transport=httpx.MockTransport(handler)))


def ok(request):
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "نص"}]}}],
                                     "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 4, "thoughtsTokenCount": 2}})


def test_success_parses_text_and_counts_thought_tokens():
    r = make(ok).generate("sys", "hi", json_mode=True)
    assert r.text == "نص" and r.tokens_in == 10 and r.tokens_out == 6


def test_key_goes_in_header_never_in_url_and_json_mode_is_requested():
    seen = {}

    def h(request):
        seen["url"], seen["key"], seen["body"] = str(request.url), request.headers.get("x-goog-api-key"), request.content.decode()
        return ok(request)
    make(h).generate("sys", "hi", json_mode=True)
    assert "KEY-123" not in seen["url"] and seen["key"] == "KEY-123"
    assert "application/json" in seen["body"]


@pytest.mark.parametrize("status", [429, 500, 503])
def test_rate_limit_and_server_errors_are_transient(status):
    with pytest.raises(TransientProviderError):
        make(lambda r: httpx.Response(status)).generate("s", "p")


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_client_errors_are_permanent(status):
    with pytest.raises(ProviderError) as e:
        make(lambda r: httpx.Response(status)).generate("s", "p")
    assert not isinstance(e.value, TransientProviderError)


def test_network_failure_is_transient():
    def h(request):
        raise httpx.ConnectError("down")
    with pytest.raises(TransientProviderError):
        make(h).generate("s", "p")


def test_transcribe_sends_inline_audio():
    seen = {}

    def h(request):
        seen["body"] = request.content.decode()
        return ok(request)
    make(h).transcribe(b"abc", "audio/ogg")
    assert "inlineData" in seen["body"] and "audio/ogg" in seen["body"]


@pytest.mark.parametrize("reason", ["MAX_TOKENS", "SAFETY", "RECITATION"])
def test_a_response_that_did_not_finish_normally_is_refused(reason):
    def cut(req):
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"answer":"الخطوات:'}]}, "finishReason": reason}], "usageMetadata": {}})
    with pytest.raises(ProviderError):
        make(cut).generate("s", "p", json_mode=True)


def test_finish_reason_stop_or_missing_is_accepted():
    assert make(lambda r: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "x"}]}, "finishReason": "STOP"}]})).generate("s", "p").text == "x"
