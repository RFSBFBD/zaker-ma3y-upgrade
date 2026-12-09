"""Access state machine: trial -> locked -> active. All time decisions take an explicit `now`."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.settings_store import get_num
from ..models import Subject, User


@dataclass(frozen=True)
class Access:
    state: str  # trial | active | locked | admin
    days_left: int | None = None
    reason: str | None = None


def get_access(db: Session, user: User, now: datetime | None = None) -> Access:
    now = now or datetime.now(timezone.utc)
    if user.role == "admin":
        return Access("admin")
    if user.role == "deleted":
        return Access("locked", reason="deleted")
    if user.phone_pending:
        return Access("locked", reason="phone_unverified")
    if user.status == "locked":
        # An automatic lock says so: the student is told about the repeated attempts, not about an admin decision.
        return Access("locked", reason="abuse" if user.locked_reason == "abuse" else "admin")
    if user.status == "active":
        if user.active_until and user.active_until < now:
            return Access("locked", reason="subscription_ended")
        return Access("active")
    end = user.trial_started_at + timedelta(days=get_num(db, "trial_days"))
    if now >= end:
        return Access("locked", reason="trial_ended")
    return Access("trial", days_left=max(0, -(-int((end - now).total_seconds()) // 86400)))


def can_add_subject(db: Session, user: User, now: datetime | None = None) -> bool:
    access = get_access(db, user, now)
    if access.state == "locked":
        return False
    if access.state != "trial":
        return True
    count = db.scalar(select(func.count()).select_from(Subject).where(Subject.user_id == user.id)) or 0
    return count < get_num(db, "trial_max_subjects")


def activate(db: Session, user: User, days: int, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    user.status = "active"
    user.locked_reason = None                       # opening the account clears the reason with it
    user.active_until = now + timedelta(days=days)
    db.flush()


def lock(db: Session, user: User, reason: str = "admin") -> None:
    """Close the account. ``reason`` is what the student is told: "abuse" for the lock the strike rule writes,
    "admin" for a person's decision. Only the abuse lock is the temporary one the contact number can undo."""
    user.status = "locked"
    user.locked_reason = "abuse" if reason == "abuse" else "admin"
    db.flush()
