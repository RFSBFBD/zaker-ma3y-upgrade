from __future__ import annotations
import re
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..access.service import get_access
from ..core.settings_store import get_num
from ..lectures import service, storage
from ..core.errorlog import FRIENDLY, SYSTEM_CODES, log_error
from ..core import abuse
from ..orchestration import budget as budget_caps
from ..models import ChatMessage, Job, Lecture, Subject, Upload, User
from ..orchestration import budget
from ..orchestration.agent import run_goal
from ..orchestration import registry
from ..orchestration.provider import get_image_provider, get_provider
from .deps import current_user, get_db

router = APIRouter(prefix="/api")

_COUNTER_PREFIX = re.compile(r"^\d{1,3}\s*[-_]+\s*")


def derived_title(filename: str | None) -> str:
    """The title taken from the file name, without the download counter a browser or a download manager puts in
    front of it ("17-same-style-5.txt" is the lecture "same-style-5"). Nothing else is invented: a name that is
    left as it is stays as it is."""
    name = filename or ""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return _COUNTER_PREFIX.sub("", stem).strip() or "محاضرة"


UPLOAD_EXT = {"mp3", "m4a", "aac", "wav", "ogg", "oga", "opus", "weba", "webm", "mp4", "m4v", "mov", "mkv",
              "pdf", "txt", "md", "srt", "vtt", "rtf"}

# An abstain is an answer, not an outage: the generator searched the lecture and found nothing it could ground cards in.
# Showing FRIENDLY here told the student "the platform is down" and invited a retry that repeats the same paid call (issue #26).
NO_CARDS_AR = ("المحاضرة دي مفيهاش تفاصيل كفاية أعمل منها بطاقات عن «{concept}». "
               "جرّب مفهوم تاني من المحاضرة، أو محاضرة فيها شرح أطول.")


# The auto path has no concept to name, so it cannot reuse the sentence above.
NO_CARDS_AUTO_AR = ("المحاضرة دي مفيهاش تفاصيل كفاية أعمل منها بطاقات. "
                    "جرّب محاضرة فيها شرح أطول، أو اكتب مفهوم معيّن.")


def _concept_label(raw: str) -> str:
    """The student's own words, quoted back safely: one line, bounded, without the quotes the sentence itself uses."""
    return " ".join((raw or "").split())[:60].replace("«", "").replace("»", "")


ERROR_AR = {
    "locked": "الحساب مقفول. كلم الإدارة على واتساب عشان يتفتح.",
    "subject_limit": "التجربة بتسمح بمادة واحدة بس. امسح المادة الحالية لو عايز تبدأ غيرها، أو كلم الإدارة لو محتاج مادة تانية.",
    "subject_name": "اكتب اسم المادة.",
    "subject_not_found": "المادة مش موجودة. رجّع للرئيسية واختار مادة تانية.",
    "unsupported_type": "نوع الملف مش مدعوم. المدعوم: صوت، نص، PDF فيه نص، أو صور (JPG, PNG, WebP).",
    "too_many_images": "أقصى عدد صور في المرة الواحدة 10.",
    "per_recording_cap": "التسجيل أطول من الحد المسموح في التجربة. قسّمه لأجزاء أقصر.",
    "file_too_large": "الملف أكبر من الحد المسموح للملف الواحد. قسّمه لأجزاء أصغر وارفعهم واحد واحد.",
    "quota_full": "مساحتك امتلأت. امسح محاضرات قديمة.",
    "temp_quota": "في ملفات تانية لسه بتتحول. استنى لحد ما تخلص.",
    "image_content_not_converted": "الملف فيه صور أو صفحات من غير نص ومش هيتحول بالكامل. وافق على فقد الصور لو عايز تكمّل.",
    "no_text_layer": "الـPDF ده صور بس من غير نص ومفيش OCR دلوقتي. حوّل صفحاته لصور وارفعها، أو ارفع نسخة فيها نص.",
    "pdf_unreadable": "مش قادر أقرأ الـPDF ده. اتأكد إنه مش تالف، أو حوّل صفحاته لصور وارفعها.",
    "pdf_encrypted": "الـPDF ده محمي بكلمة سر. شيل كلمة السر وارفعه تاني.",
    "pdf_too_many_pages": "الـPDF ده كبير أوي (أكتر من 600 صفحة). قسّمه لأجزاء وارفعهم واحد واحد.",
    "pdf_too_much_text": "الـPDF ده فيه نص كتير أوي. قسّمه لأجزاء وارفعهم واحد واحد.",
    "transcript_too_short": "التفريغ طلع قصير جدًا. اتأكد إن الصوت واضح.",
    "quota_exceeded": "المحتوى المحوَّل أكبر من المساحة المتاحة. امسح محاضرات قديمة أو ارفع جزء أصغر.",
    "recording_too_long": "التسجيل أطول من الحد المسموح. قسّمه لأجزاء.",
    "daily_calls": "وصلت للحد اليومي الكلي لاستخدام الذكاء الاصطناعي. جرب بكرة.",
    "duplicate_content": "المحتوى ده (أو شبيه جدًا بيه) موجود عندك في محاضرة تانية. ماتخزّنش تاني ومااتحسبش عليك. امسح المحاولة دي.",
    "similar_content": "المحتوى ده شبه محاضرة تانية عندك. رفعناه عادي، بس خد بالك ممكن يكون نفس المحتوى مرتين.",
    "upload_lost": "الملف الأصلي مش موجود ومقدرناش نكمّل التحويل. ارفع المحاضرة تاني.",
    "lecture_needs_more_calls": "المحاضرة طويلة على معالجة واحدة. هنقسّمها أجزاء ونجهّزها كلها.",
    "lecture_too_long": "المحاضرة أطول من الحد. قسّمها لأجزاء وارفعهم واحد واحد.",
    # The free daily allowance (Cloudflare's 10,000 neurons, reset at 00:00 UTC) is spent: no retry now can help, so the
    # student is told what happened and when it comes back instead of the generic "busy" line.
    "ai_quota_exhausted": "الحد المجاني للذكاء الاصطناعي خلص النهاردة. هيرجع يشتغل تلقائيًا بعد ٢ بالليل تقريبًا، جرّب تاني بعد كده.",
    "provider_error": FRIENDLY,
    "bad_model_output": FRIENDLY,
    "server_busy": FRIENDLY,
    "ai_not_connected": FRIENDLY,
    # Not a busy service: image lectures need an OCR adapter the current provider does not have, so the student
    # gets the real reason and a way forward instead of "the service is busy, try again".
    "ocr_not_supported": "تحويل الصور مش متاح دلوقتي. ارفع PDF فيه نص أو ملف نصي، أو حوّل الصور لنص بنفسك قبل الرفع.",
    "tool_disabled": "الميزة دي مقفولة. كلم الإدارة لو محتاجها.",
    **budget.REASON_AR,
}


def _run_failed(db: Session, user: User, run) -> None:
    """The AI step failed: record it for the admin when it is our side, and tell the student something calm."""
    if (run.error or "") in SYSTEM_CODES:
        log_error(db, user.id, "ai", run.error, "agent run failed", getattr(run, "lecture_id", None))
        db.commit()
    # A usage cap means "too many requests", not a bad request: 429 with the same body the client already reads.
    status = 429 if (run.error or "") in budget_caps.CAP_CODES else 422
    raise HTTPException(status, {"code": run.error, "message": ERROR_AR.get(run.error or "", FRIENDLY)})


def lecture_card(db: Session, lec: Lecture) -> dict:
    return {
        "id": lec.id, "title": lec.title, "subject_id": lec.subject_id, "source": lec.source, "status": lec.status,
        "duration_min": round(lec.duration_min, 1), "error": lec.error, "error_ar": (ERROR_AR.get(lec.error or "", FRIENDLY) if lec.error else None),
        "bytes": lec.md_bytes + lec.pack_bytes, "created_at": lec.created_at.isoformat(),
    }


class SubjectBody(BaseModel):
    name: str


class AskBody(BaseModel):
    question: str
    request_id: str
    lang: str | None = None
    lecture_ids: list[int] = []     # extra lectures (the student's own, ready) to ask over together with this one
    mode: str = "sources"      # sources = lecture only (abstain if not found) | auto = lecture first, then the open web | web = the open web only


def _saved_web(db: Session, user_id: int, q: str) -> ChatMessage | None:
    """The student's OWN earlier web answer that they rated useful (👍) for a very similar question. Never another student's."""
    from ..models import QaFeedback
    from ..orchestration.study import tokenize
    from ..learning.qa_cache import _sim, NEAR
    qt = tokenize(q)
    rows = db.scalars(select(ChatMessage).join(QaFeedback, QaFeedback.message_id == ChatMessage.id).where(
        QaFeedback.user_id == user_id, QaFeedback.rating == "up", ChatMessage.user_id == user_id, ChatMessage.source == "web", ChatMessage.abstained.is_(False)
    ).order_by(ChatMessage.id.desc()).limit(50)).all()
    for m in rows:
        prev = db.scalar(select(ChatMessage).where(ChatMessage.lecture_id == m.lecture_id, ChatMessage.id < m.id, ChatMessage.role == "user").order_by(ChatMessage.id.desc()).limit(1))
        if prev and _sim(qt, tokenize(prev.content)) >= NEAR:
            return m
    return None


def _web_payload(m: ChatMessage) -> dict:
    from ..orchestration.agent import WEB_LABEL
    return {"id": m.id, "role": "assistant", "content": m.content, "cites": [], "abstained": m.abstained, "source": "web",
            "label": WEB_LABEL, "web_sources": m.web_sources or []}


def _ask_web(db: Session, user: User, lec: Lecture, q: str, rid: str) -> dict:
    """Outside mode: free open-source lookup (Wikipedia), answer only from the fetched passages, labelled external with URLs."""
    saved = _saved_web(db, user.id, q)
    if saved:       # the student's own approved answer: no web call, no model call
        db.add(ChatMessage(lecture_id=lec.id, user_id=user.id, role="user", content=q))
        m = ChatMessage(lecture_id=lec.id, user_id=user.id, role="assistant", content=saved.content, source="web", web_sources=saved.web_sources, served_from_cache=True)
        db.add(m); db.commit()
        return {**_web_payload(m), "saved": True}
    run = run_goal(db, registry.resolve(db, "explain", get_provider, user_id=user.id), user, "web", f"web:{user.id}:{lec.id}:{rid[:60]}", lec.id, {"question": q})
    if run.status == "failed":
        _run_failed(db, user, run)
    last = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lec.id).order_by(ChatMessage.id.desc()).limit(1)).one()
    return _web_payload(last)



def require_ai(db: Session = Depends(get_db), user: User = Depends(current_user)) -> User:
    """A locked account keeps its saved content readable but gets no AI work. The student page closes these controls too;
    this is the check that actually holds when a request is sent straight to the API."""
    if get_access(db, user).state == "locked":
        raise HTTPException(403, "account_locked")
    return user


@router.get("/subjects")
def subjects(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    return [{"id": s.id, "name": s.name} for s in db.scalars(select(Subject).where(Subject.user_id == user.id).order_by(Subject.id))]


@router.post("/subjects", status_code=201)
def add_subject(body: SubjectBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    try:
        s = service.create_subject(db, user, body.name)
    except service.IngestError as e:
        raise HTTPException(422, ERROR_AR.get(e.code, e.code))
    return {"id": s.id, "name": s.name}


@router.get("/lectures")
def lectures(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    return [lecture_card(db, l) for l in db.scalars(select(Lecture).where(Lecture.user_id == user.id).order_by(Lecture.id.desc()))]


@router.post("/lectures", status_code=201)
async def upload(request: Request, subject_id: int = Form(...), title: str = Form(""), accept_loss: bool = Form(False),
                 file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    abuse.limit_or_429(db, user, "upload", 20, 3600)
    # A file whose extension is not on the list is refused before anything is stored or recorded: sniffing alone classified
    # an .exe as "text" (no null bytes in the first 4 KB), so it was accepted and then failed later with a confusing reason.
    name = (file.filename or "").strip()
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext and ext not in UPLOAD_EXT:
        raise HTTPException(422, {"code": "unsupported_type", "message": ERROR_AR["unsupported_type"]})
    limit = int(get_num(db, "max_upload_mb") * storage.MB)
    sp = await storage.spool_upload(file, limit)        # streamed to disk in 1 MB pieces, never the whole file in RAM
    try:
        lec, new = service.ingest_spooled(db, user, subject_id, title or derived_title(file.filename), sp, accept_loss)
    except service.IngestError as e:
        raise HTTPException(422, {"code": e.code, "message": ERROR_AR.get(e.code, e.code)})
    out = {**lecture_card(db, lec), "new": new}
    if not new:
        out["duplicate"] = True
        out["duplicate_ar"] = "نفس الملف ده اترفع قبل كده، فمارفعناهوش تاني ومااتحسبش عليك."
    return out


@router.post("/lectures/images", status_code=201)
async def upload_images(subject_id: int = Form(...), title: str = Form(""), accept_loss: bool = Form(False),
                        files: list[UploadFile] = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    abuse.limit_or_429(db, user, "upload", 20, 3600)
    if len(files) > service.MAX_IMAGES:
        raise HTTPException(422, {"code": "too_many_images", "message": ERROR_AR["too_many_images"]})
    limit = int(get_num(db, "max_upload_mb") * storage.MB)
    per_photo = min(limit, 15 * storage.MB)        # a photo is never bigger than this: bounds memory for up to 10 files
    data = [await f.read(per_photo + 1) for f in files]
    try:
        lec, new = service.ingest_images(db, user, subject_id, title, data, accept_loss)
    except service.IngestError as e:
        raise HTTPException(422, {"code": e.code, "message": ERROR_AR.get(e.code, e.code)})
    out = {**lecture_card(db, lec), "new": new}
    if not new:
        out["duplicate"] = True
        out["duplicate_ar"] = "الصور دي اترفعت قبل كده، فمارفعناهاش تاني ومااتحسبتش عليك."
    return out


@router.get("/lectures/{lecture_id}")
def lecture(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id:
        raise HTTPException(404, "not_found")
    if service.heal_one(db, lec):   # opening a stuck lecture repairs it now instead of waiting for the cron tick
        db.refresh(lec)
    from ..models import QaFeedback
    my = {f.message_id: f.rating for f in db.scalars(select(QaFeedback).where(QaFeedback.user_id == user.id))}
    from ..orchestration.study import condense_map, segment_transcript, segment_time, keywords
    # The map is drawn as the student studies it: numbered list items folded into their topic, so the picture and the
    # progress list show the same units (the stored map keeps every node, nothing is rewritten here).
    pack = lec.pack
    if isinstance(pack, dict) and isinstance(pack.get("map"), dict):
        pack = {**pack, "map": {**pack["map"], "nodes": condense_map(pack["map"].get("nodes") or [], pack["map"].get("root") or "")}}
    segs = [{"n": x.n, "text": x.text, "t": segment_time(x.text)} for x in segment_transcript(lec.transcript or "")]
    return {**lecture_card(db, lec), "pack": pack, "transcript": lec.transcript, "segments": segs, "keywords": keywords(lec.transcript or ""),
            "chat": [{"id": m.id, "role": m.role, "content": m.content, "cites": m.cites or [], "abstained": m.abstained, "source": m.source, "web_sources": m.web_sources or [], "cite_refs": m.cite_refs or [], "cached": bool(m.served_from_cache), "rating": my.get(m.id)}
                     for m in db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lec.id, ChatMessage.thread_id.is_(None) if not lec.active_thread_id else ChatMessage.thread_id == lec.active_thread_id).order_by(ChatMessage.id))]}


@router.post("/lectures/{lecture_id}/retry")
def retry(lecture_id: int, accept_loss: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    if not service.retry_lecture(db, user, lecture_id, accept_loss):
        raise HTTPException(409, "cannot_retry")
    return {"ok": True}


@router.delete("/lectures/{lecture_id}", status_code=204)
def delete(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    if not storage.delete_lecture(db, user, lecture_id):
        raise HTTPException(404, "not_found")


@router.post("/lectures/{lecture_id}/ask-external")
def ask_external(lecture_id: int, body: AskBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    """Opt-in: the student asks for a general-knowledge answer after the lecture could not support one. Always labelled as external,
    never cited, never mixed with lecture answers. Costs one AI question."""
    from ..orchestration.agent import EXTERNAL_LABEL
    abuse.limit_or_429(db, user, "ask", 30, 60)
    q = body.question.strip()
    if not 2 <= len(q) <= 600:
        raise HTTPException(422, "bad_question")
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    before = db.scalar(select(ChatMessage.id).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)) or 0
    run = run_goal(db, registry.resolve(db, "explain", get_provider, user_id=user.id), user, "external", f"ext:{user.id}:{lecture_id}:{body.request_id[:60]}", lecture_id, {"question": q})
    if run.status != "done":
        _run_failed(db, user, run)
    last = db.scalar(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id, ChatMessage.id > before, ChatMessage.role == "assistant").order_by(ChatMessage.id.desc()).limit(1))
    if last is None:
        raise HTTPException(409, "retry_with_new_request_id")
    return {"id": last.id, "role": "assistant", "content": last.content, "cites": [], "abstained": False, "source": "external", "label": EXTERNAL_LABEL}


@router.post("/lectures/{lecture_id}/ask")
def ask(lecture_id: int, body: AskBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    abuse.limit_or_429(db, user, "ask", 30, 60)
    q = body.question.strip()
    if not 2 <= len(q) <= 600:
        raise HTTPException(422, "question_length")
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    from ..learning import adaptive, intent as intents, mastery as mastery_mod, lang as lang_mod
    intent = intents.classify(q)
    # the same pin run_goal applies, so the stored answer is cached under the language the student actually gets
    lang = lang_mod.resolve(body.lang, q, lec.transcript or "", intent)
    if intent == "quiz_me":  # no model call: route to the adaptive quiz on the weakest concept
        nxt = adaptive.next_concept(mastery_mod.progress(db, user.id, lec)["items"])
        if not nxt:
            raise HTTPException(422, {"code": "no_concepts", "message": "مفيش مفاهيم في المحاضرة دي لسه. استنى تجهيز المحاضرة يخلص، أو ارفع محاضرة فيها شرح."})
        return {"id": 0, "content": "تمام، هنختبرك على المفهوم ده.", "cites": [], "abstained": False, "intent": "quiz_me", "action": "quiz", "concept": nxt["concept"]}
    if body.mode == "web":
        return _ask_web(db, user, lec, q, body.request_id)
    extra = list(dict.fromkeys(i for i in body.lecture_ids if i != lecture_id))[:4]
    if extra:       # only the student's own ready lectures; anything else is refused, never silently dropped
        owned = {x.id for x in db.scalars(select(Lecture).where(Lecture.id.in_(extra), Lecture.user_id == user.id, Lecture.status == "ready"))}
        if owned != set(extra):
            raise HTTPException(404, "not_found")
        run = run_goal(db, registry.resolve(db, "qa", get_provider, user_id=user.id), user, "answer", f"askm:{user.id}:{lecture_id}:{body.request_id[:60]}", lecture_id,
                       {"question": q, "intent": intent, "lang": lang, "extra_lectures": extra})
        if run.status == "failed":
            _run_failed(db, user, run)
        last = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)).one()
        return {"id": last.id, "content": last.content, "cites": last.cites or [], "cite_refs": last.cite_refs or [], "abstained": last.abstained, "intent": intent}
    from ..learning import qa_cache
    hit = qa_cache.lookup(db, lecture_id, qa_cache.key_for(q, intent, lang))
    if hit:     # answered by the platform's own stored, gate-checked answer: no model call, no question charged
        m = qa_cache.serve(db, lec, user.id, q, hit)
        db.commit()
        return {"id": m.id, "content": m.content, "cites": m.cites or [], "abstained": False, "intent": intent, "cached": True, "reviewed": hit.reviewed}
    near = qa_cache.lookup_near(db, lecture_id, q, intent)      # deep search: a reworded question already answered for this lecture
    if near:
        m = qa_cache.serve(db, lec, user.id, q, near)
        db.commit()
        return {"id": m.id, "content": m.content, "cites": m.cites or [], "abstained": False, "intent": intent, "cached": True, "reviewed": near.reviewed}
    sh = qa_cache.lookup_shared(db, user.faculty_id, q)          # then the published, reviewed, open-licence library
    if sh:
        m = qa_cache.serve_shared(db, lec, user.id, q, sh)
        db.commit()
        return {"id": m.id, "content": m.content, "cites": [], "abstained": False, "intent": intent, "cached": True, "reviewed": True, "source": "library"}
    before = db.scalar(select(func.max(ChatMessage.id)).where(ChatMessage.lecture_id == lecture_id)) or 0
    run = run_goal(db, registry.resolve(db, "qa", get_provider, user_id=user.id), user, "answer", f"ask:{user.id}:{lecture_id}:{body.request_id[:60]}", lecture_id, {"question": q, "intent": intent, "lang": lang})
    if run.status == "failed":
        _run_failed(db, user, run)
    last = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)).one()
    if last.abstained and body.mode == "auto":     # not in the lecture: drop the "not found" pair and look outside (labelled, with URLs)
        for m in db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id, ChatMessage.id > before)).all():
            db.delete(m)
        db.commit()
        return _ask_web(db, user, lec, q, body.request_id)
    return {"id": last.id, "content": last.content, "cites": last.cites or [], "abstained": last.abstained, "intent": intent}


class FeedbackBody(BaseModel):
    rating: str
    reason: str = ""


@router.post("/messages/{message_id}/feedback")
def message_feedback(message_id: int, body: FeedbackBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Thumbs on an answer. A thumbs-down on a stored answer stops it being served again (until an admin reviews it, if the
    lecture is admin-owned). Feedback is the student's own and only counted, never shown with his text to anyone else."""
    from ..models import QaCache, QaFeedback
    if body.rating not in ("up", "down") or body.reason not in ("", "wrong", "unclear"):
        raise HTTPException(422, "bad_feedback")
    m = db.get(ChatMessage, message_id)
    if not m or m.user_id != user.id or m.role != "assistant" or m.abstained or m.source not in ("lecture", "web", "kb"):
        raise HTTPException(404, "not_found")
    fb = db.scalar(select(QaFeedback).where(QaFeedback.message_id == m.id, QaFeedback.user_id == user.id))
    if fb:
        fb.rating, fb.reason = body.rating, body.reason
    else:
        db.add(QaFeedback(message_id=m.id, user_id=user.id, rating=body.rating, reason=body.reason))
    if m.cache_id:
        c = db.get(QaCache, m.cache_id)
        if c:
            if not c.reviewed:
                c.flagged = body.rating == "down"
    db.commit()
    return {"ok": True, "rating": body.rating}


@router.get("/ai-usage")
def ai_usage(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return budget.usage_today(db, user)


@router.get("/storage")
def storage_info(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    u = storage.usage(db, user.id)
    items = [{"id": l.id, "title": l.title, "bytes": l.md_bytes + l.pack_bytes, "status": l.status} for l in
             db.scalars(select(Lecture).where(Lecture.user_id == user.id).order_by(Lecture.id.desc()))]
    return {**u, "quota_bytes": storage.quota_bytes(db, user), "items": items,
            "note": "الملفات الأصلية بتتمسح بعد ما التحويل يتأكد. بنحتفظ بالنص المحوَّل والملخص بس."}


class MasteryBody(BaseModel):
    concept: str
    correct: bool


@router.get("/lectures/{lecture_id}/progress")
def lecture_progress(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..learning import mastery
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id:
        raise HTTPException(404, "not_found")
    return mastery.progress(db, user.id, lec)


class IllustrationBody(BaseModel):
    concept: str


@router.post("/lectures/{lecture_id}/illustration")
def illustration(lecture_id: int, body: IllustrationBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    if get_image_provider() is None:
        raise HTTPException(503, {"code": "illustrations_unavailable", "message": "الرسومات التوضيحية المولّدة مش متاحة دلوقتي. جرّب تاني بعد شوية."})
    raise HTTPException(501, "not_implemented")  # unreachable until an approved adapter and cost gate exist


@router.get("/lectures/{lecture_id}/next")
def next_step(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..learning import adaptive, mastery as mastery_mod
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    nxt = adaptive.next_concept(mastery_mod.progress(db, user.id, lec)["items"])
    return {"next": nxt and {k: nxt[k] for k in ("concept", "reason", "level", "box")}}


@router.post("/lectures/{lecture_id}/progress")
def record_progress(lecture_id: int, body: MasteryBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..learning import mastery
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id:
        raise HTTPException(404, "not_found")
    try:
        mastery.record(db, user.id, lec, body.concept, body.correct)
    except ValueError:
        raise HTTPException(422, {"code": "unknown_concept", "message": "المفهوم ده مش من مواضيع المحاضرة دي. اختار مفهوم من مواضيع المحاضرة."})
    return mastery.progress(db, user.id, lec)


class QuizBody(BaseModel):
    concept: str
    request_id: str
    qtype: str = "mcq"          # mcq | tf | case
    difficulty: str | None = None   # foundation | application | challenge; default follows the student's mastery
    count: int = 1              # 1..5 questions


class ChoiceBody(BaseModel):
    choice: int


ANCHOR_NOTE = {
    "group": "«{asked}» جزء من موضوع «{anchor}»، فالسؤال والبطاقات على الموضوع كله.",
    "nearest": "مفيش موضوع اسمه «{asked}» في المحاضرة دي، فالسؤال والبطاقات على أقرب موضوع: «{anchor}».",
    "lecture": "مفيش موضوع مخصوص لـ«{asked}» في المحاضرة دي، فالسؤال والبطاقات على المحاضرة عمومًا.",
}

# A student who leaves the concept empty is asking for cards on the whole lecture, so there are no words to quote back.
# Formatting ANCHOR_NOTE with an empty concept produced «» and read like a bug, so the auto path gets its own sentences.
ANCHOR_NOTE_AUTO = {
    "group": "البطاقات على الموضوع كله: «{anchor}».",
    "nearest": "مفيش مفهوم محدد، فالبطاقات على أقرب موضوع في المحاضرة: «{anchor}».",
    "lecture": "مفيش مفهوم محدد، فالبطاقات على المحاضرة كلها.",
}


def _anchor(db: Session, run, asked: str) -> dict:
    """What the question is really about, plus the sentence that tells the student (None when it is the concept itself)."""
    from ..models import AgentStep
    st = db.scalar(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.tool.in_(("retrieve_concept", "retrieve_coverage"))))
    o = (st.output or {}) if st else {}
    anchor, kind = o.get("anchor"), o.get("anchor_kind")
    note = (ANCHOR_NOTE if (asked or "").strip() else ANCHOR_NOTE_AUTO).get(kind or "")
    if note and anchor:
        return {"anchor": anchor, "anchor_kind": kind,
                "note": note.format(asked=asked, anchor=anchor) if "{asked}" in note else note.format(anchor=anchor)}
    return {"anchor": anchor, "anchor_kind": kind, "note": None}


def _public(q) -> dict:
    return {"id": q.id, "concept": q.concept, "question": q.question, "options": q.options}


@router.post("/lectures/{lecture_id}/quiz")
def make_quiz(lecture_id: int, body: QuizBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    from ..models import QuizItem
    abuse.limit_or_429(db, user, "quiz", 20, 60)
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    from ..learning import adaptive
    from ..models import Mastery
    m = db.scalar(select(Mastery).where(Mastery.user_id == user.id, Mastery.lecture_id == lecture_id, Mastery.concept == body.concept))
    from ..learning.modes import DIFFICULTIES, MAX_QUIZ_COUNT, QUIZ_TYPES
    if body.qtype not in QUIZ_TYPES or (body.difficulty is not None and body.difficulty not in DIFFICULTIES) or not 1 <= body.count <= MAX_QUIZ_COUNT:
        raise HTTPException(422, "bad_quiz_options")
    level = body.difficulty or (adaptive.level_for(m.box, m.wrong, m.right) if m else "foundation")
    items = []
    meta = {"anchor": None, "anchor_kind": None, "note": None}
    for i in range(body.count):
        before = db.scalar(select(QuizItem.id).where(QuizItem.lecture_id == lecture_id, QuizItem.user_id == user.id).order_by(QuizItem.id.desc()).limit(1)) or 0
        run = run_goal(db, registry.resolve(db, "quiz", get_provider, user_id=user.id), user, "quiz", f"quiz:{user.id}:{lecture_id}:{body.request_id[:50]}:{i}", lecture_id,
                       {"concept": body.concept, "level": level, "qtype": body.qtype})
        if run.status == "abstained":
            if items:
                break  # keep what was grounded; never pad with ungrounded questions
            # Never "we could not make a question for this concept": the search already widened to the topic and the
            # lecture, so a refusal here is the model failing, and the student reads it as a service hiccup.
            log_error(db, user.id, "ai", "no_grounded_question", "quiz abstained after widening", lecture_id)
            db.commit()
            raise HTTPException(422, {"code": "no_grounded_question", "message": FRIENDLY})
        if run.status != "done":
            if items:
                break
            _run_failed(db, user, run)
        if not items:
            meta = _anchor(db, run, body.concept)
        item = db.scalar(select(QuizItem).where(QuizItem.lecture_id == lecture_id, QuizItem.user_id == user.id, QuizItem.id > before).order_by(QuizItem.id.desc()).limit(1))
        if item:
            items.append(item)
    if body.count == 1:
        return {**_public(items[0]), **meta}
    return {"items": [_public(q) for q in items], "requested": body.count, **meta}


class CardsGenBody(BaseModel):
    concept: str = ""        # empty: make cards for the lecture itself instead of one concept
    request_id: str


@router.post("/lectures/{lecture_id}/flashcards/generate")
def make_cards(lecture_id: int, body: CardsGenBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    """AI cards for one concept of a ready lecture. Counts as one AI question (trial cap, budget, limits). Abstains rather than invent."""
    abuse.limit_or_429(db, user, "cards", 20, 60)
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    concept = (body.concept or "").strip()
    # No concept typed is a different request, not a broken one: the cards cover the lecture instead of one topic.
    goal, args = ("flashcards", {"concept": concept}) if concept else ("flashcards_auto", {})
    run = run_goal(db, registry.resolve(db, "flashcards", get_provider, user_id=user.id), user, goal, f"cards:{user.id}:{lecture_id}:{body.request_id[:60]}", lecture_id, args)
    if run.status == "abstained":
        log_error(db, user.id, "ai", "no_grounded_cards", "cards abstained after widening", lecture_id)
        db.commit()
        raise HTTPException(422, {"code": "no_grounded_cards",
                                  "message": NO_CARDS_AR.format(concept=_concept_label(concept)) if concept else NO_CARDS_AUTO_AR})
    if run.status != "done":
        _run_failed(db, user, run)
    from ..models import AgentStep, Flashcard
    st = db.scalar(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.tool == "persist_flashcards"))
    return {"saved": (st.output or {}).get("saved", 0) if st else 0, **_anchor(db, run, concept)}


@router.post("/quiz/{item_id}/answer")
def answer_quiz(item_id: int, body: ChoiceBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    from ..learning import mastery
    from ..models import QuizItem
    q = db.get(QuizItem, item_id)
    if not q or q.user_id != user.id:
        raise HTTPException(404, "not_found")
    if q.answered_idx is not None:
        raise HTTPException(409, "already_answered")
    if not 0 <= body.choice < 4:
        raise HTTPException(422, "choice")
    q.answered_idx = body.choice
    ok = body.choice == q.answer_idx
    lec = db.get(Lecture, q.lecture_id)
    if lec:
        mastery.record(db, user.id, lec, q.concept, ok)
    return {"correct": ok, "answer_idx": q.answer_idx, "explanation": q.explanation, "cites": q.cites}


class ClarifyBody(BaseModel):
    section: int
    request_id: str
    lang: str | None = None


@router.post("/lectures/{lecture_id}/clarify")
def clarify(lecture_id: int, body: ClarifyBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    """The student marks one explanation section as unclear. The section text comes from the stored pack, never
    from the client. Effects: the closest concept is marked not-understood (self-rating), a simpler grounded
    re-explanation is asked through the normal answer path (cited, abstains if unsupported), and the client
    is told which concept to run the check question on."""
    abuse.limit_or_429(db, user, "ask", 30, 60)
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready" or not lec.pack:
        raise HTTPException(404, "not_found")
    secs = lec.pack.get("explanation", [])
    if not 0 <= body.section < len(secs):
        raise HTTPException(422, "unknown_section")
    sec = secs[body.section]
    from ..learning import clarify as clarify_mod, mastery as mastery_mod, lang as lang_mod
    items = mastery_mod.progress(db, user.id, lec)["items"]
    concept = clarify_mod.pick_concept(sec.get("title", ""), sec.get("text", ""), [i["concept"] for i in items])
    if concept:
        mastery_mod.record(db, user.id, lec, concept, False)
    q = f"بسّطلي الجزء ده من الشرح: {sec.get('title', '')}"[:600]
    run = run_goal(db, registry.resolve(db, "explain", get_provider, user_id=user.id), user, "answer", f"clarify:{user.id}:{lecture_id}:{body.section}:{body.request_id[:60]}", lecture_id, {"question": q, "intent": "simplify", "lang": lang_mod.clean(body.lang)})
    if run.status == "failed":
        _run_failed(db, user, run)
    last = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)).one()
    return {"id": last.id, "content": last.content, "cites": last.cites or [], "abstained": last.abstained, "intent": "simplify", "concept": concept}


class SummaryBody(BaseModel):
    mode: str = "quick"        # quick | detailed | exam | definitions
    depth: str = "normal"      # beginner | normal | advanced
    lang: str = ""
    request_id: str


@router.post("/lectures/{lecture_id}/summary")
def summary(lecture_id: int, body: SummaryBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    """A grounded, cited summary of the whole lecture in one of 4 modes and 3 depths. Not stored in the chat. Abstains if unsupported."""
    from ..learning import lang as lang_mod
    from ..learning.modes import DEPTHS, SUMMARY_MODES
    if body.mode not in SUMMARY_MODES or body.depth not in DEPTHS or (body.lang and not lang_mod.clean(body.lang)):
        raise HTTPException(422, "bad_summary_options")
    abuse.limit_or_429(db, user, "ask", 30, 60)
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready":
        raise HTTPException(404, "not_found")
    before = db.scalar(select(ChatMessage.id).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)) or 0
    run = run_goal(db, registry.resolve(db, "explain", get_provider, user_id=user.id), user, "answer", f"summary:{user.id}:{lecture_id}:{body.mode}:{body.depth}:{body.request_id[:50]}", lecture_id,
                   {"question": f"لخص المحاضرة: {lec.title}"[:300], "intent": "summarize", "mode": body.mode, "depth": body.depth, "whole": True, "lang": lang_mod.clean(body.lang)})
    if run.status == "failed":
        _run_failed(db, user, run)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id, ChatMessage.id > before).order_by(ChatMessage.id)).all()
    last = msgs[-1] if msgs else None
    if last is None:
        raise HTTPException(409, "retry_with_new_request_id")
    if run.status == "abstained":
        # An abstain is not a summary. It used to come back as HTTP 200 whose body was a refusal line, which the page
        # showed as if it were the summary; the student now gets the same error shape as any other failure, carrying
        # the same Arabic sentence as the message, so the page can offer a retry instead of a fake success.
        text = last.content
        for m in msgs:
            db.delete(m)
        db.commit()
        raise HTTPException(422, {"code": "no_summary", "message": text})
    out = {"content": last.content, "cites": last.cites or [], "abstained": last.abstained, "mode": body.mode, "depth": body.depth}
    for m in msgs:
        db.delete(m)
    db.commit()
    return out


@router.post("/lectures/{lecture_id}/explain")
def explain_section(lecture_id: int, body: ClarifyBody, db: Session = Depends(get_db), user: User = Depends(require_ai)) -> dict:
    """Re-explain one stored explanation section in the language the student chose. Grounded, cited, abstains if unsupported.
    Does not touch mastery. Needs a connected AI provider; without one it fails with ai_not_connected."""
    from ..learning import lang as lang_mod
    if not lang_mod.clean(body.lang):
        raise HTTPException(422, "unknown_language")
    abuse.limit_or_429(db, user, "ask", 30, 60)
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or lec.status != "ready" or not lec.pack:
        raise HTTPException(404, "not_found")
    secs = lec.pack.get("explanation", [])
    if not 0 <= body.section < len(secs):
        raise HTTPException(422, "unknown_section")
    cached = (lec.pack.get("lang_sections") or {}).get(body.lang, {}).get(str(body.section))
    if cached:
        return {"id": 0, "content": cached["text"], "cites": cached["cites"], "abstained": False, "intent": "explain", "cached": True, "lang": body.lang}
    q = f"اشرحلي الجزء ده: {secs[body.section].get('title', '')}\n{secs[body.section].get('text', '')[:600]}"[:1200]
    before = db.scalar(select(ChatMessage.id).where(ChatMessage.lecture_id == lecture_id).order_by(ChatMessage.id.desc()).limit(1)) or 0
    run = run_goal(db, registry.resolve(db, "explain", get_provider, user_id=user.id), user, "answer", f"explain:{user.id}:{lecture_id}:{body.section}:{body.lang}:{body.request_id[:60]}", lecture_id,
                   {"question": q, "intent": "explain", "lang": body.lang})
    if run.status == "failed":
        _run_failed(db, user, run)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lecture_id, ChatMessage.id > before).order_by(ChatMessage.id)).all()
    last = msgs[-1] if msgs else None
    if last is None:  # idempotent replay of an earlier call: its chat rows were already removed
        raise HTTPException(409, "retry_with_new_request_id")
    out = {"id": 0, "content": last.content, "cites": last.cites or [], "abstained": last.abstained, "intent": "explain", "cached": False, "lang": body.lang}
    for m in msgs:  # section explanations live in the pack, not in the chat
        db.delete(m)
    if not last.abstained:
        import json as _json
        from sqlalchemy.orm.attributes import flag_modified
        pack = dict(lec.pack)
        ls = {k: dict(v) for k, v in (pack.get("lang_sections") or {}).items()}
        ls.setdefault(body.lang, {})[str(body.section)] = {"text": last.content, "cites": list(last.cites or [])}
        pack["lang_sections"] = ls
        add = len(_json.dumps(ls[body.lang][str(body.section)], ensure_ascii=False).encode())
        try:
            storage.check_derived_fits(db, user, add)
        except storage.QuotaError:
            db.rollback()
            raise HTTPException(422, {"code": "quota_exceeded", "message": ERROR_AR.get("quota_exceeded", "المساحة خلصت.")})
        lec.pack = pack; flag_modified(lec, "pack"); lec.pack_bytes += add
    db.commit()
    return out
