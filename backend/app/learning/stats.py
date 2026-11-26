"""Deterministic study statistics (no AI): streak, daily history, per-subject exam readiness.
Readiness is a transparent heuristic, NOT a prediction of an exam grade:
  readiness = average over all concepts of the student's lectures in the subject of (box / MAX_BOX), unseen concepts count 0.
  coverage  = share of concepts the student has answered at least once.
Weak = unseen, or box <= 1, or more wrong than right. Strong = box >= 3."""
from __future__ import annotations
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Flashcard, Lecture, Mastery, StudyEvent, Subject
from .mastery import MAX_BOX, concepts_of

TZ = ZoneInfo("Africa/Cairo")  # product audience is Egyptian students; a day ends at local midnight


def _day(ts: datetime) -> date:
    return ts.astimezone(TZ).date()


def streak(days: set[date], today: date) -> dict:
    """Current streak counts back from today, or from yesterday if today has no activity yet (the day is not over)."""
    cur, d = 0, today if today in days else today - timedelta(days=1)
    while d in days:
        cur += 1; d -= timedelta(days=1)
    best = run = 0
    prev = None
    for x in sorted(days):
        run = run + 1 if prev and x - prev == timedelta(days=1) else 1
        best = max(best, run); prev = x
    return {"current": cur, "longest": best, "active_today": today in days, "active_days": len(days)}


def history(db: Session, user_id: int, days: int = 30, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    today = _day(now)
    since = now - timedelta(days=days + 1)
    agg: dict[date, dict] = defaultdict(lambda: {"answered": 0, "correct": 0, "cards": 0})
    for e in db.scalars(select(StudyEvent).where(StudyEvent.user_id == user_id, StudyEvent.created_at >= since)):
        a = agg[_day(e.created_at)]
        a["cards" if e.kind == "card" else "answered"] += 1
        a["correct"] += 1 if e.correct else 0
    return [{"date": (today - timedelta(days=i)).isoformat(), **agg.get(today - timedelta(days=i), {"answered": 0, "correct": 0, "cards": 0})} for i in range(days)]


def overview(db: Session, user_id: int, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    today = _day(now)
    all_days = {_day(t) for t in db.scalars(select(StudyEvent.created_at).where(StudyEvent.user_id == user_id))}
    subs = []
    for sub in db.scalars(select(Subject).where(Subject.user_id == user_id).order_by(Subject.id)):
        lecs = db.scalars(select(Lecture).where(Lecture.user_id == user_id, Lecture.subject_id == sub.id, Lecture.status == "ready")).all()
        rows = {(m.lecture_id, m.concept): m for m in db.scalars(select(Mastery).where(Mastery.user_id == user_id, Mastery.lecture_id.in_([l.id for l in lecs] or [0])))}
        total = seen = 0
        score = 0.0
        weak, strong = [], []
        for l in lecs:
            for c in concepts_of(l):
                total += 1
                m = rows.get((l.id, c))
                if m:
                    seen += 1; score += m.box / MAX_BOX
                if (m is None) or m.box <= 1 or m.wrong > m.right:
                    weak.append({"lecture_id": l.id, "concept": c, "seen": bool(m)})
                elif m.box >= 3:
                    strong.append({"lecture_id": l.id, "concept": c})
        readiness = round(100 * score / total) if total else 0
        band = "no_data" if not total else "low" if readiness < 40 else "medium" if readiness < 70 else "high"
        weak.sort(key=lambda w: w["seen"])  # unseen first
        subs.append({"subject_id": sub.id, "name": sub.name, "lectures": len(lecs), "concepts": total, "seen": seen,
                     "coverage": round(100 * seen / total) if total else 0, "readiness": readiness, "band": band,
                     "weak": weak[:10], "strong": strong[:10]})
    due_cards = len(db.scalars(select(Flashcard.id).where(Flashcard.user_id == user_id, Flashcard.due_at <= now)).all())
    return {"streak": streak(all_days, today), "subjects": subs, "due_cards": due_cards}
