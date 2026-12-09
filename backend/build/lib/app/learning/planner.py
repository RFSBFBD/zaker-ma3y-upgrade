"""Deterministic study planner (no AI). Builds dated tasks from exam dates, the student's ready lectures and their weak concepts.
Rules (documented, testable):
- Only subjects with an exam date today or later get tasks. Days available = today .. exam day - 1 (at least 1, at most 60).
- Lectures are ordered weakest first (lowest share of mastered concepts) and spread evenly over the available days.
- A lecture task is 30 min + 5 min per weak concept (max 90). Priority 3 if at least half its concepts are weak or the exam is <= 3 days away, 2 if any are weak, else 1.
- A lecture with concepts the student got wrong more than right gets an extra "weak points" task (20-45 min) two days after its study task (never after the last day).
- The day before the exam: one final review task per subject.
- Regenerating deletes only open auto tasks, skips lectures whose study task is already done, and never touches manual tasks."""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Lecture, Mastery, StudyTask, Subject, SubjectExam
from .mastery import concepts_of
from .stats import _day

MAX_DAYS = 60


def generate(db: Session, user_id: int, today: date | None = None) -> dict:
    today = today or _day(datetime.now(timezone.utc))
    db.execute(delete(StudyTask).where(StudyTask.user_id == user_id, StudyTask.done_at.is_(None), StudyTask.kind.in_(("auto", "weak", "final"))))
    created = 0
    for ex in db.scalars(select(SubjectExam).where(SubjectExam.user_id == user_id, SubjectExam.exam_date >= today).order_by(SubjectExam.exam_date)):
        sub = db.get(Subject, ex.subject_id)
        if not sub or sub.user_id != user_id:
            continue
        last = max(today, ex.exam_date - timedelta(days=1))
        avail = min(MAX_DAYS, (last - today).days + 1)
        done_lec = {t.lecture_id for t in db.scalars(select(StudyTask).where(StudyTask.user_id == user_id, StudyTask.kind == "auto", StudyTask.done_at.is_not(None)))}
        info = []
        for lec in db.scalars(select(Lecture).where(Lecture.user_id == user_id, Lecture.subject_id == sub.id, Lecture.status == "ready").order_by(Lecture.id)):
            if lec.id in done_lec:
                continue
            cs = concepts_of(lec)
            rows = {m.concept: m for m in db.scalars(select(Mastery).where(Mastery.user_id == user_id, Mastery.lecture_id == lec.id))}
            weak = [c for c in cs if c not in rows or rows[c].box <= 1 or rows[c].wrong > rows[c].right]
            bad = [c for c in cs if c in rows and rows[c].wrong > rows[c].right]
            strong = sum(1 for c in cs if c in rows and rows[c].box >= 3)
            info.append((strong / len(cs) if cs else 0.0, lec, len(cs), len(weak), len(bad)))
        info.sort(key=lambda x: (x[0], x[1].id))  # weakest first
        for i, (_, lec, n, w, bad) in enumerate(info):
            off = (i * avail) // len(info)
            due = today + timedelta(days=off)
            near = (ex.exam_date - due).days <= 3
            pr = 3 if (n and w * 2 >= n) or near else 2 if w else 1
            db.add(StudyTask(user_id=user_id, subject_id=sub.id, lecture_id=lec.id, title=f"ذاكر: {lec.title}"[:160], due_date=due, priority=pr, minutes=min(90, 30 + 5 * w), kind="auto")); created += 1
            if bad:
                wd = min(last, due + timedelta(days=2))
                db.add(StudyTask(user_id=user_id, subject_id=sub.id, lecture_id=lec.id, title=f"راجع نقاط الضعف: {lec.title}"[:160], due_date=wd, priority=3, minutes=min(45, 20 + 5 * bad), kind="weak")); created += 1
        db.add(StudyTask(user_id=user_id, subject_id=sub.id, title=f"مراجعة نهائية: {sub.name}"[:160], due_date=last, priority=3, minutes=60, kind="final")); created += 1
    db.flush()
    return {"created": created}


def view(t: StudyTask, today: date) -> dict:
    return {"id": t.id, "subject_id": t.subject_id, "lecture_id": t.lecture_id, "title": t.title, "due_date": t.due_date.isoformat(), "priority": t.priority,
            "minutes": t.minutes, "kind": t.kind, "done": t.done_at is not None, "overdue": t.done_at is None and t.due_date < today, "today": t.due_date == today}
