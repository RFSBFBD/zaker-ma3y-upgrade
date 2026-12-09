"""The router's numbers, for the admin: what each key spent, what each account spent, and the knobs that steer it.

This is the screen the owner asked for: "الأرقام تظهر وتتدار من الأدمن". Everything here is read from what actually
happened (``ai_call_log`` per attempt, ``usage_ledger`` per student request) plus the live in-process health board,
so the numbers are the tokens that were really spent, including the losing side of a race.

No key, no prompt text and no student content is ever returned here.
"""
from __future__ import annotations
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.settings_store import get_num, get_setting, set_setting
from ..models import AiCallLog, AiProviderRow, AuditLog, LedgerEntry, User
from ..orchestration import health, lanes, registry, router as router_mod, tiers
from .deps import admin_user, get_db

router = APIRouter(prefix="/api/admin/ai/router")

# Every knob the router reads. Kept in one tuple so the settings endpoint cannot invent a key.
KNOBS = ("ai_router_enabled", "ai_router_race_ms", "ai_router_retry_transient", "ai_router_max_parallel",
         "ai_router_light_chars", "ai_router_heavy_chars", "ai_router_max_inflight_per_key", "ai_free_scope")


def _day_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def _settings_view(db: Session) -> dict:
    return {"enabled": get_setting(db, "ai_router_enabled") == "1", "race_ms": int(get_num(db, "ai_router_race_ms")),
            "retry_transient": int(get_num(db, "ai_router_retry_transient")),
            "max_parallel": int(get_num(db, "ai_router_max_parallel")),
            "max_inflight_per_key": int(get_num(db, "ai_router_max_inflight_per_key")),
            "light_chars": int(get_num(db, "ai_router_light_chars")),
            "heavy_chars": int(get_num(db, "ai_router_heavy_chars")),
            # who may see a free tier: off | general_only | all (the owner's rule is general_only)
            "free_scope": tiers.free_scope(db), "free_scopes": list(tiers.SCOPES)}


def _per_key(db: Session) -> dict[str, dict]:
    """Today's real usage per key name. One row per attempt, races and retries included."""
    since = _day_start()
    rows = db.execute(
        select(AiCallLog.provider,
               func.count(),
               func.coalesce(func.sum(AiCallLog.tokens_in), 0),
               func.coalesce(func.sum(AiCallLog.tokens_out), 0),
               func.coalesce(func.sum(AiCallLog.cost_usd), 0.0),
               func.coalesce(func.avg(AiCallLog.ms), 0),
               func.coalesce(func.max(AiCallLog.ms), 0),
               func.count().filter(AiCallLog.ok.is_(False)),
               func.count().filter(AiCallLog.raced.is_(True)),
               func.coalesce(func.max(AiCallLog.created_at), None))
        .where(AiCallLog.created_at >= since).group_by(AiCallLog.provider)).all()
    out: dict[str, dict] = {}
    for name, n, tin, tout, cost, avg_ms, max_ms, errors, raced, last_at in rows:
        out[name] = {"requests_today": int(n), "tokens_in_today": int(tin), "tokens_out_today": int(tout),
                     "tokens_today": int(tin) + int(tout), "cost_today_usd": round(float(cost), 6),
                     "avg_ms": int(avg_ms or 0), "max_ms": int(max_ms or 0), "errors_today": int(errors or 0),
                     "error_rate": round(100 * int(errors or 0) / max(1, int(n)), 1), "raced_today": int(raced or 0),
                     "last_call_at": last_at.isoformat() if last_at else None}
    return out


def _keys(db: Session) -> list[dict]:
    usage = _per_key(db)
    shared = health.db_snapshot(db)     # what every process sees (ai_call_log, last 15 minutes), not just this one
    now = datetime.now(timezone.utc)
    out = []
    for p in db.scalars(select(AiProviderRow).order_by(AiProviderRow.priority, AiProviderRow.id)):
        label = p.name[:30]
        u = usage.get(label, {})
        live = health.BOARD.snapshot(label)
        live_shared = shared.get(label, {})
        tier = tiers.tier_of(p)
        pct_r = round(100 * u.get("requests_today", 0) / p.daily_requests) if p.daily_requests else None
        pct_t = round(100 * u.get("tokens_today", 0) / p.daily_tokens) if p.daily_tokens else None
        cooling = bool(p.cooldown_until and p.cooldown_until > now)
        worst = max([x for x in (pct_r, pct_t) if x is not None], default=None)
        status = "cooling_down" if cooling else "out" if worst is not None and worst >= 100 else \
            "warning" if worst is not None and worst >= 80 else "ok"
        out.append({"id": p.id, "name": p.name, "kind": p.kind, "model": p.model, "tier": tier, "role": p.role,
                    "enabled": p.enabled, "weight": p.weight, "priority": p.priority, "status": status,
                    "cooldown_until": p.cooldown_until.isoformat() if cooling and p.cooldown_until else None,
                    "daily_requests": p.daily_requests, "daily_tokens": p.daily_tokens,
                    "percent_used": worst, "live": live, "live_shared_15m": live_shared, **{k: v for k, v in u.items()}})
    return out


def _accounts(db: Session, limit: int = 50) -> list[dict]:
    """What each account spent today and what it is allowed: the second half of "كل حساب بياخد كام"."""
    since = _day_start()
    rows = db.execute(select(AiCallLog.user_id, func.count(), func.coalesce(func.sum(AiCallLog.tokens_in + AiCallLog.tokens_out), 0),
                             func.coalesce(func.sum(AiCallLog.cost_usd), 0.0))
                      .where(AiCallLog.created_at >= since, AiCallLog.user_id.is_not(None))
                      .group_by(AiCallLog.user_id).order_by(func.count().desc()).limit(limit)).all()
    default_req = int(get_num(db, "ai_daily_requests_per_student"))
    default_tok = int(get_num(db, "ai_daily_tokens_per_student"))
    out = []
    for uid, n, tok, cost in rows:
        u = db.get(User, uid)
        lim = (u.ai_limits or {}) if u else {}
        out.append({"user_id": uid, "name": u.name if u else "", "requests_today": int(n), "tokens_today": int(tok),
                    "cost_today_usd": round(float(cost), 6),
                    "limit_requests": int(lim.get("requests") or default_req) or None,
                    "limit_tokens": int(lim.get("tokens") or default_tok) or None,
                    "blocked": bool(lim.get("blocked"))})
    return out


@router.get("")
def state(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    recent = db.execute(select(AiCallLog.created_at, AiCallLog.task, AiCallLog.lane, AiCallLog.difficulty, AiCallLog.provider,
                               AiCallLog.model, AiCallLog.ms, AiCallLog.ok, AiCallLog.error, AiCallLog.tokens,
                               AiCallLog.cost_usd, AiCallLog.raced, AiCallLog.attempt)
                        .order_by(AiCallLog.id.desc()).limit(25)).all()
    return {"settings": _settings_view(db), "lanes": lanes.lane_summary(), "keys": _keys(db), "accounts": _accounts(db),
            "races": router_mod.race_stats(),
            "recent": [{"at": r[0].isoformat(), "task": r[1], "lane": r[2], "difficulty": r[3], "provider": r[4], "model": r[5],
                        "ms": r[6], "ok": bool(r[7]), "error": r[8], "tokens": r[9], "cost_usd": round(float(r[10] or 0), 6),
                        "raced": bool(r[11]), "attempt": r[12]} for r in recent]}


class SettingsBody(BaseModel):
    enabled: bool | None = None
    race_ms: int | None = Field(default=None, ge=0, le=120000)
    retry_transient: int | None = Field(default=None, ge=0, le=3)
    max_parallel: int | None = Field(default=None, ge=1, le=16)
    max_inflight_per_key: int | None = Field(default=None, ge=0, le=64)
    free_scope: str | None = None
    light_chars: int | None = Field(default=None, ge=0, le=100000)
    heavy_chars: int | None = Field(default=None, ge=0, le=200000)


@router.put("/settings")
def save_settings(body: SettingsBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Only the knobs the router reads. Every change is audited; the keys, routes and limits are untouched here."""
    values: dict[str, str] = {}
    if body.enabled is not None:
        values["ai_router_enabled"] = "1" if body.enabled else "0"
    for field, key in (("race_ms", "ai_router_race_ms"), ("retry_transient", "ai_router_retry_transient"),
                       ("max_parallel", "ai_router_max_parallel"), ("light_chars", "ai_router_light_chars"),
                       ("heavy_chars", "ai_router_heavy_chars"), ("max_inflight_per_key", "ai_router_max_inflight_per_key")):
        v = getattr(body, field)
        if v is not None:
            values[key] = str(v)
    if body.free_scope is not None:
        if body.free_scope not in tiers.SCOPES:
            raise HTTPException(422, "bad_free_scope")
        values["ai_free_scope"] = body.free_scope
    if not values:
        raise HTTPException(422, "nothing_to_change")
    if "ai_router_light_chars" in values and "ai_router_heavy_chars" in values and int(values["ai_router_light_chars"]) > int(values["ai_router_heavy_chars"]):
        raise HTTPException(422, "light_above_heavy")
    for k, v in values.items():
        set_setting(db, k, v)
    db.add(AuditLog(actor_id=admin.id, action="ai_router_settings", detail=values))
    db.commit()
    return _settings_view(db)


@router.get("/answers")
def answers(days: int = Query(default=1, ge=1, le=30), db: Session = Depends(get_db),
            admin: User = Depends(admin_user)) -> dict:
    """How the answer pipeline actually did, from the rows the pipeline itself writes.

    ``quality`` is success / (runs - infrastructure failures): of the questions the pipeline really judged, how many it
    answered. ``student_view`` is success / all runs: what a student saw. Both are returned with their unit, because a
    single number hides which one it is.
    """
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.scalars(select(AuditLog).where(AuditLog.action == "answer_outcome", AuditLog.created_at >= since)).all()
    counts = {"ok": 0, "abstain": 0, "infra": 0, "failed": 0}
    reasons: dict[str, int] = {}
    retries = 0
    for r in rows:
        d = r.detail or {}
        outcome = d.get("outcome", "failed")
        counts[outcome] = counts.get(outcome, 0) + 1
        retries += int(d.get("retries", 0) or 0)
        if outcome in ("abstain", "failed", "infra") and d.get("reason"):
            reasons[d["reason"]] = reasons.get(d["reason"], 0) + 1
    total = sum(counts.values())
    judged = total - counts["infra"]
    # Answers that a student saw although the cross-language judge could not confirm them (it did not contradict them
    # either). Counted apart from `ok` so the owner can watch this number and go back to the strict policy on evidence.
    unconfirmed = sum(1 for r in rows if (r.detail or {}).get("unconfirmed"))
    return {"days": days, "runs": total, **counts, "retried": retries, "unconfirmed": unconfirmed,
            "unconfirmed_pct": round(100 * unconfirmed / counts["ok"], 1) if counts["ok"] else None,
            "quality_rate_pct": round(100 * counts["ok"] / judged, 1) if judged else None,
            "student_view_rate_pct": round(100 * counts["ok"] / total, 1) if total else None,
            "reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])[:12])}


@router.get("/plan")
def plan(task: str = Query(default="qa"), difficulty: str | None = Query(default=None),
         db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """The order this task would use right now, with the score behind each place. Read-only, makes no AI call."""
    if task not in {t for ln in lanes.LANES.values() for t in ln.tasks}:
        raise HTTPException(404, "unknown_task")
    if difficulty is not None and difficulty not in (lanes.LIGHT, lanes.STANDARD, lanes.HEAVY):
        raise HTTPException(422, "bad_difficulty")
    from ..orchestration.provider import get_provider
    p = registry.resolve(db, task, get_provider, difficulty=difficulty)
    if isinstance(p, router_mod.Router):
        return {"task": task, "lane": p.lane, "difficulty": p.difficulty, "race": p.may_race(), "order": p.plan()}
    return {"task": task, "lane": lanes.lane_of(task), "difficulty": difficulty or lanes.STANDARD, "race": False, "order": []}
