"""Problems the student hit: logged for the admin with the technical reason, shown to the student as a calm, friendly line."""
from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ErrorLog, Notification

# Codes that mean "our side or the AI service had a problem", not "the student did something wrong".
SYSTEM_CODES = {"provider_error", "ai_quota_exhausted", "bad_model_output", "ai_not_connected", "ocr_not_supported", "llm_call_limit", "duplicate_in_flight",
                "upload_failed", "network", "server_error", "server_busy"}
FRIENDLY = "الخدمة مشغولة شوية دلوقتي. جرّب كمان شوية، وإحنا بنتابع الموضوع وهنبلّغك أول ما يتحل."


def log_error(db: Session, user_id: int | None, source: str, code: str, detail: str = "", lecture_id: int | None = None) -> ErrorLog:
    """One open row per (student, source, code, lecture): a repeat only raises its counter. Never pass lecture or chat text as detail."""
    now = datetime.now(timezone.utc)
    row = db.scalar(select(ErrorLog).where(ErrorLog.user_id == user_id, ErrorLog.source == source, ErrorLog.code == code,
                                           ErrorLog.lecture_id == lecture_id, ErrorLog.status == "open"))
    if row:
        row.count += 1
        row.last_at = now
        row.detail = detail[:300] or row.detail
    else:
        row = ErrorLog(user_id=user_id, source=source[:30], code=code[:60], detail=detail[:300], lecture_id=lecture_id)
        db.add(row)
    db.flush()
    return row


def notify(db: Session, user_id: int, text: str, push: bool = True) -> None:
    db.add(Notification(user_id=user_id, text=text[:300]))
    db.flush()
    if push:
        from .push import push_user
        push_user(db, user_id, "نبراس", text)
