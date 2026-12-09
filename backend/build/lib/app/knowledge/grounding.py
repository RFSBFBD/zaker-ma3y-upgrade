"""Per-sentence attribution.

The old gate checked a whole answer at once (one support ratio for all of it, one list of segment numbers).
That lets a correct sentence carry an invented one. Here every sentence is checked on its own against the
references it claims, and a sentence that fails is removed instead of being shown:

  * it must cite at least one reference that was actually put in front of the model;
  * every number in it must appear in that reference (a figure with no source is the most dangerous kind of error);
  * a share of its content words must appear in that reference (lexical support, a heuristic, not proof).

If too little of the answer survives, the whole answer abstains. Nothing is ever shown as "supported" on the
strength of a neighbour sentence.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..learning import xcheck
from ..orchestration.study import tokenize

MIN_SUPPORT = 0.35    # share of the sentence's content words that the cited text also contains
MIN_KEPT = 0.5        # below this share of grounded sentences the answer abstains instead of half-answering
FRAMING_TOKENS = 4    # "خلينا نشوف:" carries no claim; too short to judge, so it is not counted either way
MAX_SENTENCES = 40

# What the student reads when neither his content nor the approved library supports an answer.
NO_SUPPORT_TEXT = ("مش موجود في المحتوى بتاعك ولا في المصادر المعتمدة اللي عندنا، فمش هخمّن. "
                   "لو المعلومة في محاضرة تانية أو في مرجع عندك، ارفعه وأنا أجاوب منه بالسند.")

_SENT_END = re.compile(r"(?<=[.!؟?])\s+")
_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")


@dataclass(frozen=True)
class Ref:
    """One citable place: a segment of the student's own lecture, or a chunk of an approved source."""
    label: str                    # short id the model writes: "L3" (lecture segment 3) or "K7" (source chunk 7)
    kind: str                     # lecture | source
    text: str
    title: str = ""
    n: int | None = None          # segment number / chunk number inside its own document
    lecture_id: int | None = None
    source_id: int | None = None
    page: str = ""
    url: str = ""
    licence: str = ""
    attribution: str = ""

    def public(self, number: int) -> dict:
        """What the student sees: where this came from, in words, with the credit line for a source."""
        out = {"number": number, "kind": self.kind, "label": self.label, "title": self.title, "page": self.page,
               "url": self.url, "licence": self.licence, "attribution": self.attribution, "n": self.n}
        if self.kind == "lecture":
            out["lecture_id"] = self.lecture_id
        else:
            out["source_id"] = self.source_id
        return out


@dataclass
class Checked:
    text: str
    refs: list[Ref]
    support: float


@dataclass
class Verdict:
    sentences: list[Checked]
    dropped: list[dict]
    ok: bool
    reason: str = ""


def split_sentences(text: str, max_sentences: int = MAX_SENTENCES) -> list[str]:
    """Split an answer into claim-sized sentences. Bullets and line breaks always end a sentence, so a list of
    steps is checked step by step and one invented step cannot hide inside a paragraph."""
    out: list[str] = []
    for line in (text or "").replace("\r", "").split("\n"):
        line = _BULLET.sub("", line).strip()
        if not line:
            continue
        for part in _SENT_END.split(line):
            part = part.strip()
            if not part:
                continue
            if out and len(part) < 12:      # "و" / "أيوه" belongs to the sentence before it
                out[-1] = f"{out[-1]} {part}"
            else:
                out.append(part)
    return out[:max_sentences]


def support_ratio(sentence: str, refs: list[Ref]) -> float:
    toks = set(tokenize(sentence))
    if not toks:
        return 0.0
    src = {t for r in refs for t in tokenize(r.text)}
    return len(toks & src) / len(toks)


def check_sentence(sentence: str, labels: list[str], refs_by_label: dict[str, Ref],
                   min_support: float = MIN_SUPPORT) -> tuple[Checked | None, str]:
    """Return (checked sentence, "") when the sentence is grounded, or (None, reason) when it must be removed."""
    valid = [refs_by_label[l] for l in labels if l in refs_by_label]
    if not valid:
        return None, "no_ref"
    if len(tokenize(sentence)) < FRAMING_TOKENS:
        return None, "framing"
    source = "\n".join(r.text for r in valid)
    missing = xcheck.unanchored(sentence, source)
    if missing:
        return None, "unanchored"          # a number or term the cited text does not contain
    ratio = support_ratio(sentence, valid)
    if ratio < min_support:
        return None, "weak"
    return Checked(text=sentence, refs=valid, support=round(ratio, 3)), ""


def verify_sentences(items: list[dict], refs_by_label: dict[str, Ref], min_support: float = MIN_SUPPORT,
                     min_kept: float = MIN_KEPT) -> Verdict:
    """items: [{"text": str, "refs": [label, ...]}] exactly as the model returned them."""
    kept: list[Checked] = []
    dropped: list[dict] = []
    judged = 0
    for it in (items or [])[:MAX_SENTENCES]:
        if not isinstance(it, dict):
            dropped.append({"reason": "bad_item"})
            continue
        text = it.get("text") if isinstance(it.get("text"), str) else ""
        labels = it.get("refs") if isinstance(it.get("refs"), list) else []
        labels = [l for l in labels if isinstance(l, str)]
        if not text.strip():
            dropped.append({"reason": "empty"})
            continue
        got, reason = check_sentence(text.strip()[:600], labels, refs_by_label, min_support)
        if reason == "framing":
            continue                      # carries no claim: neither kept nor counted against the answer
        judged += 1
        if got:
            kept.append(got)
        else:
            dropped.append({"text": text.strip()[:200], "reason": reason})
    if not kept:
        return Verdict(sentences=[], dropped=dropped, ok=False, reason="not_in_content")
    if any(d.get("reason") == "unanchored" for d in dropped):
        # An invented figure or term means the model is not copying from its references at all. Even with the rest of
        # the sentences grounded, the answer as a whole cannot be trusted, so nothing is shown.
        return Verdict(sentences=kept, dropped=dropped, ok=False, reason="unanchored_claim")
    if judged and len(kept) / judged < min_kept:
        return Verdict(sentences=kept, dropped=dropped, ok=False, reason="mostly_unsupported")
    return Verdict(sentences=kept, dropped=dropped, ok=True)
