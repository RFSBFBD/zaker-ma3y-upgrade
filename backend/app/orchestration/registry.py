"""Builds the provider for a task from the admin's DB configuration (encrypted keys), with primary -> fallback."""
from __future__ import annotations
import time
from datetime import datetime, timedelta, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core import secrets
from ..core.config import DEFAULT_SETTINGS
from ..models import AiProviderRow, AiRoute
from . import health, lanes, router, tiers
from .provider import (AiProvider, ClaudeProvider, CloudflareProvider, GeminiProvider, OpenAICompatProvider, OpenRouterProvider,
                       GenResult, ProviderError, TransientProviderError, get_provider, openrouter_key, openrouter_models_from_env)

client_factory = lambda: None   # tests replace this with a mocked httpx.Client; None means the adapter makes its own


class UnsupportedKind(Exception):
    pass


def build(row: AiProviderRow, model: str = "") -> AiProvider:
    """Decrypts the key only here, in memory, for the lifetime of one provider object. Never logged or returned."""
    key = secrets.decrypt(row.key_enc) if row.key_enc else ""
    if not key and row.kind not in ("self_hosted", "openrouter"):
        raise ProviderError("no_key")   # a model on our own server needs no key; OpenRouter's key comes from the environment
    m = model or row.model
    c = client_factory()
    if row.kind == "gemini":
        p: AiProvider = GeminiProvider(key, m or "gemini-3.1-flash-lite", c)
    elif row.kind == "cloudflare":
        p = CloudflareProvider(key, row.account_id, m or "@cf/openai/gpt-oss-120b", c)
    elif row.kind in ("openai_compat", "self_hosted"):
        try:
            p = OpenAICompatProvider(key, row.base_url, m, c, allow_local=(row.kind == "self_hosted"))
        except ValueError as e:
            raise ProviderError(str(e)) from e
    elif row.kind == "openrouter":
        # The key is never in the DB column for this kind: it is read from OPENROUTER_API_KEY, so an admin row only
        # carries the admin's own settings (priority, limits, and optionally one model instead of the configured list).
        env_key = openrouter_key()
        if not env_key:
            raise ProviderError("no_key")
        try:
            p = OpenRouterProvider(env_key, [m] if m else openrouter_models_from_env(), c)
        except ValueError as e:
            raise ProviderError(str(e)) from e
    elif row.kind == "anthropic":
        try:
            p = ClaudeProvider(key, m or "claude-sonnet-4-5", c)
        except ValueError as e:
            raise ProviderError(str(e)) from e
    else:
        raise UnsupportedKind(row.kind)
    p.label, p.row_id = row.name[:30], row.id          # type: ignore[attr-defined]  # the admin's name for this key, so two Gemini keys are told apart
    p.limits = (row.daily_requests or 0, row.daily_tokens or 0)   # type: ignore[attr-defined]
    return p


COOLDOWN_QUOTA = timedelta(minutes=15)   # a 429 (quota/rate limit): skip this provider for a while instead of failing every request first
COOLDOWN_AUTH = timedelta(minutes=30)    # 401/403: a wrong or revoked key will not fix itself in a minute
WARN_AT = 0.8


def _label(p: AiProvider) -> str:
    return getattr(p, "label", None) or p.name


def _day_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def _spent_today(db: Session, row_id: int | None) -> float:
    """What this row actually spent today, from ai_call_log (one row per attempt, so races and retries are counted)."""
    if not row_id:
        return 0.0
    from sqlalchemy import func, select
    from ..models import AiCallLog
    from .router import _day_start
    try:
        return float(db.scalar(select(func.coalesce(func.sum(AiCallLog.cost_usd), 0)).where(
            AiCallLog.provider_id == row_id, AiCallLog.created_at >= _day_start())) or 0.0)
    except Exception:  # noqa: BLE001 - a reporting figure must never break routing
        return 0.0


def today_usage(db: Session, label: str) -> tuple[int, int]:
    from sqlalchemy import func
    from ..models import AiCallLog
    r = db.execute(select(func.count(), func.coalesce(func.sum(AiCallLog.tokens), 0)).where(
        AiCallLog.provider == label, AiCallLog.ok.is_(True), AiCallLog.created_at >= _day_start())).one()
    return int(r[0]), int(r[1])


def _log(task: str, p: AiProvider, ms: int, err: str, tokens: int = 0) -> None:
    from ..core.db import new_session
    from ..models import AiCallLog
    s = new_session()   # own session: the record survives even when the caller's transaction is rolled back
    try:
        s.add(AiCallLog(task=task, provider=_label(p), model=p.model, ms=ms, ok=not err, error=err, tokens=tokens)); s.commit()
    except Exception:  # noqa: BLE001 - logging must never break a student request
        s.rollback()
    finally:
        s.close()


def _admin_note(code: str, label: str, detail: str) -> None:
    """A system-level problem for the admin's problem log (no student attached): one open row per provider+code."""
    from ..core.db import new_session
    from ..core.errorlog import log_error
    s = new_session()
    try:
        log_error(s, None, "provider", f"{code}:{label}"[:60], detail); s.commit()
    except Exception:  # noqa: BLE001
        s.rollback()
    finally:
        s.close()


def _cooldown(p: AiProvider, delta: timedelta) -> None:
    from ..core.db import new_session
    from ..models import AiProviderRow as R
    rid = getattr(p, "row_id", None)
    if not rid:
        return
    s = new_session()
    try:
        row = s.get(R, rid)
        if row:
            row.cooldown_until = datetime.now(timezone.utc) + delta; s.commit()
    except Exception:  # noqa: BLE001
        s.rollback()
    finally:
        s.close()


def _check_quota(p: AiProvider) -> None:
    """After a good call: warn the admin when this provider is at 80% of the daily limit the admin entered."""
    lim_r, lim_t = getattr(p, "limits", (0, 0))
    if not (lim_r or lim_t):
        return
    from ..core.db import new_session
    s = new_session()
    try:
        n, tok = today_usage(s, _label(p))
    finally:
        s.close()
    if (lim_r and n >= WARN_AT * lim_r) or (lim_t and tok >= WARN_AT * lim_t):
        _admin_note("quota_80", _label(p), f"provider {_label(p)} is at {n}/{lim_r or '-'} requests and {tok}/{lim_t or '-'} tokens today (80% warning)")


class FallbackProvider:
    """An ordered chain of providers. A request goes to the first one that is available (not cooling down, not over the daily limit the admin set);
    when it fails with a provider error the next one is tried, with the same prompt and the same answer checks afterwards. Reports which answered."""
    def __init__(self, primary: AiProvider, fallback: AiProvider | None = None, task: str = "", more: list[AiProvider] | None = None,
                 skip: set[str] | None = None):
        self.chain = [primary] + ([fallback] if fallback else []) + list(more or [])
        self.primary, self.fallback, self.task = primary, fallback, task
        self.skip = skip or set()
        self.name, self.model, self.used = primary.name, primary.model, primary.name

    def _call(self, p: AiProvider, fn: str, *a, **k) -> GenResult:
        t0, err, tok = time.monotonic(), "", 0
        try:
            r = getattr(p, fn)(*a, **k)
            tok = int(getattr(r, "tokens_in", 0) or 0) + int(getattr(r, "tokens_out", 0) or 0)
            return r
        except Exception as e:  # noqa: BLE001 - logged by class name only, then re-raised
            err = type(e).__name__[:40]
            raise
        finally:
            _log(self.task, p, int((time.monotonic() - t0) * 1000), err, tok)

    def _go(self, fn: str, *a, **k) -> GenResult:
        ready = [p for p in self.chain if _label(p) not in self.skip]
        order = ready + [p for p in self.chain if p not in ready]   # when everything is cooling down, still try all (last resort) rather than fail blind
        last: Exception | None = None
        for i, p in enumerate(order):
            try:
                r = self._call(p, fn, *a, **k)
            except (ProviderError, TransientProviderError) as e:
                last = e
                msg = str(e)
                if msg == "http_429":
                    _cooldown(p, COOLDOWN_QUOTA); _admin_note("quota_out", _label(p), f"{_label(p)} returned http_429 (limit reached); skipped for 15 minutes, requests moved to the next provider")
                elif msg in ("http_401", "http_403"):
                    _cooldown(p, COOLDOWN_AUTH); _admin_note("key_rejected", _label(p), f"{_label(p)} rejected the key ({msg}); skipped for 30 minutes")
                continue
            self.used = _label(p)
            if fn == "generate":
                try:
                    _check_quota(p)
                except Exception:  # noqa: BLE001 - a warning must never break an answer
                    pass
            return r
        if len(order) > 1:
            _admin_note("all_providers_failed", self.task or "ai", f"every configured provider failed for task {self.task or '-'}; last error {type(last).__name__}: {last}")
        assert last is not None
        raise last

    def generate(self, system: str, prompt: str, json_mode: bool = False) -> GenResult:
        return self._go("generate", system, prompt, json_mode)

    def transcribe(self, audio: bytes, mime: str) -> GenResult:
        return self._go("transcribe", audio, mime)

    def estimate_cost(self, tokens_in: int, tokens_out: int, audio: bool = False) -> float:
        return self.primary.estimate_cost(tokens_in, tokens_out, audio)


def openrouter_models(db: Session) -> list[str]:
    """The model list in fallback order. The admin setting wins, so the model can be changed without a deploy; the
    environment variable covers a fresh install; the built-in list is the last resort."""
    from ..core.settings_store import get_setting
    try:
        raw = get_setting(db, "ai_openrouter_models") or ""
    except Exception:  # noqa: BLE001 - a missing or unreadable setting must never take the AI down
        raw = ""
    return [m.strip() for m in raw.split(",") if m.strip()] or openrouter_models_from_env()


def build_openrouter(db: Session) -> AiProvider | None:
    """OpenRouter from the environment key, or None when it is switched off or has no key. There is no DB row and no
    stored key here: turning this provider on is an environment change, never a write to the production database."""
    from ..core.settings_store import get_setting
    try:
        if get_setting(db, "ai_openrouter_enabled") != "1":
            return None
    except Exception:  # noqa: BLE001
        return None
    key = openrouter_key()
    if not key:
        return None
    try:
        p: AiProvider = OpenRouterProvider(key, openrouter_models(db))
    except ValueError:
        return None
    p.label, p.row_id = "openrouter", None   # type: ignore[attr-defined]
    p.limits = (0, 0)                        # type: ignore[attr-defined]  # no daily cap: OpenRouter bills per token
    return p


_FREE_BLOCKED_NOTED: set[str] = set()


def _note_free_blocked(task: str, labels: list[str]) -> None:
    """Tell the admin once per task per process, not once per request: this is a configuration fault, not traffic."""
    if task in _FREE_BLOCKED_NOTED:
        return
    _FREE_BLOCKED_NOTED.add(task)
    try:
        from .router import admin_note
        admin_note("free_blocked", task,
                   f"task {task} carries real student content and the only provider configured is the free tier "
                   f"({', '.join(labels)}); the request was refused rather than sent to a provider that trains on data")
    except Exception:  # noqa: BLE001 - a note must never break routing
        pass


def resolve(db: Session, task: str, env=None, user_id: int | None = None, difficulty: str | None = None) -> AiProvider | None:
    """DB-configured providers win. With none configured the old environment provider is used. None = 'AI not connected'.
    The chain is: the route's provider (if set), then the primary, then the fallbacks by priority."""
    from ..core.settings_store import get_num, get_setting
    if f"ai_off_{task}" in DEFAULT_SETTINGS and get_setting(db, f"ai_off_{task}") == "1":
        return None   # this service is switched off by the admin: the student sees the normal "AI not connected" state
    if get_setting(db, "ai_enabled") != "1":
        # The admin's emergency stop. Returning None here is what makes /api/me report capabilities.ai = false, so the
        # student's AI controls close immediately instead of offering a button that then fails.
        return None
    rows = list(db.scalars(select(AiProviderRow).where(AiProviderRow.enabled.is_(True), AiProviderRow.role != "none")
                           .order_by(AiProviderRow.priority, AiProviderRow.id)))
    if not rows:
        return (env or get_provider)()
    route = db.get(AiRoute, task)
    routed = db.get(AiProviderRow, route.provider_id) if route and route.provider_id else None
    prim_rows = [r for r in rows if r.role == "primary"]
    first = routed if routed and routed.enabled else (prim_rows[0] if prim_rows else rows[0])
    model = route.model if route and routed and routed.id == first.id else ""
    ordered = [first] + [r for r in prim_rows if r.id != first.id] + [r for r in rows if r.role != "primary" and r.id != first.id]
    # Keys the admin gave the same priority share the load: the one with the fewest calls today goes first, so two keys of the
    # same kind (two free-tier Gemini keys, for example) split the requests instead of the first one taking all of them.
    # An explicit task route wins: a task the admin pinned to one provider keeps that provider first.
    if len(ordered) > 1 and not (routed and routed.enabled and routed.id == ordered[0].id):
        top = ordered[0].priority
        pool = [r for r in ordered if r.priority == top]
        if len(pool) > 1:
            # Weighted spread with no stored counter: a key is picked when its calls-today/weight is the lowest, so a key
            # with weight 200 takes twice the requests of a key with weight 100.
            pool.sort(key=lambda r: (today_usage(db, r.name[:30])[0] / max(1, getattr(r, "weight", 100) or 100), r.id))
            ordered = pool + [r for r in ordered if r not in pool]
    # The owner's rule (2026-12-09): a provider that trains on what it is sent never receives real student content. What
    # counts is the task (lanes.carries_user_content), so a new student task is covered without touching this guard, and
    # the scope is an admin setting. Refusing is the honest outcome: sending a lecture to a training tier to keep the
    # service "up" would break the rule the owner set.
    scope = tiers.free_scope(db)
    content = lanes.carries_user_content(task)
    # Two separate rules, both about the same promise:
    #  1. the scope the admin chose decides how much of the free tier is used at all;
    #  2. whatever the scope, a provider whose terms say it trains never receives real student content.
    blocked = [r for r in ordered
               if (tiers.tier_of(r) == 1 and (scope == tiers.SCOPE_OFF or (scope == tiers.SCOPE_GENERAL and content)))
               or (tiers.trains_on_data(r) and content)]
    if blocked:
        if True:
            ordered = [r for r in ordered if r not in blocked]
            if not ordered:
                _note_free_blocked(task, [r.name[:30] for r in blocked])
                return None
    now = datetime.now(timezone.utc)
    built: list[AiProvider] = []
    skip: set[str] = set()
    cands: list[router.Candidate] = []
    for i, r in enumerate(ordered):
        try:
            p = build(r, model if r.id == first.id else "")
        except (ProviderError, UnsupportedKind, secrets.SecretsUnavailable):
            continue
        built.append(p)
        n, tok = today_usage(db, r.name[:30])
        cooling = bool(r.cooldown_until and r.cooldown_until > now) or bool(r.daily_requests and n >= r.daily_requests) \
            or bool(r.daily_tokens and tok >= r.daily_tokens)
        if cooling:
            skip.add(p.label)   # type: ignore[attr-defined]
        cands.append(router.Candidate(provider=p, label=getattr(p, "label", p.name), tier=tiers.tier_of(r),
                                      weight=r.weight or 100, priority=r.priority or 100, row_id=r.id, model=p.model,
                                      daily_requests=r.daily_requests or 0, daily_tokens=r.daily_tokens or 0,
                                      used_requests=n, used_tokens=tok, skipped=cooling,
                                      quality=float(getattr(r, "quality", 1.0) if getattr(r, "quality", None) is not None else 1.0),
                                      daily_usd=float(getattr(r, "daily_usd", 0.0) or 0.0),
                                      spent_usd=_spent_today(db, r.id)))
        last = cands[-1]
        # Say why a row is not being routed to, instead of leaving the admin with a key that silently does nothing.
        if last.quality <= 0:
            last.disabled_reason = "quality_zero"
        elif not last.free and last.daily_usd <= 0:
            last.disabled_reason = "needs_ceiling"
        elif last.daily_usd and last.spent_usd >= last.daily_usd:
            last.disabled_reason = "daily_ceiling_spent"
    # OpenRouter from the environment joins the chain next to the admin's own keys: the router can lead with it,
    # escalate heavy work to it, or fail over to it when a free-tier key runs out. Cloudflare keeps working unchanged.
    if not any(getattr(p, "name", "") == "openrouter" for p in built):
        orp = build_openrouter(db)
        if orp is not None:
            built.append(orp)
            cands.append(router.Candidate(provider=orp, label="openrouter", tier=2, weight=100, priority=200,
                                          row_id=None, model=orp.model))
    if not built:
        return None
    if get_setting(db, "ai_router_enabled") == "1":
        # The router: lane + difficulty decide which tier leads, health decides the rest of the order, and the lanes a
        # student waits on may be raced. ai_router_enabled = 0 falls back to the plain priority chain below.
        pinned = bool(routed and routed.enabled and routed.id == ordered[0].id)
        return router.Router(task, cands, difficulty=difficulty, user_id=user_id, pinned=pinned,
                             race_ms=int(get_num(db, "ai_router_race_ms")),
                             retry_transient=int(get_num(db, "ai_router_retry_transient")),
                             max_parallel=int(get_num(db, "ai_router_max_parallel")),
                             light_chars=int(get_num(db, "ai_router_light_chars")),
                             heavy_chars=int(get_num(db, "ai_router_heavy_chars")),
                             max_inflight_per_key=int(get_num(db, "ai_router_max_inflight_per_key")),
                             distribute=get_setting(db, "ai_distribution") == "1",
                             priors=health.db_snapshot(db))
    return FallbackProvider(built[0], built[1] if len(built) > 1 else None, task, built[2:], skip)
