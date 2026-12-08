"""Medical knowledge base: the admin's approved reference sources, and the sourced answer a student gets.

Admin routes add a source, preview it, publish it (only then can it be quoted) and retire it. Student routes list
what references exist for their faculty and ask a question that must be answered with a reference on every
sentence. Nothing here pools one student's content into another's: a student's lecture stays private, and the
library is the admin's licensed material only.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.security import rate_limit
from ..knowledge import grounding, licences as licence_mod, retrieve, sources as kb, training
from ..learning import intent as intents, lang as lang_mod
from ..models import AgentStep, AuditLog, ChatMessage, Lecture, User
from ..orchestration import registry
from ..orchestration.agent import run_goal
from ..orchestration.provider import get_provider
from .deps import admin_user, current_user, get_db
from .student import require_ai

router = APIRouter(prefix="/api")

KB_LABEL = "كل جملة هنا مسنودة بمرجعها اللي تحتها. اللي مش في محتواك ولا في المصادر دي مش هتلاقيه في الإجابة."


class SourceBody(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=200, max_length=kb.MAX_SOURCE_CHARS)
    licence: str = Field(min_length=2, max_length=40)
    attribution: str = Field(min_length=5, max_length=500)
    url: str = Field(default="", max_length=400)
    authors: str = Field(default="", max_length=500)
    publisher: str = Field(default="", max_length=200)
    edition: str = Field(default="", max_length=60)
    year: int | None = None
    language: str = "ar"
    kind: str = "textbook"
    faculties: list[str] = ["*"]
    subjects: list[str] = []
    notes: str = Field(default="", max_length=2000)


class ConsentBody(BaseModel):
    allow: bool


class SourcedAskBody(BaseModel):
    question: str
    request_id: str
    lang: str | None = None
    depth: str = "normal"


def _code(e: kb.SourceError) -> HTTPException:
    return HTTPException(422, {"code": e.code, "message": SOURCE_ERROR_AR.get(e.code, "مش قادر أضيف المصدر ده.")})


SOURCE_ERROR_AR = {
    "licence_not_allowed": "الترخيص ده مش مسموح. المسموح: CC0، ملكية عامة، CC BY، CC BY-SA.",
    "bad_title": "اكتب اسم للمصدر من 3 لـ 200 حرف.",
    "bad_attribution": "لازم سطر نسبة للمؤلف أو الناشر (5 حروف على الأقل).",
    "bad_url": "لينك المصدر لازم يبدأ بـ https.",
    "bad_language": "لغة المصدر لازم تكون ar أو en.",
    "bad_kind": "نوع المصدر مش معروف.",
    "bad_year": "سنة النشر مش منطقية.",
    "bad_text_length": "نص المصدر لازم يكون بين 200 حرف و400 ألف حرف.",
    "bad_faculty": "كلية غير معروفة في قائمة الكليات.",
    "duplicate_source": "المصدر ده مضاف قبل كده بنفس النص.",
    "empty_after_chunking": "النص ده مش فيه محتوى يتقسم.",
    "not_found": "المصدر مش موجود.",
    "empty_source": "المصدر مش فيه مقاطع.",
}


# ---------------------------------------------------------------- consent (off by default, per student)
CONSENT_LABEL = "اسمح إن محتواك يساعد في تحسين المنصة"
CONSENT_EXPLAIN = ("الاختيار ده مقفول افتراضيًا، وبيتفعّل بموافقتك بس. لو فعّلته، إجاباتك اللي قيّمتها بإنها مفيدة ممكن تساعد في تحسين أسلوب المنصة. "
                   "محتوى محاضراتك بيتستخدم في الإجابة والاسترجاع بس، ومش بيتحول لداتا تدريب غير لو فعّلت الاختيار ده، "
                   "وتقدر توقفه في أي وقت.")


@router.get("/account/ai-training-consent")
def get_consent(user: User = Depends(current_user)) -> dict:
    return {"allow": training.consent_on(user), "label": CONSENT_LABEL, "explain": CONSENT_EXPLAIN}


@router.put("/account/ai-training-consent")
def set_consent(body: ConsentBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """The only switch that can put a student's own content into a training set. Stored, and off until they say yes."""
    training.set_consent(db, user, body.allow)
    db.add(AuditLog(actor_id=user.id, action="ai_training_consent", detail={"allow": bool(body.allow)}))
    db.commit()
    return {"allow": training.consent_on(user), "label": CONSENT_LABEL, "explain": CONSENT_EXPLAIN}


# ---------------------------------------------------------------- admin: the library
@router.get("/admin/knowledge/sources")
def admin_sources(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    return {"sources": kb.admin_list(db), "licences": {k: v["ar"] for k, v in licence_mod.ALLOWED.items()}}


@router.post("/admin/knowledge/sources", status_code=201)
def add_source(body: SourceBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Register a reference. It is split into chunks and stored as a DRAFT: no student can be answered from it yet."""
    try:
        src = kb.create_source(db, admin, **body.model_dump())
    except kb.SourceError as e:
        raise _code(e)
    db.add(AuditLog(actor_id=admin.id, action="medical_source_added", detail={"id": src.id, "title": src.title, "licence": src.licence}))
    db.commit()
    return {"id": src.id, "title": src.title, "status": src.status, "chunks": src.chunks, "chars": src.chars}


@router.get("/admin/knowledge/sources/{source_id}")
def source_preview(source_id: int, limit: int = 5, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    try:
        return kb.preview(db, source_id, max(1, min(limit, 20)))
    except kb.SourceError as e:
        raise _code(e)


@router.post("/admin/knowledge/sources/{source_id}/publish")
def publish_source(source_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Only a published source can be quoted to a student. Publishing records who reviewed it."""
    try:
        src = kb.publish(db, admin, source_id)
    except kb.SourceError as e:
        raise _code(e)
    db.add(AuditLog(actor_id=admin.id, action="medical_source_published", detail={"id": src.id, "title": src.title}))
    db.commit()
    return {"id": src.id, "status": src.status, "chunks": src.chunks}


@router.post("/admin/knowledge/sources/{source_id}/retire")
def retire_source(source_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Retire instead of delete: answers already given still point at these chunks."""
    try:
        src = kb.retire(db, source_id)
    except kb.SourceError as e:
        raise _code(e)
    db.add(AuditLog(actor_id=admin.id, action="medical_source_retired", detail={"id": src.id}))
    db.commit()
    return {"id": src.id, "status": src.status}


@router.get("/admin/knowledge/search")
def admin_search(q: str, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """What would retrieval hand the model for this question, and with which credit line. No model call."""
    q = (q or "").strip()
    if len(q) < 2:
        raise HTTPException(422, "bad_query")
    hits = retrieve.hybrid(db, q, admin.faculty_id, 6)
    return {"hits": [{"source_id": h.source_id, "chunk": h.n, "title": h.title, "page": h.page, "heading": h.heading,
                      "licence": h.licence, "score": h.score, "text": h.text[:400]} for h in hits]}


# ---------------------------------------------------------------- student: what exists, and a sourced answer
@router.get("/knowledge/catalogue")
def catalogue(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return {"sources": kb.student_catalogue(db, user.faculty_id), "label": KB_LABEL}


@router.post("/lectures/{lecture_id}/ask-sourced")
def ask_sourced(lecture_id: int, body: SourcedAskBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    """Answer from the student's own content plus the approved library, with a reference on every sentence.
    When neither supports the question the answer abstains and says so in plain words."""
    if not rate_limit(db, f"ask:{user.id}", 30, 60):
        db.commit()
        raise HTTPException(429, "rate_limited")
    q = body.question.strip()
    if not 2 <= len(q) <= 600:
        raise HTTPException(422, "question_length")
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    intent = intents.classify(q)
    run = run_goal(db, registry.resolve(db, "qa", get_provider), user, "answer_sourced",
                   f"asks:{user.id}:{lecture_id}:{body.request_id[:60]}", lecture_id,
                   {"question": q, "intent": intent, "lang": lang_mod.clean(body.lang), "depth": body.depth if body.depth in ("beginner", "normal", "advanced") else "normal"})
    if run.status == "failed":
        from .student import _run_failed
        _run_failed(db, user, run)
    last = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)).one()
    grounding_payload = last.grounding or {}
    return {"id": last.id, "content": last.content, "cites": last.cites or [], "abstained": last.abstained, "intent": intent,
            "label": KB_LABEL if not last.abstained else grounding.NO_SUPPORT_TEXT,
            "sentences": grounding_payload.get("sentences", []), "sources": grounding_payload.get("sources", []),
            "terms": grounding_payload.get("terms", []), "dropped": grounding_payload.get("dropped", 0)}

@router.post("/lectures/{lecture_id}/messages/{message_id}/simplify")
def simplify_answer(lecture_id: int, message_id: int, lang: str = "", db: Session = Depends(get_db),
                    user: User = Depends(require_ai)) -> dict:
    """«بسّطها أكتر»: the same answer in plainer words, over the same references, checked sentence by sentence.

    Nothing new is searched. The simplified answer is saved under the answer it simplifies, so the chat keeps one
    question and its follow-ups, and an answer that cannot stay supported abstains instead of guessing."""
    if not rate_limit(db, f"simplify:{user.id}", 20, 60):
        db.commit()
        raise HTTPException(429, "rate_limited")
    msg = db.get(ChatMessage, message_id)
    if not msg or msg.lecture_id != lecture_id or msg.user_id != user.id or msg.role != "assistant":
        raise HTTPException(404, "not_found")
    stored = msg.grounding or {}
    if not stored.get("sentences"):
        raise HTTPException(422, "not_sourced")
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.status != "ready":
        raise HTTPException(404, "not_found")
    prev_q = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id, ChatMessage.id < msg.id,
                                                 ChatMessage.role == "user").order_by(ChatMessage.id.desc()).limit(1)).first()
    run = run_goal(db, registry.resolve(db, "qa", get_provider), user, "simplify_sourced",
                   f"simplify:{user.id}:{message_id}", lecture_id,
                   {"question": (prev_q.content if prev_q else "")[:600], "previous": stored["sentences"],
                    "stored_sources": stored.get("sources") or [], "intent": "simplify", "depth": "beginner",
                    "lang": lang_mod.clean(lang), "message_id": message_id})
    if run.status == "abstained":
        return {"id": 0, "content": grounding.NO_SUPPORT_TEXT, "cites": [], "abstained": True,
                "label": grounding.NO_SUPPORT_TEXT, "sentences": [], "sources": [], "terms": [], "dropped": 0}
    step = db.scalars(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.tool == "persist_simplify")
                      .order_by(AgentStep.idx.desc()).limit(1)).first()
    result = (step.output or {}).get("result") if step else None
    if not result:
        raise HTTPException(503, "simplify_unavailable")
    return result
