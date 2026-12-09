from __future__ import annotations
import json
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import Integer, select, update
from sqlalchemy.orm import Session

from ..core import secrets
from ..core.settings_store import get_setting, set_setting
from ..models import AiProviderRow, AiRoute, AuditLog, User
from ..orchestration import tiers
from .deps import admin_user, get_db

router = APIRouter(prefix="/api/admin/ai")
TASKS = ("summary", "explain", "qa", "quiz", "flashcards", "concept_map", "video", "admin")


class ProviderBody(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    kind: Literal["gemini", "cloudflare", "openai_compat", "openrouter", "anthropic", "self_hosted"]
    base_url: str = Field(default="", max_length=200)
    model: str = Field(default="", max_length=100)
    account_id: str = Field(default="", max_length=80)
    api_key: str = Field(default="", max_length=400)       # write-only: empty on edit keeps the stored key
    enabled: bool = True
    priority: int = Field(default=100, ge=1, le=1000)      # among fallbacks: lower is tried first
    weight: int = Field(default=100, ge=1, le=1000)        # keys at the same priority split the traffic by this weight
    daily_requests: int = Field(default=0, ge=0, le=10000000)   # the provider's own daily limit as the admin knows it (0 = unknown): drives the early warning
    daily_tokens: int = Field(default=0, ge=0, le=10000000000)
    daily_usd: float = Field(default=0.0, ge=0)   # this row's own money ceiling for the day; 0 = no paid spending on it
    quality: float = Field(default=1.0, ge=0, le=1)  # measured on the five acceptance cases; 0 = never routed to
    trains_on_data: bool | None = None    # None = derive from the kind: a free tier we do not run is treated as training


class RoleBody(BaseModel):
    role: Literal["primary", "fallback", "none"]


class RouteBody(BaseModel):
    provider_id: int | None = None
    model: str = Field(default="", max_length=100)


def _view(p: AiProviderRow) -> dict:
    return {"id": p.id, "name": p.name, "kind": p.kind, "base_url": p.base_url, "model": p.model, "account_id": p.account_id,
            "enabled": p.enabled, "role": p.role, "priority": p.priority, "weight": p.weight, "daily_requests": p.daily_requests, "daily_tokens": p.daily_tokens,
            "quality": float(p.quality if p.quality is not None else 1.0),
            "daily_usd": float(p.daily_usd or 0.0),
            "trains_on_data": p.trains_on_data,
            "trains_on_data_effective": tiers.trains_on_data(p),
            "key": ("••••" + p.key_last4) if p.key_enc else ""}   # the key itself is never returned


def _audit(db: Session, admin: User, action: str, detail: dict) -> None:
    db.add(AuditLog(actor_id=admin.id, action=action, detail=detail))   # details never contain the key


def _check_url(u: str, kind: str = "") -> None:
    """A public endpoint must be https and must not resolve into a private network (that guard stops a provider row from
    being pointed at an internal service). The self-hosted kind exists precisely to call a model on our own network, so it
    is exempt from both rules and only needs a real http(s) URL."""
    if not u:
        return
    if kind == "self_hosted":
        uu = urlparse(u)
        if uu.scheme not in ("http", "https") or not uu.hostname or uu.username or uu.password:
            raise HTTPException(422, "base_url_invalid")
        return
    if urlparse(u).scheme != "https" or not urlparse(u).hostname:
        raise HTTPException(422, "base_url_must_be_https")
    from ..core.netguard import is_private_host
    if is_private_host(urlparse(u).hostname or ""):
        raise HTTPException(422, "base_url_private_host")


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
    stats = _today_stats(db)
    out = []
    for p in rows:
        v = _view(p)
        v["today"] = stats.get(p.id, {"requests": 0, "tokens": 0, "cost_usd": 0.0, "ok": 0, "fail": 0,
                                      "success_rate": None, "last_error": ""})
        v["disabled_reason"] = _disabled_reason(p, v["today"])
        out.append(v)
    return {"providers": out, "routes": {t: routes.get(t, {"provider_id": None, "model": ""}) for t in TASKS}, "can_store_keys": can_store}


def _today_stats(db: Session) -> dict[int, dict]:
    """What each row actually did today, from ai_call_log: one row per attempt, so races and retries are counted."""
    from sqlalchemy import func
    from ..models import AiCallLog
    day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    out: dict[int, dict] = {}
    rows = db.execute(select(AiCallLog.provider_id, func.count(), func.coalesce(func.sum(AiCallLog.tokens), 0),
                             func.coalesce(func.sum(AiCallLog.cost_usd), 0.0))
                      .where(AiCallLog.created_at >= day, AiCallLog.provider_id.is_not(None))
                      .group_by(AiCallLog.provider_id)).all()
    for pid, n, tok, cost in rows:
        out[pid] = {"requests": int(n), "tokens": int(tok), "cost_usd": round(float(cost), 6), "ok": 0, "fail": 0,
                    "success_rate": None, "last_error": ""}
    okfail = db.execute(select(AiCallLog.provider_id, AiCallLog.ok, func.count())
                        .where(AiCallLog.created_at >= day, AiCallLog.provider_id.is_not(None))
                        .group_by(AiCallLog.provider_id, AiCallLog.ok)).all()
    for pid, ok, n in okfail:
        d = out.setdefault(pid, {"requests": 0, "tokens": 0, "cost_usd": 0.0, "ok": 0, "fail": 0,
                                 "success_rate": None, "last_error": ""})
        d["ok" if ok else "fail"] = int(n)
    for pid, d in out.items():
        tot = d["ok"] + d["fail"]
        d["success_rate"] = round(100.0 * d["ok"] / tot, 1) if tot else None
    last = db.execute(select(AiCallLog.provider_id, AiCallLog.error).where(
        AiCallLog.created_at >= day, AiCallLog.provider_id.is_not(None), AiCallLog.ok.is_(False))
        .order_by(AiCallLog.id.desc()).limit(200)).all()
    for pid, err in last:
        if pid in out and not out[pid]["last_error"]:
            out[pid]["last_error"] = (err or "")[:120]
    return out


def _disabled_reason(p, today: dict) -> str:
    """The same rules the distributor applies, in words the admin can act on: a key that is configured but never used
    must say why instead of sitting there silently idle."""
    if not p.enabled:
        return "switched_off"
    if float(p.quality if p.quality is not None else 1.0) <= 0:
        return "quality_zero"
    if tiers.tier_of(p) != 1 and float(p.daily_usd or 0) <= 0:
        return "needs_ceiling"
    if float(p.daily_usd or 0) and float(today.get("cost_usd") or 0) >= float(p.daily_usd):
        return "daily_ceiling_spent"
    return ""


def _enabled(db: Session) -> list[AiProviderRow]:
    """Every provider the admin switched on, whatever its role: the preset routes tasks to them, and a task route is what
    makes a provider active, so the admin does not have to set a role as well as a route."""
    return list(db.scalars(select(AiProviderRow).where(AiProviderRow.enabled.is_(True))
                           .order_by(AiProviderRow.priority, AiProviderRow.id)))


def _preset_view(db: Session) -> dict:
    rows = _enabled(db)
    want = tiers.recommended(rows, tiers.free_scope(db))
    by_id = {r.id: r for r in rows}
    cur = {r.task: r.provider_id for r in db.scalars(select(AiRoute))}
    def cell(pid: int | None) -> dict:
        r = by_id.get(pid) if pid else None
        return {"provider_id": pid, "name": r.name if r else None, "tier": tiers.tier_of(r) if r else None}
    return {"recommended": {t: cell(want[t]) for t in TASKS}, "current": {t: cell(cur.get(t)) for t in TASKS},
            "auto": get_setting(db, "ai_preset_auto") == "1", "providers": len(rows)}


def _write_preset(db: Session, admin: User, want: dict[str, int | None], auto: bool) -> None:
    for task in TASKS:
        r = db.get(AiRoute, task) or AiRoute(task=task)
        r.provider_id, r.model = want.get(task), ""
        db.add(r)
    set_setting(db, "ai_preset_state", json.dumps({t: want.get(t) for t in TASKS}))
    _audit(db, admin, "ai_preset_applied", {"auto": auto, "routes": {t: want.get(t) for t in TASKS}})


def _auto_preset(db: Session, admin: User) -> None:
    """Apply the split as soon as a second key makes it possible, and never overwrite a route the admin set by hand.
    With one key every task already points at it, so the moment a paid or local provider appears is exactly the moment
    cheap work can move to the free tier."""
    if get_setting(db, "ai_preset_auto") != "1":
        return
    rows = _enabled(db)
    if len({tiers.tier_of(r) for r in rows}) < 2:
        return   # one tier only: nothing to split, and pinning routes would freeze the admin's own ordering
    cur = {r.task: r.provider_id for r in db.scalars(select(AiRoute))}
    state = json.loads(get_setting(db, "ai_preset_state") or "{}")
    if state:
        if any(cur.get(t) != state.get(t) for t in TASKS):
            return   # the admin changed a route by hand: leave the routing alone
    elif any(cur.get(t) for t in TASKS):
        return       # routes exist that this preset never wrote
    _write_preset(db, admin, tiers.recommended(rows, tiers.free_scope(db)), True)


@router.get("/preset")
def preset_preview(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    return _preset_view(db)


@router.post("/preset")
def preset_apply(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    rows = _enabled(db)
    if not rows:
        raise HTTPException(422, "no_provider")
    _write_preset(db, admin, tiers.recommended(rows, tiers.free_scope(db)), False)
    return _preset_view(db)


@router.post("/providers", status_code=201)
def add(body: ProviderBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    _check_url(body.base_url, body.kind)
    if body.kind in ("openai_compat", "self_hosted") and not body.base_url:
        raise HTTPException(422, "base_url_required")
    if db.scalar(select(AiProviderRow.id).where(AiProviderRow.name == body.name)):
        raise HTTPException(409, "name_taken")
    p = AiProviderRow(name=body.name, kind=body.kind, base_url=body.base_url, model=body.model, account_id=body.account_id, enabled=body.enabled,
                      priority=body.priority, weight=body.weight, daily_requests=body.daily_requests, daily_tokens=body.daily_tokens,
                      daily_usd=body.daily_usd, quality=body.quality, trains_on_data=body.trains_on_data)
    if body.api_key:
        try:
            p.key_enc, p.key_last4, p.key_set_at = secrets.encrypt(body.api_key), body.api_key[-4:], datetime.now(timezone.utc)
        except secrets.SecretsUnavailable:
            raise HTTPException(503, "secret_key_not_configured")
    if tiers.tier_of(p) != 1 and float(p.daily_usd or 0) <= 0:
        # the one setting that turns a forgotten key into an invoice: refused when it is saved, not when a student waits
        raise HTTPException(422, "needs_ceiling")
    db.add(p); db.flush()
    _audit(db, admin, "ai_provider_added", {"id": p.id, "name": p.name, "kind": p.kind, "key_set": bool(p.key_enc)})
    _auto_preset(db, admin)
    return _view(p)


class RoutingBody(BaseModel):
    """What the distribution page edits: the share, the measured quality, and this row's own money ceiling."""
    weight: int | None = None
    quality: float | None = None
    daily_usd: float | None = None


@router.put("/providers/{pid}/routing")
def edit_routing(pid: int, body: RoutingBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Set the weight, the quality coefficient and the money ceiling of one row.

    A paid row may not be left without a ceiling: that is the one setting that turns a forgotten key into an invoice,
    so it is refused here, at the moment the admin saves, not at the moment a student waits."""
    p = _get(db, pid)
    if body.weight is not None:
        if not 0 <= body.weight <= 10000:
            raise HTTPException(422, "weight_out_of_range")
        p.weight = int(body.weight)
    if body.quality is not None:
        if not 0.0 <= body.quality <= 1.0:
            raise HTTPException(422, "quality_out_of_range")
        p.quality = float(body.quality)
    if body.daily_usd is not None:
        if body.daily_usd < 0:
            raise HTTPException(422, "daily_usd_out_of_range")
        p.daily_usd = float(body.daily_usd)
    if tiers.tier_of(p) != 1 and float(p.daily_usd or 0) <= 0:
        db.rollback()
        raise HTTPException(422, "needs_ceiling")   # a paid key without its own ceiling is never routed to, by design
    db.commit()
    _audit(db, admin, "ai_provider_routing", {"id": p.id, "weight": p.weight, "quality": p.quality, "daily_usd": p.daily_usd})
    db.commit()
    return _view(p)


@router.put("/providers/{pid}")
def edit(pid: int, body: ProviderBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    p = _get(db, pid); _check_url(body.base_url, body.kind)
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
    p.priority, p.weight, p.daily_requests, p.daily_tokens = body.priority, body.weight, body.daily_requests, body.daily_tokens
    p.daily_usd, p.quality = body.daily_usd, body.quality
    if tiers.tier_of(p) != 1 and float(p.daily_usd or 0) <= 0:
        db.rollback()
        raise HTTPException(422, "needs_ceiling")
    if "trains_on_data" in getattr(body, "model_fields_set", getattr(body, "__fields_set__", set())):
        p.trains_on_data = body.trains_on_data   # only when the client said it, so an old form cannot clear the mark
    if rotated:
        p.cooldown_until = None   # a new key: try it again right away
    if not p.enabled and p.role != "none":
        p.role = "none"
    _audit(db, admin, "ai_provider_edited", {"id": p.id, "key_rotated": rotated})
    _auto_preset(db, admin)
    return _view(p)


@router.delete("/providers/{pid}", status_code=204)
def delete(pid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> None:
    p = _get(db, pid)
    _audit(db, admin, "ai_provider_deleted", {"id": p.id, "name": p.name})
    db.delete(p)
    db.flush()
    _auto_preset(db, admin)


@router.put("/providers/{pid}/role")
def set_role(pid: int, body: RoleBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    p = _get(db, pid)
    if body.role != "none" and not p.enabled:
        raise HTTPException(422, "provider_disabled")
    if body.role == "primary":
        db.execute(update(AiProviderRow).where(AiProviderRow.role == "primary", AiProviderRow.id != pid).values(role="none"))   # one primary; any number of fallbacks, tried by priority
    p.role = body.role
    _audit(db, admin, "ai_provider_role", {"id": p.id, "role": body.role})
    _auto_preset(db, admin)
    return _view(p)


class TrainsBody(BaseModel):
    trains_on_data: bool | None = None


@router.put("/providers/{pid}/trains_on_data")
def set_trains_on_data(pid: int, body: TrainsBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Mark a provider as training on what it is sent (or not). None puts it back to the derived default.

    This is the switch the owner's rule hangs on: a provider marked True never receives real student content, whatever
    its tier or role."""
    p = _get(db, pid)
    p.trains_on_data = body.trains_on_data
    _audit(db, admin, "ai_provider_trains_on_data", {"id": p.id, "trains_on_data": body.trains_on_data})
    _auto_preset(db, admin)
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
        # Keep the adapter's own reason (http_401, http_404, bad_response_shape, transport): without it an admin
        # cannot tell a wrong key from a model id that does not exist for this account.
        reason = f"provider_error:{e}"[:120]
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
    from ..core.settings_store import get_num, get_setting
    alerts = []
    if get_num(db, "daily_global_budget_usd") and tot(day)["cost_usd"] >= 0.8 * get_num(db, "daily_global_budget_usd"):
        alerts.append({"code": "daily_budget_80", "cost_usd": tot(day)["cost_usd"], "budget_usd": get_num(db, "daily_global_budget_usd")})
    u_cap = get_num(db, "user_daily_budget_usd")
    if u_cap:
        # The student cap is per person, so one alert per student would be noise: the admin gets the count instead.
        rows = db.execute(select(L.user_id, func.coalesce(func.sum(L.cost_usd), 0.0))
                          .where(L.created_at >= day, L.status != "released", L.user_id.is_not(None))
                          .group_by(L.user_id)).all()
        near = [uid for uid, c in rows if float(c) >= 0.8 * u_cap]
        if near:
            alerts.append({"code": "student_budget_80", "students": len(near), "budget_usd": u_cap})
    from ..orchestration.registry import today_usage, WARN_AT
    prov_rows = []
    chain = [pr for pr in db.scalars(select(AiProviderRow).where(AiProviderRow.enabled.is_(True), AiProviderRow.role != "none").order_by(AiProviderRow.priority, AiProviderRow.id))]
    for pr in db.scalars(select(AiProviderRow).order_by(AiProviderRow.id)):
        n, tok = today_usage(db, pr.name[:30])
        cooling = bool(pr.cooldown_until and pr.cooldown_until > now)
        pct_r = round(100 * n / pr.daily_requests) if pr.daily_requests else None
        pct_t = round(100 * tok / pr.daily_tokens) if pr.daily_tokens else None
        worst = max([x for x in (pct_r, pct_t) if x is not None], default=None)
        # A spent daily allowance is its own state, not "cooling down": no retry helps until the provider resets, and the
        # admin needs to see which key is out of allowance and when it comes back.
        if cooling and pr.cooldown_reason == "quota_exhausted":
            status = "quota_exhausted"
        else:
            status = "cooling_down" if cooling else "out" if worst is not None and worst >= 100 else "warning" if worst is not None and worst >= 100 * WARN_AT else "ok"
        prov_rows.append({"id": pr.id, "name": pr.name, "role": pr.role, "enabled": pr.enabled, "requests_today": n, "tokens_today": tok,
                          "daily_requests": pr.daily_requests, "daily_tokens": pr.daily_tokens, "percent_used": worst,
                          "remaining_requests": max(0, pr.daily_requests - n) if pr.daily_requests else None,
                          "cooldown_until": pr.cooldown_until.isoformat() if cooling and pr.cooldown_until else None,
                          "cooldown_reason": pr.cooldown_reason if cooling else "",
                          "resets_at": pr.cooldown_until.isoformat() if cooling and pr.cooldown_until else None,
                          "status": status})
        if pr.enabled and pr.role != "none" and status != "ok":
            if status == "quota_exhausted":
                # A spent allowance carries when it comes back, so the admin knows whether to wait or to add a key.
                alerts.append({"code": "provider_quota_exhausted", "provider": pr.name, "percent_used": worst,
                               "resets_at": pr.cooldown_until.isoformat() if pr.cooldown_until else None})
            else:
                alerts.append({"code": "provider_" + status, "provider": pr.name, "percent_used": worst})
    hour_cap = int(get_num(db, "ai_hourly_requests_per_student"))
    share = get_num(db, "ai_alert_share_pct")
    burst = int(get_num(db, "ai_alert_burst_per_min"))
    if hour_cap or burst:
        live_rows = (L.status != "released", L.cache_hit.is_(False))
        by_student = db.execute(select(L.user_id, func.count()).where(
            L.created_at >= now - timedelta(hours=1), *live_rows).group_by(L.user_id)).all()
        for uid, n in by_student:
            if hour_cap and share and n >= hour_cap * share / 100:
                u = db.get(User, uid)
                alerts.append({"code": "student_hourly_at_cap" if n >= hour_cap else "student_hourly_near_cap",
                               "user_id": uid, "student": (u.name if u else ""), "requests_last_hour": n, "cap": hour_cap})
        if burst:
            per_min = db.execute(select(L.user_id, func.count()).where(
                L.created_at >= now - timedelta(minutes=1), *live_rows).group_by(L.user_id)).all()
            for uid, n in per_min:
                if n >= burst:
                    u = db.get(User, uid)
                    alerts.append({"code": "student_burst", "user_id": uid, "student": (u.name if u else ""),
                                   "requests_last_minute": n, "limit_per_minute": burst})
    live = [p for p in prov_rows if p["enabled"] and p["role"] != "none"]
    if live and all(p["status"] in ("out", "cooling_down", "quota_exhausted") for p in live):
        alerts.append({"code": "all_providers_exhausted"})
    elif len(live) == 1:
        alerts.append({"code": "no_backup_provider", "provider": live[0]["name"]})
    for pr in db.scalars(select(AiProviderRow).where(AiProviderRow.key_enc != "")):
        age = (now - (pr.key_set_at or pr.created_at)).days
        if age >= 90:
            alerts.append({"code": "rotate_key", "provider": pr.name, "age_days": age})
    return {"alerts": alerts, "providers": prov_rows, "latency": latency, "errors": [{"error": e, "count": n} for e, n in errs],
            "recent_errors": [{"at": r[0].isoformat(), "task": r[1], "provider": r[2], "model": r[3], "ms": r[4], "error": r[5]} for r in recent],
            "ai_enabled": get_setting(db, "ai_enabled"), "hourly_cap": hour_cap,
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


class EmergencyBody(BaseModel):
    off: bool = True
    reason: str = Field(default="", max_length=200)


@router.post("/emergency")
def emergency(body: EmergencyBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Emergency stop (or restart) for all AI work. Only the on/off switch moves: providers, keys, limits and routes stay as they are."""
    from ..core.settings_store import get_setting, set_setting
    set_setting(db, "ai_enabled", "0" if body.off else "1")
    _audit(db, admin, "ai_emergency", {"off": body.off, "reason": body.reason})
    db.commit()
    return {"ai_enabled": get_setting(db, "ai_enabled")}
