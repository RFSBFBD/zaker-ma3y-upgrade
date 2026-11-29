"""Admin review of stored answers and the shared reviewed-answer library.
Privacy: the queue only lists answers on lectures OWNED BY AN ADMIN (open-licence source text the admin added himself).
Students' own lectures, questions and answers are never shown here and can never be promoted."""
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import AgentRun, AuditLog, ChatMessage, Lecture, QaCache, QaFeedback, SharedAnswer, User
from .deps import admin_user, current_user, get_db
from .library import LICENSES, NEEDS_CREDIT

router = APIRouter(prefix="/api")


def _admin_cache(db: Session, cid: int) -> QaCache:
    c = db.get(QaCache, cid)
    lec = db.get(Lecture, c.lecture_id) if c else None
    owner = db.get(User, lec.user_id) if lec else None
    if not c or not owner or owner.role != "admin":
        raise HTTPException(404, "not_found")   # same answer for a student's entry: its existence is not revealed
    return c


@router.get("/admin/qa-review")
def queue(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    rows = db.scalars(select(QaCache).join(Lecture, Lecture.id == QaCache.lecture_id).join(User, User.id == Lecture.user_id)
                      .where(User.role == "admin").order_by(QaCache.flagged.desc(), QaCache.reviewed, QaCache.id.desc()).limit(200)).all()
    out = []
    for c in rows:
        msgs = select(ChatMessage.id).where(ChatMessage.cache_id == c.id)
        up = db.scalar(select(func.count()).select_from(QaFeedback).where(QaFeedback.message_id.in_(msgs), QaFeedback.rating == "up")) or 0
        down = db.scalar(select(func.count()).select_from(QaFeedback).where(QaFeedback.message_id.in_(msgs), QaFeedback.rating == "down")) or 0
        out.append({"id": c.id, "lecture_id": c.lecture_id, "question": c.question, "answer": c.answer, "cites": c.cites, "reviewed": c.reviewed,
                    "flagged": c.flagged, "hits": c.hits, "up": up, "down": down})
    return out


class ReviewBody(BaseModel):
    answer: str | None = None


@router.post("/admin/qa-review/{cid}/review")
def review(cid: int, body: ReviewBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Mark as reviewed (optionally with a corrected answer). Reviewed answers are served first and never overwritten by the model."""
    c = _admin_cache(db, cid)
    if body.answer is not None:
        a = body.answer.strip()
        if not 2 <= len(a) <= 4000:
            raise HTTPException(422, "answer_length")
        c.answer = a
    c.reviewed, c.flagged = True, False
    db.add(AuditLog(actor_id=admin.id, action="qa_reviewed", detail={"cache_id": cid, "edited": body.answer is not None}))
    db.commit()
    return {"ok": True}


@router.post("/admin/qa-review/{cid}/reject")
def reject(cid: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Remove a bad stored answer: the next time the question is asked the model answers again, through the gate."""
    c = _admin_cache(db, cid)
    db.delete(c)
    db.add(AuditLog(actor_id=admin.id, action="qa_rejected", detail={"cache_id": cid}))
    db.commit()
    return {"ok": True}


class PromoteBody(BaseModel):
    faculties: list[str]
    license: str
    source_url: str
    attribution: str = ""


@router.post("/admin/qa-review/{cid}/promote", status_code=201)
def promote(cid: int, body: PromoteBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    c = _admin_cache(db, cid)
    if not c.reviewed:
        raise HTTPException(409, "review_first")
    if body.license not in LICENSES:
        raise HTTPException(422, "license_not_allowed")
    if not body.faculties:
        raise HTTPException(422, "faculties_required")
    if not body.source_url.startswith("https://"):
        raise HTTPException(422, "source_url_required")
    if body.license in NEEDS_CREDIT and not body.attribution.strip():
        raise HTTPException(422, "attribution_required")
    sa = SharedAnswer(faculties=body.faculties, question=c.question, answer=c.answer, license=body.license, source_url=body.source_url[:300],
                      attribution=(body.attribution.strip() or LICENSES[body.license])[:500], status="draft", from_cache_id=c.id)
    db.add(sa)
    db.add(AuditLog(actor_id=admin.id, action="qa_promoted_draft", detail={"cache_id": cid}))
    db.commit()
    return {"id": sa.id, "status": sa.status}


@router.get("/admin/shared-answers")
def shared_admin(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    return [{"id": a.id, "question": a.question, "answer": a.answer, "faculties": a.faculties, "license": a.license, "attribution": a.attribution,
             "source_url": a.source_url, "status": a.status} for a in db.scalars(select(SharedAnswer).order_by(SharedAnswer.id.desc()).limit(200))]


@router.post("/admin/shared-answers/{aid}/{action}")
def shared_status(aid: int, action: str, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    a = db.get(SharedAnswer, aid)
    if not a or action not in ("publish", "retire"):
        raise HTTPException(404, "not_found")
    a.status = "published" if action == "publish" else "retired"
    db.add(AuditLog(actor_id=admin.id, action=f"shared_answer_{action}", detail={"id": aid}))
    db.commit()
    return {"id": a.id, "status": a.status}


@router.get("/admin/export/qa.jsonl")
def export_qa(db: Session = Depends(get_db), admin: User = Depends(admin_user)):
    """Admin-triggered export for training or evaluating a local model: ONLY published shared answers (admin-reviewed, open licence, with
    credit). One JSON object per line. No student identity, no student lecture or chat text, no ids of users or lectures."""
    import json
    from fastapi.responses import Response
    rows = db.scalars(select(SharedAnswer).where(SharedAnswer.status == "published").order_by(SharedAnswer.id)).all()
    lines = [json.dumps({"question": r.question, "answer": r.answer, "faculties": r.faculties, "license": r.license,
                         "attribution": r.attribution, "source_url": r.source_url}, ensure_ascii=False) for r in rows]
    db.add(AuditLog(actor_id=admin.id, action="export_qa", detail={"count": len(rows)}))
    db.commit()
    return Response("\n".join(lines) + ("\n" if lines else ""), media_type="application/x-ndjson; charset=utf-8",
                    headers={"content-disposition": "attachment; filename=nibras-qa-export.jsonl", "cache-control": "no-store"})


@router.get("/shared-answers")
def shared_for_students(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    """Published reviewed answers for the student's faculty, with their licence and credit."""
    out = []
    for a in db.scalars(select(SharedAnswer).where(SharedAnswer.status == "published").order_by(SharedAnswer.id.desc()).limit(300)):
        if "*" in a.faculties or user.faculty_id in a.faculties:
            out.append({"id": a.id, "question": a.question, "answer": a.answer, "license": a.license, "attribution": a.attribution, "source_url": a.source_url})
    return out


@router.get("/admin/own-share")
def own_share(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Counts only (no text): how many answers the platform served from its own stored answers versus the model."""
    own = db.scalar(select(func.coalesce(func.sum(QaCache.hits), 0))) or 0
    model = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.goal == "answer", AgentRun.status == "done")) or 0
    total = int(own) + int(model)
    return {"own": int(own), "model": int(model), "share": round(own / total, 3) if total else 0.0}
