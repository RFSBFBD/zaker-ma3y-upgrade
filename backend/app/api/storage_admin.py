"""What the storage backends hold and how much room is left. Admin only, read-only.

This is the answer to "is a store about to fill up, and which store is holding what": per backend objects, bytes, its
configured limit, the room left, whether it answers, and the 85% alert list. A move is a command
(`python -m app.storage_move`), not an HTTP action, so nothing here changes state.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..assets import registry
from ..models import User
from .deps import admin_user, get_db

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/storage")
def storage_report(db: Session = Depends(get_db), _: User = Depends(admin_user)) -> dict:
    return registry.report(db)
