"""A deterministic stand-in provider for the end-to-end test only.

The critical path (upload -> extract -> cards -> question -> cited answer) has to run in CI without a key, without a
network call and without spending anything, so the browser test drives a real server whose model is scripted here.

Two guards keep it out of production: it loads only when the provider setting is exactly ``e2e-fake`` *and*
``MSP_ALLOW_E2E_PROVIDER=1`` is set in the environment. Either one missing means ``get_provider`` returns None, which
is the app's existing "AI not connected" state. It is never imported by any other module.
"""
from __future__ import annotations

import json
import re

from .provider import GenResult


class E2EFakeProvider:
    name, model = "e2e-fake", "e2e-fake"

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        return 0.0

    def transcribe(self, audio: bytes, mime: str, timeout: float | None = None) -> GenResult:
        return GenResult("نص تفريغ تجريبي.", 10, 5)

    def generate(self, system: str, prompt: str, json_mode: bool = False, timeout: float | None = None) -> GenResult:
        segs = _segments(prompt)
        first = segs[0] if segs else "المحاضرة دي عن موضوع تجريبي."
        p = prompt

        # Gates the platform runs around a model answer: the answer text is a copy of a real segment, so the lexical
        # support check the app applies is satisfied honestly rather than by lowering the gate.
        if '"support"' in p:
            return GenResult(json.dumps({"support": 0.95}), 10, 5)
        if '"judged"' in p:
            return GenResult(json.dumps({"judged": True}), 10, 5)
        if "بطاقات مراجعة" in p or ('"cards"' in p and "JSON" in p):
            cards = [{"front": f"{s.split('،')[0][:60]}؟", "back": s[:80], "cite": n} for n, s in segs[:3]] or \
                    [{"front": f"{first[:60]}؟", "back": first[:80], "cite": 1}]
            return GenResult(json.dumps({"cards": cards}, ensure_ascii=False), 10, 5)
        if '"question"' in p and '"options"' in p:
            return GenResult(json.dumps({"question": f"{first[:50]}؟", "options": ["أ", "ب", "ج", "د"], "answer_idx": 0,
                                         "explanation": first[:80], "cites": [1]}, ensure_ascii=False), 10, 5)
        if '"summary"' in p and '"map"' in p:
            return GenResult(json.dumps({
                "summary": [{"text": s[:70], "cites": [n], "important": n == 1} for n, s in segs[:3]],
                "explanation": [{"title": "الفكرة", "text": s[:90], "cites": [n]} for n, s in segs[:2]],
                "map": {"root": "المحاضرة", "nodes": [{"id": "a", "label": first[:20], "parent": "root"}]},
                "brainstorm": ["إيه اللي يترتب على كده؟"],
            }, ensure_ascii=False), 10, 5)
        # default: a grounded answer that copies a segment
        return GenResult(json.dumps({"answer": first[:160], "cites": [1], "supported": True}, ensure_ascii=False), 10, 5)


def _segments(prompt: str) -> list[tuple[int, str]]:
    """The numbered lecture segments the prompt carries, so replies quote the student's own text."""
    out: list[tuple[int, str]] = []
    for line in prompt.splitlines():
        m = re.match(r"\s*\[(\d+)\]\s*(.+?)\s*$", line)
        if m and len(m.group(2)) > 15:
            out.append((int(m.group(1)), m.group(2)))
    return out
