"""Account-level abuse accounting.

Every rejected authenticated request is one strike against the account that made it, and only that account.
Enough strikes inside the window lock that one account: the write is a single row (users.status) for a single
id, so an abusive account can never take other students down with it. Admins are never locked by this path,
an account that is already locked is left alone, and the lock is reversible by the admin in one click.
"""
from __future__ import annotations
from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import AuditLog, User
from .security import rate_limit
from .settings_store import get_setting

STRIKE_LIMIT = 5              # rejected requests tolerated inside the window before the account is locked
STRIKE_WINDOW_SEC = 3600
LOCK_MESSAGE = "الحساب اتقفل مؤقتًا بسبب محاولات متكررة. كلم الإدارة على واتساب {number} عشان يتفتح."
LOCK_MESSAGE_NO_NUMBER = "الحساب اتقفل مؤقتًا بسبب محاولات متكررة. كلم الإدارة على واتساب عشان يتفتح."


def locked_message(db: Session) -> str:
    """What the student sees: the reason and the number to reach, so the lock is never a dead end."""
    number = (get_setting(db, "whatsapp_number") or "").strip()
    return LOCK_MESSAGE.format(number=number) if number else LOCK_MESSAGE_NO_NUMBER


def strike(db: Session, user_id: int, action: str) -> bool:
    """Record one strike for exactly this account. True when this strike locked it."""
    if rate_limit(db, f"strike:{user_id}", STRIKE_LIMIT, STRIKE_WINDOW_SEC):
        return False
    user = db.get(User, user_id)
    if user is None or user.role in ("admin", "deleted") or user.status == "locked":
        return False
    user.status = "locked"
    db.add(AuditLog(actor_id=None, action="account_auto_locked",
                    detail={"user_id": user_id, "strikes": STRIKE_LIMIT, "window_sec": STRIKE_WINDOW_SEC,
                            "last_action": action}))
    db.flush()
    return True


def limit_or_429(db: Session, user: User, action: str, max_events: int, window_sec: int) -> None:
    """The account-keyed limit for one authenticated action.

    The key is the account id, not the address: a whole class behind one NAT, or one phone on a shared
    connection, still gets its own budget. Going over is a strike as well as a refusal, so the account that
    keeps hammering after being told to stop is the account that gets locked, and only that one.
    """
    if user.status == "locked":                    # a locked account hears the reason on every try, not just once
        raise HTTPException(422, {"code": "locked", "message": locked_message(db)})
    if rate_limit(db, f"{action}:{user.id}", max_events, window_sec):
        return
    locked = strike(db, user.id, action)
    db.commit()                                   # keep the strike and the lock even though we raise
    if locked:
        raise HTTPException(422, {"code": "locked", "message": locked_message(db)})
    raise HTTPException(429, "rate_limited")
