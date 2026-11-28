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
