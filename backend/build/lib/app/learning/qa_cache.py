"""Own-system answer reuse. An answer that passed the grounding gate is stored per lecture; the same question later is
served from the platform without a model call. Nothing here is shared between students."""
from __future__ import annotations
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import sha256
from ..models import ChatMessage, Lecture, QaCache
from ..orchestration.study import tokenize


def key_for(question: str, intent: str, lang: str | None, extra: str = "") -> str | None:
    toks = tokenize(question)
    if len(toks) < 2:      # too little to tell two questions apart
        return None
    return sha256("|".join([intent or "ask", lang or "", extra, " ".join(toks)]))


def lookup(db: Session, lecture_id: int, key: str | None) -> QaCache | None:
    if not key:
        return None
    return db.scalar(select(QaCache).where(QaCache.lecture_id == lecture_id, QaCache.key == key, QaCache.flagged.is_(False)))


NEAR = 0.8          # share of question words that must match for a reworded question to reuse a stored answer
SHARED_NEAR = 0.85  # stricter for the shared library: that answer is not from the student's own lecture


def _sim(a: list[str], b: list[str]) -> float:
    A, B = set(a), set(b)
    if len(A) < 3 or len(B) < 3:
        return 0.0
    if {t for t in A if any(ch.isdigit() for ch in t)} != {t for t in B if any(ch.isdigit() for ch in t)}:
        return 0.0       # a different number is a different question
    return len(A & B) / len(A | B)


def lookup_near(db: Session, lecture_id: int, question: str, intent: str) -> QaCache | None:
    """Deep search step 2: a reworded version of a question already answered (and checked) for THIS lecture. Same lecture, same student only.
    Flagged (rated bad) answers are never reused."""
    from . import intent as intents
    q = tokenize(question)
    best, score = None, NEAR
    for row in db.scalars(select(QaCache).where(QaCache.lecture_id == lecture_id, QaCache.flagged.is_(False)).limit(300)):
        sc = _sim(q, tokenize(row.question))
        if sc >= score and intents.classify(row.question) == intent:
            best, score = row, sc
    return best


def lookup_shared(db: Session, faculty_id: str, question: str):
    """Deep search step 3: a PUBLISHED, admin-reviewed, open-licence answer for the student's faculty. Served with its credit line."""
    from ..models import SharedAnswer
    q = tokenize(question)
    best, score = None, SHARED_NEAR
    for a in db.scalars(select(SharedAnswer).where(SharedAnswer.status == "published").limit(500)):
        if "*" not in a.faculties and faculty_id not in a.faculties:
            continue
        sc = _sim(q, tokenize(a.question))
        if sc >= score:
            best, score = a, sc
    return best


def serve_shared(db: Session, lec: Lecture, user_id: int, question: str, a) -> ChatMessage:
    text = f"{a.answer}\n\nمن مكتبة الأجوبة المراجَعة. المصدر: {a.attribution} ({a.license}). {a.source_url}".strip()
    db.add(ChatMessage(lecture_id=lec.id, user_id=user_id, role="user", content=question))
    m = ChatMessage(lecture_id=lec.id, user_id=user_id, role="assistant", content=text, cites=[], source="library", served_from_cache=True)
    db.add(m)
    db.flush()
    return m


def store(db: Session, lecture_id: int, key: str | None, question: str, answer: str, cites: list[int]) -> int | None:
    from ..orchestration.study import looks_incomplete
    if not key or looks_incomplete(answer):
        return None            # a cut-off answer is never stored, so it can never be served again
    row = db.scalar(select(QaCache).where(QaCache.lecture_id == lecture_id, QaCache.key == key))
    if row:
        if row.reviewed:      # an admin-reviewed answer is never overwritten by a model answer
            return row.id
        row.answer, row.cites, row.flagged = answer, cites, False
    else:
        row = QaCache(lecture_id=lecture_id, key=key, question=question[:600], answer=answer, cites=cites)
        db.add(row)
    db.flush()
    return row.id


def serve(db: Session, lec: Lecture, user_id: int, question: str, hit: QaCache) -> ChatMessage:
    hit.hits += 1
    db.add(ChatMessage(lecture_id=lec.id, user_id=user_id, role="user", content=question))
    m = ChatMessage(lecture_id=lec.id, user_id=user_id, role="assistant", content=hit.answer, cites=hit.cites, cache_id=hit.id, served_from_cache=True)
    db.add(m)
    db.flush()
    return m
