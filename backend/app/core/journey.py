"""Admin journey analytics: how many students reached each step, where they stopped, and counts per day.

One row per (student, step), written the first time that step happens. It holds no content, no names and no contact
details. Days are Cairo days (UTC+2; Egypt has had no daylight saving time since 2023).
"""
from __future__ import annotations
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import JourneyStep

STEPS = ("signup", "upload", "summary", "qa", "quiz", "cards", "plan", "lock_screen")  # in journey order
CAIRO = timezone(timedelta(hours=2))
REPORT_DAYS = 30


def cairo_day(now: datetime) -> date:
    return now.astimezone(CAIRO).date()


def reach(db: Session, user_id: int, step: str, now: datetime | None = None) -> None:
    """Record that a student reached a step. Only the first time counts; later calls do nothing."""
    if step not in STEPS:
        raise ValueError(step)
    now = now or datetime.now(timezone.utc)
    if db.scalar(select(JourneyStep.id).where(JourneyStep.user_id == user_id, JourneyStep.step == step)):
        return
    try:
        with db.begin_nested():
            db.add(JourneyStep(user_id=user_id, step=step, day=cairo_day(now)))
    except IntegrityError:
        pass  # a parallel request recorded the same step first


def report(db: Session, days: int = REPORT_DAYS, now: datetime | None = None) -> dict:
    """Counts only. 'reached' = students who got to the step at least once. 'stopped_here' = students whose furthest step is this one."""
    now = now or datetime.now(timezone.utc)
    since = cairo_day(now) - timedelta(days=days - 1)
    rows = db.execute(select(JourneyStep.user_id, JourneyStep.step)).all()
    reached = Counter(step for _, step in rows)
    furthest: dict[int, int] = {}
    for uid, step in rows:
        furthest[uid] = max(furthest.get(uid, -1), STEPS.index(step))
    stopped = Counter(STEPS[i] for i in furthest.values())
    per_day = db.execute(
        select(JourneyStep.day, JourneyStep.step, func.count())
        .where(JourneyStep.day >= since)
        .group_by(JourneyStep.day, JourneyStep.step)
        .order_by(JourneyStep.day)
    ).all()
    return {
        "steps": [{"step": s, "reached": reached.get(s, 0), "stopped_here": stopped.get(s, 0)} for s in STEPS],
        "per_day": [{"day": d.isoformat(), "step": s, "count": n} for d, s, n in per_day],
        "since": since.isoformat(),
        "days": days,
    }
