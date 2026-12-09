"""Reading a model's JSON when the model wraps it badly.

Two real OpenRouter calls (2026-12-08, gpt-oss-120b, json_mode on) show the failure this exists for:
one reply was a perfect answer inside a broken outer key, `{"final{":{"answer":...,"cites":[1],"supported":true}}`,
and one judge reply was prose with a stray brace, `{"analysis}: Need to check ...`. The first was a correct answer
thrown away by a `json.loads` that only tolerated code fences.

This module repairs the FRAMING only. It finds the object; every caller still applies its own rules to what it finds
(supported=true as a real boolean, real citation numbers, contradicted=false). Nothing here can make an unsupported
answer acceptable, and a reply with no parseable object still returns None.
"""
from __future__ import annotations

import json
import re

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def _balanced(text: str):
    """Every `{...}` block in the text, outermost first, ignoring braces inside strings."""
    for start, ch in enumerate(text):
        if ch != "{":
            continue
        depth, in_str, esc = 0, False, False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    yield text[start:i + 1]
                    break


def loads(raw: str | None):
    """The first object in the reply that parses as JSON: the whole text first, then any balanced block."""
    text = _FENCE.sub("", (raw or "").strip())
    for candidate in [text, *_balanced(text)]:
        try:
            o = json.loads(candidate)
        except ValueError:
            continue
        if isinstance(o, dict):
            return o
    return None


def find(raw: str | None, keys: tuple[str, ...]):
    """The object the model meant: the reply itself, or a nested one that carries the keys we expect."""
    def dig(o, depth: int):
        if not isinstance(o, dict) or depth > 4:
            return None
        if all(k in o for k in keys):
            return o
        for v in o.values():
            got = dig(v, depth + 1)
            if got is not None:
                return got
        return None
    return dig(loads(raw), 0)
