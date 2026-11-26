from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AuditLog, QuotaRequest, User
from .deps import admin_user, current_user, get_db

router = APIRouter(prefix="/api")


class ReqBody(BaseModel):
    note: str = Field(default="", max_length=300)


@router.get("/quota-request")
def mine(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    r = db.scalar(select(QuotaRequest).where(QuotaRequest.user_id == user.id).order_by(QuotaRequest.id.desc()))
    return {"status": r.status if r else None}


@router.post("/quota-request", status_code=201)
def ask(body: ReqBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if db.scalar(select(QuotaRequest.id).where(QuotaRequest.user_id == user.id, QuotaRequest.status == "pending")):
        raise HTTPException(409, "already_pending")        # one open request per student
    db.add(QuotaRequest(user_id=user.id, note=body.note.strip()))
    return {"status": "pending"}


@router.get("/admin/quota-requests")
def listing(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    rows = db.execute(select(QuotaRequest, User).join(User, User.id == QuotaRequest.user_id)
                      .where(QuotaRequest.status == "pending").order_by(QuotaRequest.id)).all()
    return [{"id": r.id, "user_id": u.id, "name": u.name, "phone": u.phone, "note": r.note, "at": r.created_at.isoformat()} for r, u in rows]


@router.post("/admin/quota-requests/{rid}/{action}")
def resolve(rid: int, action: str, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    r = db.get(QuotaRequest, rid)
    if not r or action not in ("done", "dismissed") or r.status != "pending":
        raise HTTPException(404, "not_found")
    r.status = action   # "done" means the admin has already set the quota on the student row
    db.add(AuditLog(actor_id=admin.id, action="quota_request_" + action, detail={"request_id": rid, "user_id": r.user_id}))
    return {"ok": True}
