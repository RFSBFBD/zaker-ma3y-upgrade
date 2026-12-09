from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..access import service as access
from ..identity import service as ident_service
from ..core.config import DEFAULT_SETTINGS, get_settings
from ..core.setting_types import SettingValueError, validate_setting
from ..core.settings_store import all_settings, set_setting
from ..jobs.queue import enqueue
from ..lectures import storage
from ..models import AgentRun, AgentStep, AuditLog, LedgerEntry, Lecture, User
from ..orchestration import registry
from ..orchestration.budget import day_start
from ..orchestration.provider import get_provider
from .deps import admin_user, get_db

router = APIRouter(prefix="/api/admin")


class SettingsBody(BaseModel):
    values: dict[str, str]


class DaysBody(BaseModel):
    days: int


class QuotaBody(BaseModel):
    mb: int | None


def _audit(db: Session, admin: User, action: str, detail: dict) -> None:
    db.add(AuditLog(actor_id=admin.id, action=action, detail=detail))


@router.get("/overview")
def overview(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    today = day_start(datetime.now(timezone.utc))       # the same day boundary the student caps use
    spent = db.scalar(select(func.coalesce(func.sum(LedgerEntry.cost_usd), 0)).where(LedgerEntry.created_at >= today, LedgerEntry.status != "released")) or 0
    p = registry.resolve(db, "qa", get_provider)
    s = get_settings()
    rejected = list(db.scalars(select(AuditLog).where(AuditLog.action == "ai_cap_rejected", AuditLog.created_at >= today)))
    auto_locked = list(db.scalars(select(AuditLog).where(AuditLog.action == "account_auto_locked", AuditLog.created_at >= today)))
    by_reason: dict[str, int] = {}
    for row in rejected:
        r = str((row.detail or {}).get("reason") or "other")
        by_reason[r] = by_reason.get(r, 0) + 1
    return {
        "spent_today_usd": round(float(spent), 4),
        "ai": {"connected": p is not None, "model": p.model if p else None, "tier": s.ai_tier,
               "privacy_note": "الطبقة المجانية ممكن جوجل تستخدم المحتوى لتحسين منتجاتها. متستخدمش بيانات طلبة حقيقية عليها." if p and s.ai_tier == "free" else None},
        "users": db.scalar(select(func.count()).select_from(User)) or 0,
        "ai_cap_rejections_today": {"total": len(rejected), "by_reason": by_reason},
        # Accounts the abuse rule locked by itself today. One id per row: a lock never touches more than one account.
        "auto_locks_today": {"total": len(auto_locked),
                             "user_ids": [int((r.detail or {}).get("user_id") or 0) for r in auto_locked]},
        "settings": all_settings(db),
        "setting_defaults": DEFAULT_SETTINGS,
    }


@router.put("/settings")
def update_settings(body: SettingsBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    for k, v in body.values.items():
        # Each setting is checked against its own type: numbers as numbers, "0"/"1" flags as flags, and the
        # text and list settings (the WhatsApp number, the OpenRouter model order) as the text they are.
        try:
            clean = validate_setting(k, v)
        except SettingValueError as e:
            raise HTTPException(422, e.code)
        set_setting(db, k, clean)
    _audit(db, admin, "settings_changed", {"keys": list(body.values)})
    return all_settings(db)


@router.get("/users")
def users(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    out = []
    if ident_service.purge_expired_deleted(db):
        db.commit()
    rows = list(db.scalars(select(User).where(User.role != "deleted").order_by(User.id.desc()).limit(200)))
    net: dict[str, int] = {}
    for u in rows:
        if u.signup_ip_hash:
            net[u.signup_ip_hash] = net.get(u.signup_ip_hash, 0) + 1
    for u in rows:
        a = access.get_access(db, u)
        out.append({"id": u.id, "name": u.name, "phone": u.phone, "faculty_id": u.faculty_id, "level": u.level, "role": u.role,
                    "access": a.state, "days_left": a.days_left, "reason": a.reason, "ai_limits": u.ai_limits,
                    "reset_active_until": (lambda r: r.expires_at.isoformat() if r else None)(ident_service.active_reset(db, u)),
                    "phone_pending": u.phone_pending,
                    "verify_active_until": (lambda r: r.expires_at.isoformat() if r else None)(ident_service.active_reset(db, u, "verify")) if u.phone_pending else None,
                    "deleted_at": u.deleted_at.isoformat() if u.deleted_at else None,
                    "purge_at": (u.deleted_at + timedelta(days=ident_service.DELETED_RETENTION_DAYS)).isoformat() if u.deleted_at else None,
                    "same_network_signups": net.get(u.signup_ip_hash, 0) if u.signup_ip_hash else 0,
                    "quota_bytes": storage.quota_bytes(db, u), **storage.usage(db, u.id)})
    return out


def _user(db: Session, uid: int) -> User:
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "not_found")
    return u


@router.post("/users/{uid}/activate")
def activate(uid: int, body: DaysBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    if not 1 <= body.days <= 400:
        raise HTTPException(422, "days")
    access.activate(db, _user(db, uid), body.days)
    _audit(db, admin, "user_activated", {"user_id": uid, "days": body.days})
    return {"ok": True}


@router.post("/users/{uid}/restore")
def restore(uid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Brings back an account its owner deleted, while it is still inside the 15-day grace period."""
    u = _user(db, uid)
    try:
        ident_service.restore_account(db, u, admin.id)
    except ident_service.SignupError as e:
        raise HTTPException(409, e.message)
    db.commit()
    return {"ok": True}


@router.post("/users/{uid}/delete")
def delete_user(uid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Remove an account from the panel. Soft, exactly like the student's own delete: disabled now, restorable inside the
    15-day grace period, erased after it. An admin cannot delete their own row — that locks the panel for everybody — and
    the audit line records who deleted whom."""
    if uid == admin.id:
        raise HTTPException(422, {"code": "self_delete", "message": "مينفعش تمسح حسابك انت. اطلب من أدمن تاني."})
    u = _user(db, uid)
    try:
        ident_service.delete_account_by_admin(db, u, admin.id)
    except ident_service.SignupError as e:
        raise HTTPException(409, {"code": e.message, "message": "الحساب ده متمسوح خلاص. استرجع الحساب من نفس السطر لو محتاج ترجّعه."})
    db.commit()
    return {"ok": True, "id": uid}


@router.post("/users/{uid}/phone-allow")
def phone_allow(uid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    u = _user(db, uid)
    try:
        ident_service.allow_phone(db, u)
    except ident_service.SignupError as e:
        raise HTTPException(409, e.message)
    _audit(db, admin, "phone_allowed", {"user_id": uid})
    db.commit()
    return {"ok": True}


@router.post("/users/{uid}/verify-code")
def verify_code(uid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """The admin sends this code by hand (WhatsApp) to the owner of the phone number. Shown once; only a hash is stored."""
    u = _user(db, uid)
    if not u.phone_pending or u.deleted_at is not None:
        raise HTTPException(409, "not_pending")
    try:
        code = ident_service.issue_reset_code(db, u, "verify")
    except ident_service.SignupError as e:
        raise HTTPException(409, e.message)
    _audit(db, admin, "verify_code_issued", {"user_id": uid})
    db.commit()
    return {"code": code, "expires_in_min": ident_service.RESET_TTL_MIN}


@router.post("/users/{uid}/reset-code")
def reset_code(uid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Admin-assisted password recovery. The code is shown once to the admin, who passes it to the student."""
    from ..identity import service as ident
    u = _user(db, uid)
    if u.deleted_at is not None:
        raise HTTPException(409, "account_deleted")
    try:
        code = ident.issue_reset_code(db, u)
    except ident.SignupError as e:
        raise HTTPException(409, e.message)
    _audit(db, admin, "reset_code_issued", {"user_id": uid})
    db.commit()
    return {"code": code, "expires_in_min": ident.RESET_TTL_MIN}


@router.post("/users/{uid}/lock")
def lock(uid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    access.lock(db, _user(db, uid))
    _audit(db, admin, "user_locked", {"user_id": uid})
    return {"ok": True}


@router.post("/users/{uid}/quota")
def quota(uid: int, body: QuotaBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    u = _user(db, uid)
    if body.mb is not None and not 1 <= body.mb <= 5000:
        raise HTTPException(422, "mb")
    u.quota_bytes = None if body.mb is None else body.mb * storage.MB
    _audit(db, admin, "quota_changed", {"user_id": uid, "mb": body.mb})
    return {"ok": True}


@router.get("/runs")
def runs(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    return [{"id": r.id, "goal": r.goal, "user_id": r.user_id, "lecture_id": r.lecture_id, "status": r.status, "error": r.error,
             "llm_calls": r.llm_calls, "cost_usd": round(r.cost_usd, 6), "approved": bool(r.state.get("approved")), "created_at": r.created_at.isoformat()}
            for r in db.scalars(select(AgentRun).order_by(AgentRun.id.desc()).limit(100))]


@router.get("/runs/{rid}")
def run_trace(rid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    r = db.get(AgentRun, rid)
    if not r:
        raise HTTPException(404, "not_found")
    steps = db.scalars(select(AgentStep).where(AgentStep.run_id == rid).order_by(AgentStep.idx))
    # Trace shows tool, status, cost and timing. Content payloads (lecture text, answers) are NOT exposed to admins.
    return {"id": r.id, "status": r.status, "error": r.error, "steps": [
        {"idx": s.idx, "tool": s.tool, "status": s.status, "cost_usd": round(s.cost_usd, 6), "duration_ms": s.duration_ms, "error": s.error,
         "skipped": s.output.get("_skip")} for s in steps]}


@router.post("/runs/{rid}/approve")
def approve(rid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    r = db.get(AgentRun, rid)
    if not r or r.status != "awaiting_approval" or not r.lecture_id:
        raise HTTPException(409, "not_awaiting_approval")
    r.state = {**r.state, "approved": True}
    enqueue(db, "study_pack", {"lecture_id": r.lecture_id}, f"pack:{r.lecture_id}:approved:{rid}")
    _audit(db, admin, "run_approved", {"run_id": rid})
    return {"ok": True}
