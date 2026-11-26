"""Deterministic progress tracking (no AI). A student marks each concept from a lecture's content map as
understood or not; Leitner boxes decide what to review next. Intervals are fixed and documented."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Lecture, Mastery, StudyEvent

INTERVAL_DAYS = [0, 1, 3, 7, 14]  # box 0 = review now
MAX_BOX = len(INTERVAL_DAYS) - 1


def concepts_of(lec: Lecture) -> list[str]:
    nodes = ((lec.pack or {}).get("map") or {}).get("nodes") or []
    return [n["label"] for n in nodes][:60]


def record(db: Session, user_id: int, lec: Lecture, concept: str, correct: bool, now: datetime | None = None) -> Mastery:
    if lec.user_id != user_id or concept not in concepts_of(lec):
        raise ValueError("unknown_concept")
    now = now or datetime.now(timezone.utc)
    m = db.scalar(select(Mastery).where(Mastery.user_id == user_id, Mastery.lecture_id == lec.id, Mastery.concept == concept))
    if not m:
        m = Mastery(user_id=user_id, lecture_id=lec.id, concept=concept, box=0, right=0, wrong=0, due_at=now)
        db.add(m)
    if correct:
        m.right += 1
        m.box = min(MAX_BOX, m.box + 1)
    else:
        m.wrong += 1
        m.box = 0
    m.due_at = now + timedelta(days=INTERVAL_DAYS[m.box])
    db.add(StudyEvent(user_id=user_id, kind="concept", lecture_id=lec.id, correct=correct, created_at=now))
    db.flush()
    return m


def progress(db: Session, user_id: int, lec: Lecture, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = {m.concept: m for m in db.scalars(select(Mastery).where(Mastery.user_id == user_id, Mastery.lecture_id == lec.id))}
    items = []
    for c in concepts_of(lec):
        m = rows.get(c)
        items.append({"concept": c, "box": m.box if m else 0, "seen": bool(m), "due": (m is None) or m.due_at <= now,
                      "right": m.right if m else 0, "wrong": m.wrong if m else 0})
    mastered = sum(1 for i in items if i["box"] >= 3)
    items.sort(key=lambda i: (not i["due"], i["box"]))  # due and weakest first
    return {"items": items, "mastered": mastered, "total": len(items)}
