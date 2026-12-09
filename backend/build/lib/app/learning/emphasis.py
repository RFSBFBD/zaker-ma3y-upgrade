"""What past exams in this subject touched, per lecture concept. Deterministic word matching, no model call.

This is a count of how often a concept's words appear in the questions the student pasted in. It says nothing
about what a future exam will contain, and it is only as good as the sample: a few exams are a small sample."""
from __future__ import annotations
import re
from ..orchestration.study import tokenize

_PREFIX = re.compile(r"(?<![\w])(?:و|ب|وب|ك|لل?)(?=ال)")  # 'والوحدات', 'بالزورب': strip the glued prefix so the concept still matches


def _tok(t: str) -> list[str]:
    return tokenize(_PREFIX.sub("", t))


MIN_Q, MAX_Q = 12, 700
SMALL_SAMPLE = 30


def split_questions(body: str) -> list[str]:
    """Questions are blocks separated by blank lines, or lines that start a new numbered item (1. / 2) / Q3 / س4)."""
    text = body.replace("\r", "").strip()
    chunks = re.split(r"\n\s*\n|\n(?=\s*(?:\d{1,3}\s*[.)\-:]|[QqسS]\s*\d{1,3}\s*[.)\-:]?)\s)", text)
    return [c.strip()[:MAX_Q] for c in chunks if c and len(c.strip()) >= MIN_Q][:400]


def analyse(exams: list[tuple[str, str]], concepts: list[str]) -> dict:
    """exams: (title, body). A question matches a concept when at least half of the concept's words (min 1)
    appear in it. Returns per-concept counts with up to 2 short quoted examples, newest data last."""
    qs: list[tuple[str, str, set[str]]] = []
    for title, body in exams:
        for q in split_questions(body):
            qs.append((title, q, set(_tok(q))))
    out = []
    for c in concepts:
        ct = set(_tok(c))
        if not ct:
            continue
        need = max(1, (len(ct) + 1) // 2)
        hits = [(t, q) for t, q, tk in qs if len(ct & tk) >= need]
        if hits:
            out.append({"concept": c, "questions": len(hits), "examples": [{"exam": t, "text": q[:160]} for t, q in hits[:2]]})
    out.sort(key=lambda r: (-r["questions"], r["concept"]))
    total = len(qs)
    return {"exams": len(exams), "total_questions": total, "small_sample": total < SMALL_SAMPLE, "concepts": out,
            "no_match": [c for c in concepts if c not in {r["concept"] for r in out}]}
