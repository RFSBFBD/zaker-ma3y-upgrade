"""Problems log (admin) and in-app notifications (student)."""
from __future__ import annotations
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.errorlog import FRIENDLY, SYSTEM_CODES, log_error, notify
from ..core.security import rate_limit
from ..models import ErrorLog, Notification, User
from .deps import admin_user, current_user, get_db

router = APIRouter(prefix="/api")

RESOLVED_TEXT = "اتحلت المشكلة اللي واجهتك. تقدر ترجع تجرّب دلوقتي."


class ClientError(BaseModel):
    source: str = Field("client", max_length=30)
    code: str = Field(max_length=60)
    detail: str = Field("", max_length=300)
    lecture_id: int | None = None


@router.post("/client-errors", status_code=204)
def client_error(body: ClientError, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    """The browser gave up after its automatic retries (network, upload, server). Only a short technical reason, no content."""
    if not rate_limit(db, f"clienterr:{user.id}", 30, 3600):
        db.commit()
        raise HTTPException(429, "rate_limited")
    code = body.code if body.code in SYSTEM_CODES else "client_error"
    log_error(db, user.id, "client" if body.source not in ("upload", "ai") else body.source, code, body.detail, body.lecture_id)
    db.commit()


@router.get("/notifications")
def notifications(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read.is_(False)).order_by(Notification.id.desc()).limit(20))
    return [{"id": n.id, "text": n.text, "created_at": n.created_at.isoformat()} for n in rows]


@router.post("/notifications/read", status_code=204)
def notifications_read(db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    for n in db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read.is_(False))):
        n.read = True
    db.commit()


@router.get("/admin/errors")
def errors(status: str = "open", db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    q = select(ErrorLog, User.name, User.phone).join(User, User.id == ErrorLog.user_id, isouter=True)
    if status in ("open", "resolved"):
        q = q.where(ErrorLog.status == status)
    out = []
    for e, name, phone in db.execute(q.order_by(ErrorLog.last_at.desc()).limit(200)):
        out.append({"id": e.id, "account": name or ("النظام (مزوّد AI)" if e.user_id is None else "(حساب محذوف)"), "phone": phone, "source": e.source, "code": e.code, "detail": e.detail,
                    "lecture_id": e.lecture_id, "count": e.count, "status": e.status, "last_at": e.last_at.isoformat(),
                    "resolved_at": e.resolved_at.isoformat() if e.resolved_at else None})
    return out


@router.post("/admin/errors/{error_id}/resolve")
def resolve(error_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    e = db.get(ErrorLog, error_id)
    if not e:
        raise HTTPException(404, "not_found")
    if e.status == "resolved":
        return {"ok": True, "already": True}
    e.status, e.resolved_at, e.resolved_by = "resolved", datetime.now(timezone.utc), admin.id
    if e.user_id:
        notify(db, e.user_id, RESOLVED_TEXT)
    db.commit()
    return {"ok": True}


class SubKeys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=200)
    auth: str = Field(min_length=4, max_length=100)


class SubBody(BaseModel):
    endpoint: str = Field(max_length=600)
    keys: SubKeys


@router.get("/push/key")
def push_key(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..core.push import ensure_keys
    k = ensure_keys(db)
    db.commit()
    return {"public_key": k}


@router.post("/push/subscribe")
def push_subscribe(body: SubBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..core.push import endpoint_allowed
    from ..models import PushSub
    if not endpoint_allowed(body.endpoint):
        raise HTTPException(422, "bad_push_endpoint")
    row = db.scalar(select(PushSub).where(PushSub.endpoint == body.endpoint))
    if row:
        row.user_id, row.p256dh, row.auth = user.id, body.keys.p256dh, body.keys.auth
    else:
        n = db.scalar(select(func.count()).select_from(PushSub).where(PushSub.user_id == user.id)) or 0
        if n >= 5:
            raise HTTPException(422, "too_many_devices")
        db.add(PushSub(user_id=user.id, endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth))
    db.commit()
    return {"ok": True}


@router.post("/push/unsubscribe")
def push_unsubscribe(body: dict, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..models import PushSub
    row = db.scalar(select(PushSub).where(PushSub.endpoint == str(body.get("endpoint", "")), PushSub.user_id == user.id))
    if row:
        db.delete(row); db.commit()
    return {"ok": True}
