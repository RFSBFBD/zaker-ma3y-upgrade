"""Admin suggestions: the system looks at its own error log, provider failures, ratings and abstain rate and proposes fixes.
It never changes anything by itself: each suggestion with an action needs the admin's button. Only counts are used, never a student's text."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from ..models import AiCallLog, AiProviderRow, AuditLog, ChatMessage, ErrorLog, QaCache, User
from .deps import admin_user, get_db

router = APIRouter(prefix="/api/admin")


@router.get("/suggestions")
def suggestions(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(days=7)
    out: list[dict] = []
    rows = db.execute(select(AiCallLog.provider, func.count(), func.sum(func.cast(AiCallLog.ok, Integer)))
                      .where(AiCallLog.created_at >= since).group_by(AiCallLog.provider)).all()
    for name, total, ok in rows:
        failed = total - int(ok or 0)
        pr = db.scalar(select(AiProviderRow).where(AiProviderRow.name == name))
        if total >= 5 and failed / total >= 0.3 and pr and pr.enabled and pr.role != "none":
            out.append({"code": "provider_failing", "level": "warn", "provider": name, "failed": failed, "total": total,
                        "text": f"المزود {name} فشل {failed} من {total} طلب آخر 7 أيام. اقتراح: نزّل أولويته عشان الطلبات تروح لمزود تاني الأول.",
                        "action": {"type": "demote_provider", "provider_id": pr.id, "label": "نزّل الأولوية"}})
    msgs = db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.role == "assistant", ChatMessage.created_at >= since)) or 0
    abst = db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.role == "assistant", ChatMessage.abstained.is_(True), ChatMessage.created_at >= since)) or 0
    if msgs >= 10 and abst / msgs >= 0.4:
        out.append({"code": "many_abstains", "level": "warn", "text": f"{abst} من {msgs} إجابة آخر 7 أيام كانت 'مش لاقي الإجابة'. ممكن المحاضرات قصيرة أو الأسئلة خارجها. راجع جودة الاستخراج (أرقام بس، من غير محتوى الطلاب).", "action": None})
    flagged = db.scalar(select(func.count()).select_from(QaCache).where(QaCache.flagged.is_(True))) or 0
    if flagged:
        out.append({"code": "bad_rated_answers", "level": "info", "text": f"{flagged} إجابة متخزنة اتقيّمت وحشة وبطّلت تتعاد. الأدمن مش بيشوف محتوى محاضرات الطلاب، فالإجابات دي بتتصلح لما الطالب يسأل تاني.", "action": None})
    for e in db.scalars(select(ErrorLog).where(ErrorLog.status == "open", ErrorLog.count >= 3).order_by(ErrorLog.count.desc()).limit(10)):
        out.append({"code": "recurring_problem", "level": "warn", "error_id": e.id, "text": f"مشكلة متكررة ({e.source}/{e.code}) {e.count} مرات. افتح سجل المشاكل.", "action": None})
    served = db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.role == "assistant", ChatMessage.served_from_cache.is_(True), ChatMessage.created_at >= since)) or 0
    if msgs >= 10:
        out.append({"code": "cache_savings", "level": "info", "text": f"{served} من {msgs} إجابة آخر 7 أيام اتجاوبت من الإجابات المخزنة والمكتبة من غير أي استهلاك AI.", "action": None})
    return out


class ApplyBody(BaseModel):
    action: str
    provider_id: int | None = None


@router.post("/suggestions/apply")
def apply(body: ApplyBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    if body.action != "demote_provider" or not body.provider_id:
        raise HTTPException(422, "unknown_action")
    p = db.get(AiProviderRow, body.provider_id)
    if not p:
        raise HTTPException(404, "not_found")
    p.priority = min(1000, (p.priority or 100) + 50)
    if p.role == "primary":
        p.role = "fallback"       # a primary is always tried first, so demoting it means it becomes an ordinary fallback
    db.add(AuditLog(actor_id=admin.id, action="suggestion_demote_provider", detail={"id": p.id, "priority": p.priority}))
    return {"ok": True, "priority": p.priority}
