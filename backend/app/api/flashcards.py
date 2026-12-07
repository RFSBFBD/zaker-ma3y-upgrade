from __future__ import annotations
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core import journey
from ..learning import srs
from ..models import Flashcard, FlashcardReview, Lecture, StudyEvent, User
from .deps import current_user, get_db

router = APIRouter(prefix="/api/flashcards")
MAX_CARDS = 2000


class CardBody(BaseModel):
    front: str = Field(min_length=1, max_length=500)
    back: str = Field(min_length=1, max_length=1000)
    lecture_id: int | None = None


class ReviewBody(BaseModel):
    grade: int = Field(ge=0, le=3)


def _view(c: Flashcard) -> dict:
    return {"id": c.id, "front": c.front, "back": c.back, "lecture_id": c.lecture_id, "source": c.source, "reps": c.reps,
            "interval_days": c.interval_days, "due_at": c.due_at.isoformat()}


def _mine(db: Session, user: User, cid: int) -> Flashcard:
    c = db.get(Flashcard, cid)
    if not c or c.user_id != user.id:
        raise HTTPException(404, "not_found")      # someone else's card looks the same as a missing one
    return c


def _lecture_ok(db: Session, user: User, lid: int | None) -> None:
    if lid is not None:
        lec = db.get(Lecture, lid)
        if not lec or lec.user_id != user.id:
            raise HTTPException(404, "lecture_not_found")


@router.get("")
def listing(lecture_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    q = select(Flashcard).where(Flashcard.user_id == user.id)
    if lecture_id is not None:
        q = q.where(Flashcard.lecture_id == lecture_id)
    return [_view(c) for c in db.scalars(q.order_by(Flashcard.id.desc()).limit(500))]


@router.get("/due")
def due(limit: int = 20, db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(Flashcard).where(Flashcard.user_id == user.id, Flashcard.due_at <= now).order_by(Flashcard.due_at).limit(max(1, min(limit, 50))))
    return [_view(c) for c in rows]


@router.get("/stats")
def stats(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    now = datetime.now(timezone.utc)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    total = db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user.id)) or 0
    due_n = db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user.id, Flashcard.due_at <= now)) or 0
    done = db.scalar(select(func.count()).select_from(FlashcardReview).where(FlashcardReview.user_id == user.id, FlashcardReview.created_at >= day)) or 0
    return {"total": total, "due": due_n, "reviewed_today": done}


@router.post("", status_code=201)
def add(body: CardBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    _lecture_ok(db, user, body.lecture_id)
    if (db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user.id)) or 0) >= MAX_CARDS:
        raise HTTPException(409, "too_many_cards")
    c = Flashcard(user_id=user.id, lecture_id=body.lecture_id, front=body.front.strip(), back=body.back.strip())
    if not c.front or not c.back:
        raise HTTPException(422, "empty")
    db.add(c); db.flush()
    return _view(c)


@router.put("/{cid}")
def edit(cid: int, body: CardBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    c = _mine(db, user, cid); _lecture_ok(db, user, body.lecture_id)
    c.front, c.back, c.lecture_id = body.front.strip(), body.back.strip(), body.lecture_id
    return _view(c)


@router.delete("/{cid}", status_code=204)
def delete(cid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    db.delete(_mine(db, user, cid))


@router.post("/{cid}/review")
def review(cid: int, body: ReviewBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    c = _mine(db, user, cid)
    journey.reach(db, user.id, "cards")
    now = datetime.now(timezone.utc)
    r = srs.review(dict(ease=c.ease, interval_days=c.interval_days, reps=c.reps, due_at=c.due_at, fsrs_state=c.fsrs_state, fsrs_step=c.fsrs_step,
                        stability=c.stability, difficulty=c.difficulty, last_review_at=c.last_review_at), body.grade, now)
    c.ease, c.interval_days, c.reps, c.due_at = r["ease"], r["interval_days"], r["reps"], r["due_at"]
    c.fsrs_state, c.fsrs_step, c.stability, c.difficulty = r["fsrs_state"], r["fsrs_step"], r["stability"], r["difficulty"]
    c.last_review_at = now
    db.add(FlashcardReview(user_id=user.id, card_id=c.id, grade=body.grade))
    db.add(StudyEvent(user_id=user.id, kind="card", lecture_id=c.lecture_id, correct=body.grade >= 2, created_at=now))
    return _view(c)
