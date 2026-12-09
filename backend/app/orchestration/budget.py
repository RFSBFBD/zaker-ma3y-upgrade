"""Budget gate. Every model call reserves here BEFORE it is made.

Check and insert run under one transaction-scoped advisory lock, so concurrent requests cannot both
squeeze under a cap. An idempotency key makes retries return the first reservation instead of charging
twice. Failed or abstained work releases its reservation.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import Session

from ..access.service import get_access
from ..core.settings_store import get_num, get_setting
from ..models import LedgerEntry, User

REASON_AR = {
    "ai_disabled": "خدمة الذكاء الاصطناعي متوقفة حاليًا من الإدارة. جرّب تاني بعد شوية.",
    "locked": "الحساب مقفول. كلم الإدارة على واتساب عشان يتفتح.",
    "per_recording_cap": "التسجيل أطول من الحد المسموح في التجربة. قسّمه لأجزاء أقصر.",
    "recording_cap": "خلصت ساعات التسجيل المسموحة في التجربة. كلم الإدارة لو محتاج تزويد.",
    "question_cap": "خلصت أسئلة الشات المسموحة في التجربة. كلم الإدارة لو محتاج تزويد.",
    "daily_global": "الحد اليومي للمنصة خلص. جرب بكرة.",
    "ai_blocked": "الذكاء الاصطناعي متوقف على حسابك من الإدارة. كلم الإدارة لو محتاج ترجعه.",
    "daily_requests": "وصلت لعدد الطلبات اليومي المسموح. جرب بكرة.",
    "daily_tokens": "وصلت لحد الاستهلاك اليومي المسموح. جرب بكرة.",
    "daily_global_requests": "الحد اليومي لطلبات الذكاء الاصطناعي في المنصة خلص. جرب بكرة.",
    "daily_user": "وصلت للحد اليومي بتاعك. جرب بكرة.",
    "hourly_requests": "وصلت حد الاستخدام دلوقتي، جرّب بعد شوية.",
    "daily_calls": "وصلت للحد اليومي الكلي لاستخدام الذكاء الاصطناعي. جرب بكرة.",
}


# Reasons that mean "too much, too fast" rather than "your request is wrong": the API answers them with 429.
RESERVATION_TTL = timedelta(minutes=10)   # an unsettled reservation older than this is abandoned, not spending

CAP_CODES = frozenset({
    "hourly_requests", "daily_requests", "daily_tokens", "daily_user",
    "daily_global", "daily_global_requests", "question_cap", "recording_cap", "per_recording_cap",
})


@dataclass
class Reservation:
    ok: bool
    id: int | None = None
    reason: str | None = None
    duplicate: bool = False


def _note_rejection(db: Session, user: User, reason: str) -> None:
    """Record a refused call so the admin can see how often a cap is hit.

    It goes on its own short session on purpose: the caller rolls the run back when a reservation is
    refused, which would take a row written here with it. Nothing in here may break the refusal path.
    """
    try:
        from ..core.db import new_session
        from ..models import AuditLog
        s = new_session()
        try:
            s.add(AuditLog(actor_id=user.id, action="ai_cap_rejected", detail={"reason": reason}))
            s.commit()
        finally:
            s.close()
    except Exception:
        pass


CAIRO = "Africa/Cairo"


def _cairo():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(CAIRO)
    except Exception:  # an image without tzdata: Egypt is UTC+2, and UTC+3 while summer time is on
        return timezone(timedelta(hours=2))


def next_day_start(now: datetime) -> datetime:
    """When the student's day (and his quota) comes back: the next midnight in Cairo."""
    local = now.astimezone(_cairo())
    return (local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc)


def day_start(now: datetime) -> datetime:
    """Midnight in Cairo, not in UTC.

    The student's day has to roll over at his own midnight. A UTC boundary renews his quota at 2 or 3 AM
    his time, which reads as a quota that came back at a random hour.
    """
    local = now.astimezone(_cairo())
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def reserve(db: Session, user: User, kind: str, units: float, est_cost: float, idem_key: str,
            run_id: int | None = None, now: datetime | None = None, source: str = "user") -> Reservation:
    now = now or datetime.now(timezone.utc)
    db.execute(text("SELECT pg_advisory_xact_lock(7001)"))
    dup = db.scalar(select(LedgerEntry).where(LedgerEntry.idem_key == idem_key))
    if dup:
        return Reservation(True, dup.id, duplicate=True)
    if get_setting(db, "ai_enabled") != "1":
        return Reservation(False, reason="ai_disabled")
    access = get_access(db, user, now)
    if access.state == "locked":
        return Reservation(False, reason="locked")
    live = LedgerEntry.status != "released"
    if access.state == "trial":
        if kind == "recording":
            if units > get_num(db, "trial_per_recording_min"):
                return Reservation(False, reason="per_recording_cap")
            used = db.scalar(select(func.coalesce(func.sum(LedgerEntry.units), 0)).where(
                LedgerEntry.user_id == user.id, LedgerEntry.kind == "recording", live)) or 0
            if used + units > get_num(db, "trial_total_recording_min"):
                return Reservation(False, reason="recording_cap")
        if kind == "question":
            used = db.scalar(select(func.count()).select_from(LedgerEntry).where(
                LedgerEntry.user_id == user.id, LedgerEntry.kind == "question", live)) or 0
            q_cap = get_num(db, "trial_chat_questions")   # 0 = no cap
            if q_cap and used + 1 > q_cap:
                return Reservation(False, reason="question_cap")
    since = day_start(now)
    # ONE cap for the day across every kind (chat, quiz, cards, the notes review when it lands), so no new
    # feature can quietly add calls the admin did not budget for.
    calls_cap = int(get_num(db, "ai_daily_calls_per_student"))   # 0 = off
    if calls_cap and access.state != "admin":
        calls_today = db.scalar(select(func.count()).select_from(LedgerEntry).where(
            LedgerEntry.user_id == user.id, LedgerEntry.created_at >= since, live, LedgerEntry.cache_hit.is_(False))) or 0
        if calls_today + 1 > calls_cap:
            _note_rejection(db, user, "daily_calls")
            return Reservation(False, reason="daily_calls")
    # A reservation is committed before the network call, so a process that dies mid-call leaves one behind at its
    # estimated price. Counting those forever is how a free student's money cap filled up with money nobody spent:
    # only settled entries, or reservations from the last few minutes, count against a money cap.
    money_live = and_(live, or_(LedgerEntry.status == "done", LedgerEntry.created_at >= now - RESERVATION_TTL))
    glob = db.scalar(select(func.coalesce(func.sum(LedgerEntry.cost_usd), 0)).where(LedgerEntry.created_at >= since, money_live)) or 0
    # 0 = no paid spending at all, not "no cap": a call that costs nothing (the free tier) still passes, a call that
    # would cost money does not. A missing or unreadable setting reads as 0 - the narrowest reading, never the widest.
    try:
        g_cap = get_num(db, "daily_global_budget_usd")
    except Exception:  # noqa: BLE001
        g_cap = 0.0
    if est_cost > 0 and glob + est_cost > g_cap + 1e-9:
        _note_rejection(db, user, "daily_global")
        return Reservation(False, reason="daily_global")
    if est_cost > 0:
        # A daily ceiling does not bound a month: 30 days under the daily cap is still a bill nobody approved.
        try:
            m_cap = get_num(db, "monthly_global_budget_usd")
        except Exception:  # noqa: BLE001
            m_cap = 0.0
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent_month = db.scalar(select(func.coalesce(func.sum(LedgerEntry.cost_usd), 0)).where(
            LedgerEntry.created_at >= month_start, money_live)) or 0
        if spent_month + est_cost > m_cap + 1e-9:
            _note_rejection(db, user, "monthly_global")
            return Reservation(False, reason="monthly_global")
    g_req = int(get_num(db, "ai_daily_requests_global"))
    if g_req and (db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.created_at >= since, live, LedgerEntry.cache_hit.is_(False))) or 0) + 1 > g_req:
        return Reservation(False, reason="daily_global_requests")
    if access.state != "admin":
        lim = user.ai_limits or {}
        if lim.get("blocked"):
            return Reservation(False, reason="ai_blocked")
        max_req = int(lim.get("requests") or get_num(db, "ai_daily_requests_per_student"))   # 0 = no limit
        max_tok = int(lim.get("tokens") or get_num(db, "ai_daily_tokens_per_student"))
        base = (LedgerEntry.user_id == user.id, LedgerEntry.created_at >= since, live, LedgerEntry.cache_hit.is_(False))
        if max_req and (db.scalar(select(func.count()).select_from(LedgerEntry).where(*base)) or 0) + 1 > max_req:
            return Reservation(False, reason="daily_requests")
        if max_tok and (db.scalar(select(func.coalesce(func.sum(LedgerEntry.tokens_in + LedgerEntry.tokens_out), 0)).where(*base)) or 0) >= max_tok:
            return Reservation(False, reason="daily_tokens")
        mine = db.scalar(select(func.coalesce(func.sum(LedgerEntry.cost_usd), 0)).where(
            LedgerEntry.user_id == user.id, LedgerEntry.created_at >= since, money_live)) or 0
        try:
            u_cap = get_num(db, "user_daily_budget_usd")   # 0 = no paid spending for this student; missing = 0
        except Exception:  # noqa: BLE001
            u_cap = 0.0
        if est_cost > 0 and mine + est_cost > u_cap + 1e-9:
            _note_rejection(db, user, "daily_user")
            return Reservation(False, reason="daily_user")
        hour_cap = int(get_num(db, "ai_hourly_requests_per_student"))   # 0 = no cap
        if hour_cap:
            # Only calls the student actually asked for. Processing their lecture is our work, not their usage:
            # it must not eat the hourly allowance they then need for questions.
            used_h = db.scalar(select(func.count()).select_from(LedgerEntry).where(
                LedgerEntry.user_id == user.id, LedgerEntry.created_at >= now - timedelta(hours=1), live,
                LedgerEntry.cache_hit.is_(False), LedgerEntry.source == "user")) or 0
            if used_h + 1 > hour_cap:
                return Reservation(False, reason="hourly_requests")
    entry = LedgerEntry(user_id=user.id, run_id=run_id, kind=kind, units=units, cost_usd=est_cost,
                        idem_key=idem_key, status="reserved", created_at=now, source=source)
    db.add(entry)
    db.flush()
    return Reservation(True, entry.id)


def finalize(db: Session, entry_id: int, cost: float, provider: str, model: str, tokens_in: int, tokens_out: int,
             cache_hit: bool = False) -> None:
    e = db.get(LedgerEntry, entry_id)
    assert e is not None
    e.status, e.cost_usd, e.provider, e.model = "done", cost, provider, model
    e.tokens_in, e.tokens_out, e.cache_hit = tokens_in, tokens_out, cache_hit
    db.flush()


def release(db: Session, entry_id: int) -> None:
    e = db.get(LedgerEntry, entry_id)
    if e:
        e.status = "released"
        db.flush()


def record_cache_hit(db: Session, user: User, kind: str, run_id: int | None) -> None:
    db.add(LedgerEntry(user_id=user.id, run_id=run_id, kind=kind, status="done", cache_hit=True, cost_usd=0))
    db.flush()


def usage_today(db: Session, user: User, now: datetime | None = None) -> dict:
    """What the student may see about his own AI use today: used vs limit, when it resets, and how many answers the shared cache gave him free."""
    now = now or datetime.now(timezone.utc)
    since = day_start(now)
    lim = user.ai_limits or {}
    live = LedgerEntry.status != "released"
    mine = (LedgerEntry.user_id == user.id, LedgerEntry.created_at >= since, live)
    used_req = db.scalar(select(func.count()).select_from(LedgerEntry).where(*mine, LedgerEntry.cache_hit.is_(False))) or 0
    used_tok = db.scalar(select(func.coalesce(func.sum(LedgerEntry.tokens_in + LedgerEntry.tokens_out), 0)).where(*mine, LedgerEntry.cache_hit.is_(False))) or 0
    free = db.scalar(select(func.count()).select_from(LedgerEntry).where(*mine, LedgerEntry.cache_hit.is_(True))) or 0
    access = get_access(db, user, now)
    max_req = 0 if access.state == "admin" else int(lim.get("requests") or get_num(db, "ai_daily_requests_per_student"))
    max_tok = 0 if access.state == "admin" else int(lim.get("tokens") or get_num(db, "ai_daily_tokens_per_student"))
    trial_left = None
    if access.state == "trial":
        q = db.scalar(select(func.count()).select_from(LedgerEntry).where(LedgerEntry.user_id == user.id, LedgerEntry.kind == "question", live)) or 0
        cap = int(get_num(db, "trial_chat_questions"))   # 0 = no cap: nothing to count down, so do not show a zero
        trial_left = max(0, cap - q) if cap else None
    reset = next_day_start(now)
    return {"requests_used": used_req, "requests_limit": max_req or None, "tokens_used": int(used_tok), "tokens_limit": max_tok or None,
            "blocked": bool(lim.get("blocked")) and access.state != "admin", "trial_questions_left": trial_left, "answers_from_cache_today": free,
            "resets_at": reset.isoformat(timespec="minutes"), "ai_enabled": get_setting(db, "ai_enabled") == "1"}
