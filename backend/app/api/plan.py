from __future__ import annotations
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import journey
from ..learning import planner
from ..learning.stats import _day
from ..models import StudyTask, Subject, SubjectExam, User
from .deps import current_user, get_db

router = APIRouter(prefix="/api/plan")
MAX_TASKS = 500


class ExamBody(BaseModel):
    exam_date: date


class TaskBody(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    due_date: date
    subject_id: int | None = None
    priority: int = Field(2, ge=1, le=3)
    minutes: int = Field(30, ge=5, le=600)


def _today() -> date:
    return _day(datetime.now(timezone.utc))


def _task(db: Session, user: User, tid: int) -> StudyTask:
    t = db.get(StudyTask, tid)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "not_found")
    return t


def _subject(db: Session, user: User, sid: int) -> Subject:
    s = db.get(Subject, sid)
    if not s or s.user_id != user.id:
        raise HTTPException(404, "not_found")
    return s


@router.get("/exams")
def exams(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    return [{"subject_id": e.subject_id, "exam_date": e.exam_date.isoformat()} for e in db.scalars(select(SubjectExam).where(SubjectExam.user_id == user.id))]


@router.put("/exams/{subject_id}")
def set_exam(subject_id: int, body: ExamBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    _subject(db, user, subject_id)
    if body.exam_date < _today():
        raise HTTPException(422, "exam_in_past")
    e = db.scalar(select(SubjectExam).where(SubjectExam.user_id == user.id, SubjectExam.subject_id == subject_id))
    if e:
        e.exam_date = body.exam_date
    else:
        db.add(SubjectExam(user_id=user.id, subject_id=subject_id, exam_date=body.exam_date))
    return {"subject_id": subject_id, "exam_date": body.exam_date.isoformat()}


@router.delete("/exams/{subject_id}", status_code=204)
def clear_exam(subject_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    e = db.scalar(select(SubjectExam).where(SubjectExam.user_id == user.id, SubjectExam.subject_id == subject_id))
    if e:
        db.delete(e)


@router.post("/generate")
def generate(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Rebuild the open automatic tasks from exam dates and current progress. Manual and finished tasks are kept."""
    journey.reach(db, user.id, "plan")
    out = planner.generate(db, user.id)
    return out


@router.get("/tasks")
def tasks(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    today = _today()
    rows = db.scalars(select(StudyTask).where(StudyTask.user_id == user.id).order_by(StudyTask.due_date, StudyTask.priority.desc(), StudyTask.id)).all()
    v = [planner.view(t, today) for t in rows]
    return {"today": today.isoformat(), "tasks": v, "overdue": sum(1 for x in v if x["overdue"]), "done": sum(1 for x in v if x["done"]), "total": len(v)}


@router.get("/reminders")
def reminders(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """What to show as an in-app reminder: counts only (open tasks due today, overdue, flashcards due) and up to 3 titles.
    There is no push, WhatsApp or SMS: the reminder appears when the student opens the app."""
    from ..models import Flashcard
    today = _today()
    open_rows = db.scalars(select(StudyTask).where(StudyTask.user_id == user.id, StudyTask.done_at.is_(None), StudyTask.due_date <= today).order_by(StudyTask.due_date, StudyTask.priority.desc(), StudyTask.id)).all()
    cards = db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user.id, Flashcard.due_at <= datetime.now(timezone.utc))) or 0
    return {"today": sum(1 for t in open_rows if t.due_date == today), "overdue": sum(1 for t in open_rows if t.due_date < today),
            "cards_due": cards, "titles": [t.title for t in open_rows[:3]]}


@router.post("/tasks")
def add_task(body: TaskBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if body.subject_id is not None:
        _subject(db, user, body.subject_id)
    if db.scalar(select(func.count()).select_from(StudyTask).where(StudyTask.user_id == user.id)) >= MAX_TASKS:
        raise HTTPException(422, "too_many_tasks")
    t = StudyTask(user_id=user.id, subject_id=body.subject_id, title=body.title.strip(), due_date=body.due_date, priority=body.priority, minutes=body.minutes, kind="manual")
    db.add(t); db.flush()
    return planner.view(t, _today())


class DoneBody(BaseModel):
    done: bool


@router.patch("/tasks/{tid}")
def mark(tid: int, body: DoneBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    t = _task(db, user, tid)
    t.done_at = datetime.now(timezone.utc) if body.done else None
    return planner.view(t, _today())


@router.delete("/tasks/{tid}", status_code=204)
def remove(tid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    db.delete(_task(db, user, tid))
