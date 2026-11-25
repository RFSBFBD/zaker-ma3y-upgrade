from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.security import hash_password, verify_password, normalize_phone, password_problem, new_token, sha256
from ..faculties.registry import FACULTIES, LEVELS, STAGES
from ..models import SessionRow, User

SESSION_DAYS = 14


class SignupError(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


@dataclass
class SignupInput:
    name: str
    phone: str
    password: str
    faculty_id: str
    faculty_other: str | None
    level: int
    stage: str


def signup(db: Session, i: SignupInput) -> User:
    name = i.name.strip()
    if not 2 <= len(name) <= 80:
        raise SignupError("الاسم مطلوب")
    phone = normalize_phone(i.phone)
    if not phone:
        raise SignupError("رقم التليفون مش صحيح (موبايل مصري)")
    if (p := password_problem(i.password)):
        raise SignupError(p)
    f = FACULTIES.get(i.faculty_id)
    if not f:
        raise SignupError("اختار الكلية")
    other = (i.faculty_other or "").strip()[:80] or None
    if f.free_text_name and not other:
        raise SignupError("اكتب اسم الكلية")
    if i.level not in LEVELS:
        raise SignupError("اختار الفرقة")
    if i.stage not in STAGES:
        raise SignupError("اختار المرحلة")
    user = User(name=name, phone=phone, password_hash=hash_password(i.password), faculty_id=i.faculty_id,
                faculty_other=other if f.free_text_name else None, level=i.level, stage=i.stage)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise SignupError("الرقم ده مسجل قبل كده")
    return user


def authenticate(db: Session, phone_raw: str, password: str) -> User | None:
    phone = normalize_phone(phone_raw)
    user = db.scalar(select(User).where(User.phone == phone)) if phone else None
    ok = verify_password(password, user.password_hash if user else None)
    return user if (user and ok) else None


@dataclass
class NewSession:
    token: str
    csrf: str


def create_session(db: Session, user: User) -> NewSession:
    token, csrf = new_token(), new_token()
    db.add(SessionRow(token_hash=sha256(token), user_id=user.id, csrf=csrf,
                      expires_at=datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)))
    db.flush()
    return NewSession(token, csrf)


def resolve_session(db: Session, token: str | None) -> tuple[User, SessionRow] | None:
    if not token:
        return None
    row = db.get(SessionRow, sha256(token))
    if not row or row.expires_at < datetime.now(timezone.utc):
        return None
    user = db.get(User, row.user_id)
    return (user, row) if user else None


def destroy_session(db: Session, token: str) -> None:
    row = db.get(SessionRow, sha256(token))
    if row:
        db.delete(row)
        db.flush()
