import httpx
import pytest
from app.orchestration.provider import CloudflareProvider, ProviderError, capped_client


def _p(handler, cap):
    c = capped_client(cap, httpx.MockTransport(handler))
    return CloudflareProvider("tok", "abc123", client=c), c


def test_requests_past_the_cap_are_never_sent():
    sent = []
    def h(req):
        sent.append(1)
        return httpx.Response(200, json={"choices": [{"message": {"content": "x"}, "finish_reason": "stop"}], "usage": {}})
    p, c = _p(h, 2)
    p.generate("s", "u"); p.generate("s", "u")
    with pytest.raises(ProviderError, match="request_ceiling_reached"):
        p.generate("s", "u")
    assert len(sent) == 2 and c._transport.count == 2


def test_failed_attempts_count_toward_the_cap():
    sent = []
    def h(req):
        sent.append(1)
        return httpx.Response(429)
    p, _ = _p(h, 2)
    for _ in range(2):
        with pytest.raises(Exception):
            p.generate("s", "u")
    with pytest.raises(ProviderError, match="request_ceiling_reached"):
        p.generate("s", "u")
    assert len(sent) == 2
