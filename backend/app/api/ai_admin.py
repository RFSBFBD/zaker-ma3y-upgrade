from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Integer, select, update
from sqlalchemy.orm import Session

from ..core import secrets
from ..models import AiProviderRow, AiRoute, AuditLog, User
from .deps import admin_user, get_db

router = APIRouter(prefix="/api/admin/ai")
TASKS = ("summary", "explain", "qa", "quiz", "flashcards", "concept_map", "video", "admin")


class ProviderBody(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    kind: Literal["gemini", "cloudflare", "openai_compat"]
    base_url: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=100)
    account_id: str = Field(default="", max_length=80)
    api_key: str = Field(default="", max_length=400)       # write-only: empty on edit keeps the stored key
    enabled: bool = True


class RoleBody(BaseModel):
    role: Literal["primary", "fallback", "none"]


class RouteBody(BaseModel):
    provider_id: int | None = None
    model: str = Field(default="", max_length=100)


def _view(p: AiProviderRow) -> dict:
    return {"id": p.id, "name": p.name, "kind": p.kind, "base_url": p.base_url, "model": p.model, "account_id": p.account_id,
            "enabled": p.enabled, "role": p.role, "key": ("••••" + p.key_last4) if p.key_enc else ""}   # the key itself is never returned


def _audit(db: Session, admin: User, action: str, detail: dict) -> None:
    db.add(AuditLog(actor_id=admin.id, action=action, detail=detail))   # details never contain the key


def _check_url(u: str) -> None:
    if u and (urlparse(u).scheme != "https" or not urlparse(u).hostname):
        raise HTTPException(422, "base_url_must_be_https")


def _get(db: Session, pid: int) -> AiProviderRow:
    p = db.get(AiProviderRow, pid)
    if not p:
        raise HTTPException(404, "not_found")
    return p


@router.get("/providers")
def providers(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    rows = db.scalars(select(AiProviderRow).order_by(AiProviderRow.id)).all()
    routes = {r.task: {"provider_id": r.provider_id, "model": r.model} for r in db.scalars(select(AiRoute))}
    try:
        secrets._fernet(); can_store = True
    except secrets.SecretsUnavailable:
        can_store = False
    return {"providers": [_view(p) for p in rows], "routes": {t: routes.get(t, {"provider_id": None, "model": ""}) for t in TASKS}, "can_store_keys": can_store}


@router.post("/providers", status_code=201)
def add(body: ProviderBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    _check_url(body.base_url)
    if body.kind == "openai_compat" and not body.base_url:
        raise HTTPException(422, "base_url_required")
    if db.scalar(select(AiProviderRow.id).where(AiProviderRow.name == body.name)):
        raise HTTPException(409, "name_taken")
    p = AiProviderRow(name=body.name, kind=body.kind, base_url=body.base_url, model=body.model, account_id=body.account_id, enabled=body.enabled)
    if body.api_key:
        try:
            p.key_enc, p.key_last4, p.key_set_at = secrets.encrypt(body.api_key), body.api_key[-4:], datetime.now(timezone.utc)
        except secrets.SecretsUnavailable:
            raise HTTPException(503, "secret_key_not_configured")
    db.add(p); db.flush()
    _audit(db, admin, "ai_provider_added", {"id": p.id, "name": p.name, "kind": p.kind, "key_set": bool(p.key_enc)})
    return _view(p)


@router.put("/providers/{pid}")
def edit(pid: int, body: ProviderBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    p = _get(db, pid); _check_url(body.base_url)
    other = db.scalar(select(AiProviderRow.id).where(AiProviderRow.name == body.name, AiProviderRow.id != pid))
    if other:
        raise HTTPException(409, "name_taken")
    rotated = False
    if body.api_key:
        try:
            p.key_enc, p.key_last4, rotated, p.key_set_at = secrets.encrypt(body.api_key), body.api_key[-4:], True, datetime.now(timezone.utc)
        except secrets.SecretsUnavailable:
            raise HTTPException(503, "secret_key_not_configured")
    p.name, p.kind, p.base_url, p.model, p.account_id, p.enabled = body.name, body.kind, body.base_url, body.model, body.account_id, body.enabled
    if not p.enabled and p.role != "none":
        p.role = "none"
    _audit(db, admin, "ai_provider_edited", {"id": p.id, "key_rotated": rotated})
    return _view(p)


@router.delete("/providers/{pid}", status_code=204)
def delete(pid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> None:
    p = _get(db, pid)
    _audit(db, admin, "ai_provider_deleted", {"id": p.id, "name": p.name})
    db.delete(p)


@router.put("/providers/{pid}/role")
def set_role(pid: int, body: RoleBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    p = _get(db, pid)
    if body.role != "none" and not p.enabled:
        raise HTTPException(422, "provider_disabled")
    if body.role != "none":
        db.execute(update(AiProviderRow).where(AiProviderRow.role == body.role, AiProviderRow.id != pid).values(role="none"))   # one primary, one fallback
    p.role = body.role
    _audit(db, admin, "ai_provider_role", {"id": p.id, "role": body.role})
    return _view(p)


@router.put("/routes/{task}")
def set_route(task: str, body: RouteBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    if task not in TASKS:
        raise HTTPException(404, "unknown_task")
    if body.provider_id is not None:
        _get(db, body.provider_id)
    r = db.get(AiRoute, task) or AiRoute(task=task)
    r.provider_id, r.model = body.provider_id, body.model
    db.add(r)
    _audit(db, admin, "ai_route_set", {"task": task, "provider_id": body.provider_id, "model": body.model})
    return {"task": task, "provider_id": body.provider_id, "model": body.model}


@router.post("/providers/{pid}/test")
def test_connection(pid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Sends one fixed 'ping' prompt (no student content). The key is never part of the response."""
    from ..orchestration import registry
    from ..orchestration.provider import ProviderError, TransientProviderError
    p = _get(db, pid)
    ok, reason = False, ""
    try:
        r = registry.build(p).generate("Reply with the word OK.", "ping")
        ok = bool(r.text.strip())
    except registry.UnsupportedKind:
        reason = "adapter_not_built"
    except secrets.SecretsUnavailable:
        reason = "secret_key_not_configured"
    except (ProviderError, TransientProviderError) as e:
        reason = "provider_error"
    _audit(db, admin, "ai_provider_tested", {"id": p.id, "ok": ok, "reason": reason})
    return {"ok": ok, "reason": reason}


@router.get("/usage")
def usage(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Usage from the existing ledger: requests, tokens and cost per day/month, per service kind, per model and per student.
    Not recorded today: latency and error text (so they are not reported)."""
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import func
    from ..models import LedgerEntry as L
    now = datetime.now(timezone.utc)
    day, month = now.replace(hour=0, minute=0, second=0, microsecond=0), now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def tot(since):
        r = db.execute(select(func.count(), func.coalesce(func.sum(L.tokens_in), 0), func.coalesce(func.sum(L.tokens_out), 0), func.coalesce(func.sum(L.cost_usd), 0.0))
                       .where(L.created_at >= since, L.status == "done", L.cache_hit.is_(False))).one()
        failed = db.scalar(select(func.count()).where(L.created_at >= since, L.status == "released")) or 0
        return {"requests": r[0], "tokens_in": int(r[1]), "tokens_out": int(r[2]), "cost_usd": round(float(r[3]), 6), "released_or_failed": failed}

    def group(col):
        rows = db.execute(select(col, func.count(), func.coalesce(func.sum(L.tokens_in + L.tokens_out), 0), func.coalesce(func.sum(L.cost_usd), 0.0))
                          .where(L.created_at >= month, L.status == "done", L.cache_hit.is_(False)).group_by(col).order_by(func.count().desc()).limit(50)).all()
        return [{"key": r[0], "requests": r[1], "tokens": int(r[2]), "cost_usd": round(float(r[3]), 6)} for r in rows]
    from ..models import AiCallLog as C
    calls = db.execute(select(C.provider, func.count(), func.coalesce(func.avg(C.ms), 0), func.sum(func.cast(C.ok, Integer)))
                       .where(C.created_at >= month).group_by(C.provider)).all()
    errs = db.execute(select(C.error, func.count()).where(C.created_at >= month, C.ok.is_(False)).group_by(C.error).order_by(func.count().desc()).limit(10)).all()
    recent = db.execute(select(C.created_at, C.task, C.provider, C.model, C.ms, C.error).where(C.ok.is_(False)).order_by(C.id.desc()).limit(20)).all()
    latency = [{"provider": r[0], "calls": r[1], "avg_ms": int(r[2]), "ok": int(r[3] or 0)} for r in calls]
    from ..core.settings_store import get_num
    alerts = []
    if get_num(db, "daily_global_budget_usd") and tot(day)["cost_usd"] >= 0.8 * get_num(db, "daily_global_budget_usd"):
        alerts.append({"code": "daily_budget_80", "cost_usd": tot(day)["cost_usd"], "budget_usd": get_num(db, "daily_global_budget_usd")})
    for pr in db.scalars(select(AiProviderRow).where(AiProviderRow.key_enc != "")):
        age = (now - (pr.key_set_at or pr.created_at)).days
        if age >= 90:
            alerts.append({"code": "rotate_key", "provider": pr.name, "age_days": age})
    return {"alerts": alerts, "latency": latency, "errors": [{"error": e, "count": n} for e, n in errs],
            "recent_errors": [{"at": r[0].isoformat(), "task": r[1], "provider": r[2], "model": r[3], "ms": r[4], "error": r[5]} for r in recent],
            "today": tot(day), "month": tot(month), "by_service": group(L.kind), "by_model": group(L.model), "by_student": [{**r, "name": (db.get(User, r["key"]).name if r["key"] and db.get(User, r["key"]) else "")} for r in group(L.user_id)]}


class LimitsBody(BaseModel):
    requests: int | None = Field(default=None, ge=0, le=100000)
    tokens: int | None = Field(default=None, ge=0, le=100000000)
    blocked: bool = False


@router.put("/students/{uid}/limits")
def student_limits(uid: int, body: LimitsBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Per-student override of the AI daily limits (0 or empty = use the global default) or a full block of that student's AI."""
    u = db.get(User, uid)
    if not u or u.role != "student":
        raise HTTPException(404, "not_found")
    u.ai_limits = {k: v for k, v in {"requests": body.requests or None, "tokens": body.tokens or None, "blocked": body.blocked or None}.items() if v} or None
    _audit(db, admin, "ai_student_limits", {"user_id": uid, "limits": u.ai_limits})
    return {"user_id": uid, "limits": u.ai_limits}
