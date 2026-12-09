"""The Anthropic API has no response_format, so json_mode is enforced by prefilling the reply.

Without it the Claude path was the only provider with no JSON guarantee at all: the tolerant parser was the whole net.
"""
import json

import httpx

from app.core import jsonish
from app.orchestration.provider import ClaudeProvider


def _provider(text: str, seen: dict) -> ClaudeProvider:
    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"stop_reason": "end_turn",
                                         "content": [{"type": "text", "text": text}],
                                         "usage": {"input_tokens": 3, "output_tokens": 4}})
    return ClaudeProvider("k", "claude-sonnet-4-5", client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_json_mode_prefills_the_reply_and_puts_the_brace_back():
    seen: dict = {}
    p = _provider('"answer":"نص","cites":[1],"supported":true}', seen)
    r = p.generate("s", "p", json_mode=True)
    assert seen["body"]["messages"][-1] == {"role": "assistant", "content": "{"}
    assert r.text.startswith("{")
    assert jsonish.loads(r.text)["answer"] == "نص"


def test_without_json_mode_the_prompt_is_untouched():
    seen: dict = {}
    p = _provider('{"answer":"نص","cites":[1],"supported":true}', seen)
    p.generate("s", "p")
    assert [m["role"] for m in seen["body"]["messages"]] == ["user"]


def test_a_reply_that_already_opens_with_a_brace_is_not_doubled():
    seen: dict = {}
    p = _provider('{"answer":"نص","cites":[1],"supported":true}', seen)
    assert p.generate("s", "p", json_mode=True).text.count("{") == 1
