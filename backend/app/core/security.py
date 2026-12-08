from __future__ import annotations
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..models import RateEvent

_ph = PasswordHasher()  # argon2id with library defaults


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


_DUMMY = _ph.hash("not-a-real-password")


def verify_password(pw: str, stored: str | None) -> bool:
    """Always performs one verification so response time does not reveal whether a phone exists."""
    try:
        return _ph.verify(stored or _DUMMY, pw) and stored is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalize_phone(raw: str) -> str | None:
    p = re.sub(r"[\s\-()]", "", raw).translate(_AR_DIGITS)
    if p.startswith("+20"):
        p = "0" + p[3:]
    elif p.startswith("0020"):
        p = "0" + p[4:]
    elif p.startswith("20") and len(p) == 12:
        p = "0" + p[2:]
    return p if re.fullmatch(r"01[0125]\d{8}", p) else None


def password_problem(pw: str, phone: str | None = None) -> str | None:
    if len(pw) < 8:
        return "كلمة السر لازم تكون 8 حروف على الأقل"
    if len(pw) > 128:
        return "كلمة السر طويلة جدًا"
    # The three passwords an attacker tries first on an Egyptian student platform: the number itself,
    # a run of digits, and one character repeated. Length alone lets all three through.
    if phone and pw.strip() == phone:
        return "متستخدمش رقم تليفونك ككلمة سر"
    if pw.isdigit():
        return "كلمة السر ما تكونش أرقام بس"
    if len(set(pw)) < 4:
        return "كلمة السر سهلة جدًا، غيّرها"
    return None


def rate_limit(db: Session, key: str, max_events: int, window_sec: int) -> bool:
    """Sliding window in Postgres. Returns False when the key is over the limit."""
    since = datetime.now(timezone.utc) - timedelta(seconds=window_sec)
    # Only expire THIS key's old events (a shorter-window caller must not erase events that a longer-window
    # limiter such as login still needs), plus a coarse prune of anything older than the longest window.
    db.execute(delete(RateEvent).where(RateEvent.key == key, RateEvent.ts < since))
    db.execute(delete(RateEvent).where(RateEvent.ts < datetime.now(timezone.utc) - timedelta(hours=2)))
    count = db.scalar(select(func.count()).select_from(RateEvent).where(RateEvent.key == key, RateEvent.ts >= since)) or 0
    if count >= max_events:
        return False
    db.add(RateEvent(key=key))
    db.flush()
    return True
