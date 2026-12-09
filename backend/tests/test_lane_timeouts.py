"""Every lane has its own call timeout, and the router actually passes it to the provider.

One flat 120 s for every task let a hung key hold a waiting student's question for two minutes before the next key was
tried. The answer lane gets 30 s; only video analysis needs minutes.
"""
import httpx

from app.orchestration import lanes, registry, router as router_mod
from app.orchestration.provider import OpenAICompatProvider
from test_ai_router import _setup, OK_BODY


def test_each_lane_has_a_timeout_and_the_answer_lane_is_short():
    assert lanes.timeout_seconds("qa") == 30.0
    assert lanes.timeout_seconds("explain") == 30.0
    assert lanes.timeout_seconds("quiz") == 60.0
    assert lanes.timeout_seconds("video") == 240.0
    assert lanes.timeout_seconds("nonsense") == 30.0          # an unknown task is treated as a student answer


def test_the_provider_sends_the_timeout_it_was_given():
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(dict(req.extensions.get("timeout") or {}))
        return httpx.Response(200, json=OK_BODY)

    p = OpenAICompatProvider("k", "https://x.example", "m", client=httpx.Client(transport=httpx.MockTransport(handler)))
    p.generate("s", "p", timeout=7.5)
    assert seen and seen[0]["read"] == 7.5


def test_the_router_passes_the_lane_timeout_to_the_call(db, monkeypatch):
    seen: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(dict(req.extensions.get("timeout") or {}))
        return httpx.Response(200, json=OK_BODY)

    monkeypatch.setattr(registry, "client_factory",
                        lambda *a, **k: httpx.Client(transport=httpx.MockTransport(handler)))
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771113", [("t-k", "openai_compat", {"base_url": "https://t.example", "model": "m"})])
    p = registry.resolve(db, "qa", user_id=uid)
    assert isinstance(p, router_mod.Router) and p.timeout == 30.0
    assert p.generate("s", "سؤال").text == "OK"
    assert seen and seen[0]["read"] == 30.0
