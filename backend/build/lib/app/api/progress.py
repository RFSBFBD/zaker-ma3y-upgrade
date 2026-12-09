from __future__ import annotations
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..learning import stats
from ..models import User
from .deps import current_user, get_db

router = APIRouter(prefix="/api/progress")


@router.get("/overview")
def overview(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Study streak, per-subject readiness with strong/weak concepts, and due cards. Only the caller's own data."""
    return stats.overview(db, user.id)


@router.get("/history")
def history(days: int = Query(30, ge=1, le=120), db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    """Per-day counts for the last N days (newest first): questions/concepts answered, correct, cards reviewed."""
    return stats.history(db, user.id, days)
