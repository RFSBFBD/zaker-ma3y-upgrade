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
    def __init__(self, message: str, code: str | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or message


# One message for "this number already has an account" and for any other rejected signup: the caller
# must not be able to use signup to find out which numbers are registered. The admin still sees the
# attempt (audit log) and the student is pointed at sign-in or at the admin's WhatsApp.
DUPLICATE_MESSAGE = ("مش قادرين نكمل التسجيل بالبيانات دي. لو الرقم ده ليك بالفعل، سجّل دخول بنفس كلمة السر، "
                     "أو كلّم الأدمن على واتساب.")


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
    # Every field problem is collected and reported together, so the form can show them all in one go instead of making
    # the student fix one thing, resubmit, and discover the next.
    errors: list[str] = []
    if not 2 <= len(name) <= 80:
        errors.append("الاسم مطلوب")
    phone = normalize_phone(i.phone)
    if not phone:
        errors.append("رقم التليفون مش صحيح (موبايل مصري)")
    if (p := password_problem(i.password, phone)):
        errors.append(p)
    f = FACULTIES.get(i.faculty_id)
    if not f:
        errors.append("اختار الكلية")
    other = (i.faculty_other or "").strip()[:80] or None
    if f and f.free_text_name and not other:
        errors.append("اكتب اسم الكلية")
    if i.level not in LEVELS:
        errors.append("اختار الفرقة")
    if i.stage not in STAGES:
        errors.append("اختار المرحلة")
    if errors:
        raise SignupError("\n".join(errors))
    # Hash before the duplicate check so a duplicate and a new number cost the same work: the signup answer
    # must not differ in status, body or timing, otherwise the endpoint is still an "is this number
    # registered?" oracle.
    pw_hash = hash_password(i.password)
    # The plain duplicate is caught here, before the insert: a full rollback in the race path below would also
    # wipe the rate-limit events this request already wrote, so the per-number cap would never count a repeat.
    if db.scalar(select(User).where(User.phone == phone)) is not None:
        raise SignupError(DUPLICATE_MESSAGE, code="phone_taken")
    tomb = db.scalar(select(User).where(User.phone == tombstone_key(phone), User.role == "deleted"))
    user = User(name=name, phone=phone, password_hash=pw_hash, faculty_id=i.faculty_id,
                faculty_other=other if f.free_text_name else None, level=i.level, stage=i.stage)
    if tomb:  # a deleted account for this number existed: its trial/subscription state carries over, never resets
        user.status, user.trial_started_at, user.active_until = tomb.status, tomb.trial_started_at, tomb.active_until
        db.delete(tomb)
        db.flush()
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise SignupError(DUPLICATE_MESSAGE, code="phone_taken")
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
    if not user or user.deleted_at is not None:   # a deleted account keeps no live session
        return None
    return (user, row)


def destroy_session(db: Session, token: str) -> None:
    row = db.get(SessionRow, sha256(token))
    if row:
        db.delete(row)
        db.flush()


def tombstone_key(phone: str) -> str:
    # Keyed (HMAC) so the small phone-number space cannot be brute-forced from a database leak alone.
    import hmac, hashlib
    from ..core.config import get_settings
    key = get_settings().tombstone_secret.encode()
    return "d:" + hmac.new(key, phone.encode(), hashlib.sha256).hexdigest()[:16]


def update_profile(db: Session, user: User, name: str, faculty_id: str, faculty_other: str | None, level: int, stage: str) -> None:
    """Same validation as signup. The phone number (the account identity) cannot be changed here."""
    name = name.strip()
    if not 2 <= len(name) <= 80:
        raise SignupError("الاسم مطلوب")
    f = FACULTIES.get(faculty_id)
    if not f:
        raise SignupError("اختار الكلية")
    other = (faculty_other or "").strip()[:80] or None
    if f.free_text_name and not other:
        raise SignupError("اكتب اسم الكلية")
    if level not in LEVELS:
        raise SignupError("اختار الفرقة")
    if stage not in STAGES:
        raise SignupError("اختار المرحلة")
    if faculty_id != user.faculty_id:
        user.my_subjects = None   # the followed subjects belonged to the old faculty's library
    user.name, user.faculty_id, user.faculty_other, user.level, user.stage = name, faculty_id, other if f.free_text_name else None, level, stage
    db.flush()


def change_password(db: Session, user: User, current_password: str, new_password: str, keep_token: str | None) -> None:
    """Requires proof of the current password. All other sessions are ended."""
    if not verify_password(current_password, user.password_hash):
        raise SignupError("current_password_wrong")
    if (p := password_problem(new_password)):
        raise SignupError(p)
    user.password_hash = hash_password(new_password)
    keep = sha256(keep_token) if keep_token else None
    for row in db.scalars(select(SessionRow).where(SessionRow.user_id == user.id)):
        if row.token_hash != keep:
            db.delete(row)
    db.flush()


RESET_TTL_MIN = 30


def active_reset(db: Session, user: User, purpose: str = "reset"):
    from ..models import PasswordReset
    return db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.purpose == purpose, PasswordReset.used_at.is_(None),
                                                 PasswordReset.expires_at > datetime.now(timezone.utc)))


def _code_hash(user: User, code: str, purpose: str) -> str:
    return sha256(f"{user.id}:{code}") if purpose == "reset" else sha256(f"{purpose}:{user.id}:{code}")


def issue_reset_code(db: Session, user: User, purpose: str = "reset") -> str:
    """Admin-assisted recovery: an 8-digit single-use code valid for 30 minutes. A new one cannot be issued while the
    previous one is still valid; it is freed when the code is used or expires."""
    import secrets
    from datetime import timedelta
    from ..models import PasswordReset
    now_ = datetime.now(timezone.utc)
    if active_reset(db, user, purpose):
        raise SignupError("reset_code_active" if purpose == "reset" else "verify_code_active")
    code = f"{secrets.randbelow(10**8):08d}"
    db.add(PasswordReset(user_id=user.id, purpose=purpose, code_hash=_code_hash(user, code, purpose), expires_at=now_ + timedelta(minutes=RESET_TTL_MIN)))
    db.flush()
    return code


def _finish_verification(db: Session, user: User) -> None:
    user.phone_pending = False
    user.trial_started_at = datetime.now(timezone.utc)   # the free trial starts when the phone is confirmed, not at signup
    for r in db.scalars(select(PasswordReset_()).where(PasswordReset_().user_id == user.id, PasswordReset_().purpose == "verify", PasswordReset_().used_at.is_(None))):
        r.used_at = datetime.now(timezone.utc)
    db.flush()


def PasswordReset_():
    from ..models import PasswordReset
    return PasswordReset


def verify_phone(db: Session, user: User, code: str) -> None:
    """The student types the code the admin sent him over WhatsApp. Same error for wrong, used and expired."""
    from ..models import PasswordReset
    if not user.phone_pending:
        raise SignupError("not_pending")
    row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.purpose == "verify", PasswordReset.used_at.is_(None),
                                                PasswordReset.expires_at > datetime.now(timezone.utc),
                                                PasswordReset.code_hash == _code_hash(user, (code or "").strip(), "verify")))
    if not row:
        raise SignupError("verify_code_invalid")
    _finish_verification(db, user)


def allow_phone(db: Session, user: User) -> None:
    """Admin pressed Allow: no code needed."""
    if not user.phone_pending:
        raise SignupError("not_pending")
    _finish_verification(db, user)


def reset_password(db: Session, phone_raw: str, code: str, new_password: str) -> User:
    """Same error for a wrong phone, wrong code, used code and expired code, so nothing about accounts leaks."""
    from ..models import PasswordReset
    phone = normalize_phone(phone_raw)
    user = db.scalar(select(User).where(User.phone == phone)) if phone else None
    now_ = datetime.now(timezone.utc)
    row = None
    if user and user.deleted_at is None:
        row = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id, PasswordReset.purpose == "reset", PasswordReset.used_at.is_(None), PasswordReset.expires_at > now_,
                                                      PasswordReset.code_hash == sha256(f"{user.id}:{(code or '').strip()}")))
    if not user or not row or user.deleted_at is not None:
        raise SignupError("reset_code_invalid")
    if (p := password_problem(new_password)):
        raise SignupError(p)
    row.used_at = now_
    user.password_hash = hash_password(new_password)
    for s_ in db.scalars(select(SessionRow).where(SessionRow.user_id == user.id)):
        db.delete(s_)
    db.flush()
    return user


DELETED_RETENTION_DAYS = 15


def delete_account(db: Session, user: User) -> None:
    """The student's delete request. Nothing is erased yet: the account is disabled (no login, sessions ended) and kept
    for DELETED_RETENTION_DAYS so an admin can restore it. After that purge_expired_deleted erases it for good."""
    from ..models import AuditLog
    user.deleted_at = datetime.now(timezone.utc)
    for row in list(db.scalars(select(SessionRow).where(SessionRow.user_id == user.id))):
        db.delete(row)
    db.add(AuditLog(actor_id=user.id, action="account_delete_requested", detail={"retention_days": DELETED_RETENTION_DAYS}))
    db.flush()


def delete_account_by_admin(db: Session, user: User, admin_id: int) -> None:
    """An admin removing an account from the panel (an orphan test account, a duplicate). Same grace period as the
    student's own delete — disabled now, restorable for DELETED_RETENTION_DAYS, erased after that — so an admin cannot
    destroy data with one click by accident, and the audit line names the admin who did it."""
    from ..models import AuditLog
    if user.deleted_at is not None:
        raise SignupError("already_deleted")
    user.deleted_at = datetime.now(timezone.utc)
    for row in list(db.scalars(select(SessionRow).where(SessionRow.user_id == user.id))):
        db.delete(row)
    db.add(AuditLog(actor_id=admin_id, action="account_deleted_by_admin",
                    detail={"user_id": user.id, "retention_days": DELETED_RETENTION_DAYS}))
    db.flush()


def restore_account(db: Session, user: User, admin_id: int) -> None:
    from ..models import AuditLog
    if user.deleted_at is None or user.role == "deleted":
        raise SignupError("not_restorable")
    user.deleted_at = None
    db.add(AuditLog(actor_id=admin_id, action="account_restored", detail={"user_id": user.id}))
    db.flush()


def purge_expired_deleted(db: Session, now: datetime | None = None) -> int:
    """Erases accounts whose grace period is over. Returns how many were erased."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=DELETED_RETENTION_DAYS)
    n = 0
    for u in list(db.scalars(select(User).where(User.deleted_at.is_not(None), User.deleted_at <= cutoff, User.role != "deleted"))):
        purge_account(db, u)
        n += 1
    return n


def purge_account(db: Session, user: User) -> None:
    """Erases the student's content and personal data. What stays: an anonymous tombstone row keyed by a
    hash of the phone number holding only the trial/subscription dates, so deleting and re-registering cannot
    restart a trial. (A hash of an 11-digit number is pseudonymous, not anonymous; the UI says so.)"""
    from ..lectures import storage
    from ..models import AuditLog, Lecture, Subject, Upload, AiCache, AgentRun, Mastery, QuizItem, ChatMessage, ChatThread, Note, ExamRef, Flashcard, FlashcardReview, QuotaRequest, StudyEvent, StudyTask, SubjectExam
    for lec in list(db.scalars(select(Lecture).where(Lecture.user_id == user.id))):
        storage.delete_lecture(db, user, lec.id)
    for up in list(db.scalars(select(Upload).where(Upload.user_id == user.id))):
        storage.delete_original(db, up, "expired")
        db.delete(up)
    for model in (StudyTask, SubjectExam, StudyEvent, Flashcard, FlashcardReview, QuotaRequest, Note, ExamRef, Subject, AgentRun, Mastery, QuizItem, ChatMessage, ChatThread, SessionRow):  # Note images cascade
        for row in list(db.scalars(select(model).where(model.user_id == user.id))):
            db.delete(row)
    db.add(AuditLog(actor_id=user.id, action="account_deleted", detail={}))
    user.phone, user.name, user.role = tombstone_key(user.phone), "[محذوف]", "deleted"
    user.password_hash = hash_password(new_token())
    user.faculty_other, user.quota_bytes, user.my_subjects, user.ai_limits = None, None, None, None
    user.signup_ip_hash = None
    db.flush()
