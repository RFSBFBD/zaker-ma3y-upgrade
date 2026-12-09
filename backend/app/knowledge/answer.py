"""The model's answer contract for a sourced medical answer, and how it is rendered for the student.

The model is asked for a list of sentences, each with the references it used, in one JSON object:

    {"sentences": [{"text": "…", "refs": ["L2", "K5"]}, …], "abstain": false}

Nothing here trusts the model: refs must be labels that were actually offered, text is length-capped, and the
JSON is parsed defensively. Rendering numbers the references in the order they first appear, so the student
reads a plain sentence and can follow its number to the exact segment or book page.
"""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field, ValidationError

from .grounding import Checked, Ref

MAX_SENTENCES = 40


class ModelSentence(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    refs: list[str] = []


class ModelAnswer(BaseModel):
    sentences: list[ModelSentence] = []
    abstain: bool = False


def _loads(raw: str) -> object:
    """Tolerant about the framing the model wrapped it in, strict about what parse_sourced then requires (core.jsonish)."""
    from ..core import jsonish
    o = jsonish.loads(raw)
    if o is None:
        raise ValueError("no_json_object")
    return o


def parse_sourced(raw: str, allowed: set[str]) -> ModelAnswer | None:
    """Strict: unknown refs are dropped, a sentence left with no valid ref is dropped, and no sentences means no answer."""
    try:
        o = _loads(raw)
        if not isinstance(o, dict):
            return None
        o["abstain"] = bool(o.get("abstain") is True)
        got = ModelAnswer.model_validate(o)
    except (ValueError, ValidationError):
        return None
    if got.abstain:
        return ModelAnswer(sentences=[], abstain=True)
    kept: list[ModelSentence] = []
    for s in got.sentences[:MAX_SENTENCES]:
        refs = [r for r in dict.fromkeys(s.refs) if isinstance(r, str) and r in allowed][:4]
        text = " ".join(s.text.split())
        if refs and text:
            kept.append(ModelSentence(text=text, refs=refs))
    return ModelAnswer(sentences=kept, abstain=False) if kept else None


def number_refs(sentences: list[Checked]) -> tuple[list[dict], list[dict]]:
    """Assign 1..n to each distinct reference in order of first use. Returns (sentences, sources)."""
    numbers: dict[str, int] = {}
    sources: list[dict] = []
    out: list[dict] = []
    for s in sentences:
        nums: list[int] = []
        for r in s.refs:
            if r.label not in numbers:
                numbers[r.label] = len(numbers) + 1
                sources.append(r.public(numbers[r.label]))
            if numbers[r.label] not in nums:
                nums.append(numbers[r.label])
        out.append({"text": s.text, "refs": nums, "support": s.support})
    return out, sources


def render(sentences: list[Checked]) -> tuple[str, list[dict], list[dict]]:
    """Plain text with inline [n] markers, the numbered reference list, and the structured sentences."""
    numbered, sources = number_refs(sentences)
    lines = []
    for item in numbered:
        marks = "".join(f"[{n}]" for n in item["refs"])
        lines.append(f"{item['text']} {marks}".strip())
    body = "\n".join(lines)
    refs_lines = []
    for s in sources:
        if s["kind"] == "lecture":
            refs_lines.append(f"[{s['number']}] من محتواك: {s['title']} — مقطع {s['n']}")
        else:
            where = f"، ص {s['page']}" if s["page"] else f"، جزء {s['n']}"
            refs_lines.append(f"[{s['number']}] {s['title']}{where} — {s['licence']}. {s['attribution']}".strip())
    content = body + ("\n\nالمصادر:\n" + "\n".join(refs_lines) if refs_lines else "")
    return content, sources, numbered
