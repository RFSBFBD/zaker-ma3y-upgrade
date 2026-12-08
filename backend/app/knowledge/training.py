"""What may and may not become training data.

The owner's rule, and the reason this module exists: a student's lectures, notes, questions and answers are used
at retrieval and answer time only. They never enter a training dataset. The first training set is built from the
approved reference sources alone, with each pair traced back to the source, its licence and its credit line, and
each answer written or accepted by a human.

The one exception is explicit and off by default: a student can tick "allow my content to help improve the
platform" in their account. Until that flag is on, `student_examples` returns nothing, and the export used for
fine-tuning never touches a student's rows. `build_dataset` therefore reads only `medical_sources` and
`medical_chunks`; a test asserts that no SQL issued during a source-only build names a student table.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import MedicalChunk, MedicalSource, User
from . import licences

# Tables that hold a student's own content. A dataset build must never read one of these.
FORBIDDEN_TABLES = ("lectures", "chat_messages", "chat_threads", "qa_cache", "notes", "note_images",
                    "exam_refs", "uploads", "flashcards", "study_events", "mastery")

CONSENT_KEY = "ai_training_opt_in"


def consent_on(user: User) -> bool:
    return bool(getattr(user, CONSENT_KEY, False))


def set_consent(db: Session, user: User, allow: bool) -> bool:
    setattr(user, CONSENT_KEY, bool(allow))
    db.flush()
    return bool(allow)


def source_examples(db: Session, faculty_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
    """Every citable chunk of a published, commercially usable source, with the provenance a training pair needs.

    These are INPUTS, not answers: the simplified target is written or accepted by a human reviewer, because a
    synthetic target is exactly the kind of unverified medical claim this platform refuses to show a student.
    """
    rows = db.execute(select(MedicalChunk, MedicalSource).join(MedicalSource, MedicalSource.id == MedicalChunk.source_id)
                      .where(MedicalSource.status == "published").order_by(MedicalSource.id, MedicalChunk.n).limit(limit)).all()
    out: list[dict[str, Any]] = []
    for chunk, src in rows:
        if not licences.is_allowed(src.licence):
            continue
        if faculty_id and not ("*" in (src.faculties or []) or faculty_id in (src.faculties or [])):
            continue
        out.append({"task": "simplify", "source_id": src.id, "chunk": chunk.n, "input": chunk.text, "output": None,
                    "needs_human_review": True, "licence": src.licence, "share_alike": licences.needs_share_alike(src.licence),
                    "attribution": src.attribution, "title": src.title, "page": chunk.page, "language": src.language})
    return out


def approved_pairs(path: str, db: Session) -> list[dict[str, Any]]:
    """Load a JSONL of human-approved (input, output) pairs. A pair without a published source, a licence and a credit
    line is refused: a training set with unclear provenance is not usable, whatever its size."""
    published = {s.id: s for s in db.scalars(select(MedicalSource).where(MedicalSource.status == "published")).all()}
    out: list[dict[str, Any]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        src = published.get(rec.get("source_id"))
        if not src or not licences.is_allowed(src.licence) or not str(rec.get("output") or "").strip():
            continue
        out.append({"task": rec.get("task", "simplify"), "input": str(rec.get("input") or "")[:4000], "output": str(rec["output"])[:4000],
                    "source_id": src.id, "chunk": rec.get("chunk"), "licence": src.licence, "attribution": src.attribution,
                    "reviewed_by": rec.get("reviewed_by"), "language": src.language})
    return out


def student_examples(db: Session, user: User, limit: int = 100) -> list[dict[str, Any]]:
    """A student's own content, and only with their explicit opt-in. Empty by default, for every student."""
    if not consent_on(user):
        return []
    from ..models import ChatMessage, QaFeedback
    rows = db.scalars(select(ChatMessage).join(QaFeedback, QaFeedback.message_id == ChatMessage.id).where(
        QaFeedback.user_id == user.id, QaFeedback.rating == "up", ChatMessage.user_id == user.id,
        ChatMessage.role == "assistant", ChatMessage.abstained.is_(False)).order_by(ChatMessage.id.desc()).limit(limit)).all()
    out: list[dict[str, Any]] = []
    for m in rows:
        prev = db.scalar(select(ChatMessage).where(ChatMessage.lecture_id == m.lecture_id, ChatMessage.id < m.id,
                                                   ChatMessage.role == "user").order_by(ChatMessage.id.desc()).limit(1))
        if prev:
            out.append({"task": "simplify", "input": prev.content[:2000], "output": m.content[:4000], "student_id": user.id,
                        "needs_human_review": True, "source": "student_opt_in"})
    return out


def build_dataset(db: Session, *, faculty_id: str | None = None, approved_path: str | None = None,
                  limit: int = 500) -> dict[str, Any]:
    """The only dataset builder. Sources and human-approved pairs; student rows only through the opt-in path,
    which is empty unless a student switched it on."""
    candidates = source_examples(db, faculty_id, limit)
    pairs = approved_pairs(approved_path, db) if approved_path else []
    return {"candidates": len(candidates), "approved_pairs": len(pairs), "sources_only": True,
            "forbidden_tables": list(FORBIDDEN_TABLES),
            "note": "student content is never read here; see student_examples for the opt-in path",
            "records": pairs or candidates}
