"""Deterministic progress tracking (no AI). A student marks each concept from a lecture's content map as
understood or not; Leitner boxes decide what to review next. Intervals are fixed and documented.

A "concept" is a topic of the lecture, not a row of a list: the map is read through ``condense_map`` (see
orchestration/study.py), so «عضلة 1» … «عضلة 36» are the topic «عضلات البطن» here and in the quiz. A name that was
folded into a topic still resolves to that topic (``canonical_concept``), so progress a student already recorded on an
item is kept and an old client that still sends an item label is not refused."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Lecture, Mastery, StudyEvent
from ..orchestration.study import condense_map, label_covers, norm_label

INTERVAL_DAYS = [0, 1, 3, 7, 14]  # box 0 = review now
MAX_BOX = len(INTERVAL_DAYS) - 1


def map_nodes(lec: Lecture) -> list[dict]:
    """The lecture's topics as study units (numbered list items folded into the topic they belong to)."""
    m = (lec.pack or {}).get("map") or {}
    return condense_map(m.get("nodes") or [], m.get("root") or "")


def concepts_of(lec: Lecture) -> list[str]:
    return [n["label"] for n in map_nodes(lec)][:60]


def members_of(lec: Lecture, label: str) -> list[str]:
    """The item labels folded into one topic (empty for a topic that was never a list)."""
    k = norm_label(label)
    for n in map_nodes(lec):
        if norm_label(n["label"]) == k:
            return list(n.get("members") or [])
    return []


def canonical_concept(lec: Lecture, name: str) -> str | None:
    """The study unit a name belongs to: the label itself, or the topic that folded it in («عضلة 5» → «عضلات البطن»).
    None only when the name belongs to no topic of this lecture."""
    name = (name or "").strip()
    if not name:
        return None
    k = norm_label(name)
    nodes = map_nodes(lec)
    for n in nodes:
        if norm_label(n["label"]) == k:
            return n["label"]
    for n in nodes:
        if any(norm_label(m) == k for m in (n.get("members") or [])):
            return n["label"]
    for n in nodes:                                    # «عضلة 40» inside «عضلات البطن (37\u201144)» itself
        if label_covers(n["label"], name):
            return n["label"]
    for n in nodes:                                    # «عضلة 5» inside the folded member «عضلات 1\u201112»
        if any(label_covers(m, name) for m in (n.get("members") or [])):
            return n["label"]
    return None


def record(db: Session, user_id: int, lec: Lecture, concept: str, correct: bool, now: datetime | None = None) -> Mastery:
    canon = canonical_concept(lec, concept) if lec.user_id == user_id else None
    if canon is None:
        raise ValueError("unknown_concept")
    now = now or datetime.now(timezone.utc)
    m = db.scalar(select(Mastery).where(Mastery.user_id == user_id, Mastery.lecture_id == lec.id, Mastery.concept == canon))
    if not m:
        m = Mastery(user_id=user_id, lecture_id=lec.id, concept=canon, box=0, right=0, wrong=0, due_at=now)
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
    rows = db.scalars(select(Mastery).where(Mastery.user_id == user_id, Mastery.lecture_id == lec.id)).all()
    # Rows recorded on an item before the map was folded count for the topic it now belongs to; the most advanced row wins.
    best: dict[str, Mastery] = {}
    for m in rows:
        c = canonical_concept(lec, m.concept) or m.concept
        cur = best.get(c)
        if cur is None or (m.box, m.right, -m.wrong) > (cur.box, cur.right, -cur.wrong):
            best[c] = m
    items = []
    for c in concepts_of(lec):
        m = best.get(c)
        items.append({"concept": c, "box": m.box if m else 0, "seen": bool(m), "due": (m is None) or m.due_at <= now,
                      "right": m.right if m else 0, "wrong": m.wrong if m else 0})
    mastered = sum(1 for i in items if i["box"] >= 3)
    items.sort(key=lambda i: (not i["due"], i["box"]))  # due and weakest first
    return {"items": items, "mastered": mastered, "total": len(items)}
