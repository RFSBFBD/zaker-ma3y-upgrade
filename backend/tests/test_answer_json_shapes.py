"""The model's answer JSON comes in more than one shape. Measured on the live model on 2026-12-09 (gpt-oss-120b,
OpenRouter): the same question produced a plain object once and a one-level-deep {"final": "<escaped json>"} the next
time. Before the unwrap the second shape parsed to nothing, so the run abstained with unsupported_or_invalid even
though the inner answer was valid and correctly cited — the "variable abstention" ticket.

These tests pin the two rules that matter: the wrapper shape now parses, and anything genuinely malformed still fails
closed (parse_answer returns None, so the run abstains instead of showing a guess).
"""
from __future__ import annotations

import json

from app.orchestration.study import Segment, _loads, parse_answer

SEGS = [Segment(1, "Warfarin inhibits vitamin K epoxide reductase."),
        Segment(2, "The target INR for most patients on warfarin is 2.5."),
        Segment(3, "Heparin acts through antithrombin and has a rapid effect.")]

PLAIN = json.dumps({"answer": "The target INR for most patients on warfarin is 2.5.", "cites": [2], "supported": True},
                    ensure_ascii=False)
NESTED = json.dumps({"final": PLAIN}, ensure_ascii=False)
# captured verbatim from the live model: a corrupted object whose key runs into the brace
MALFORMED = '{"final{ "answer" , "cites" : [ ] , "supported" : false }'


def test_plain_json_still_parses() -> None:
    ans = parse_answer(PLAIN, SEGS)
    assert ans is not None and ans.cites == [2]


def test_nested_final_wrapper_is_unwrapped() -> None:
    assert _loads(NESTED)["answer"].startswith("The target INR")
    ans = parse_answer(NESTED, SEGS)
    assert ans is not None, "a valid answer wrapped one level deep must not abstain"
    assert ans.cites == [2]


def test_malformed_json_still_abstains() -> None:
    assert parse_answer(MALFORMED, SEGS) is None


def test_fenced_block_still_parses() -> None:
    assert parse_answer("```json\n" + PLAIN + "\n```", SEGS) is not None


def test_unsupported_false_is_not_an_answer() -> None:
    assert parse_answer(json.dumps({"answer": "x", "cites": [1], "supported": False}), SEGS) is None
