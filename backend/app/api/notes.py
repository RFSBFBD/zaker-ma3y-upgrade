from __future__ import annotations
import hashlib
import json
import re
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.security import rate_limit
from ..lectures import storage
from ..learning import notereview
from ..models import Lecture, Note, NoteImage, Subject, User
from ..orchestration import registry
from ..orchestration.provider import get_provider
from .deps import current_user, get_db

router = APIRouter(prefix="/api")

MAX_BODY = 20_000
MAX_IMAGE = 1_500_000
MAX_IMAGES_PER_NOTE = 10
MAX_NOTES = 300

# Only these are accepted, decided by the file's real signature, never by the client's claimed type.
SIGNATURES = (("image/png", b"\x89PNG\r\n\x1a\n"), ("image/jpeg", b"\xff\xd8\xff"), ("image/webp", b"RIFF"))


def sniff(data: bytes) -> str | None:
    for mime, sig in SIGNATURES:
        if data.startswith(sig) and (mime != "image/webp" or data[8:12] == b"WEBP"):
            return mime
    return None


MAX_TAGS = 10


def clean_tags(tags: list[str]) -> list[str]:
    out: list[str] = []
    for t in tags:
        t = " ".join(t.replace("#", " ").split())[:30]
        if t and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    if len(out) > MAX_TAGS:
        raise HTTPException(422, "too_many_tags")
    return out


class NoteBody(BaseModel):
    title: str = ""
    body: str = ""
    lecture_id: int | None = None
    tags: list[str] | None = None   # None on save keeps the current tags


def _mine(db: Session, user: User, note_id: int) -> Note:
    n = db.get(Note, note_id)
    if not n or n.user_id != user.id:  # same answer for "missing" and "someone else's"
        raise HTTPException(404, "note_not_found")
    return n


def _room(db: Session, user: User, add: int, replacing: int = 0) -> None:
    if storage.usage(db, user.id)["derived_bytes"] - replacing + add > storage.quota_bytes(db, user):
        raise HTTPException(409, "quota_exceeded")


def _card(db: Session, n: Note) -> dict:
    imgs = db.execute(select(NoteImage.id, NoteImage.kind, NoteImage.size_bytes, NoteImage.attribution, NoteImage.lx, NoteImage.ly, NoteImage.lscale, NoteImage.lrot, NoteImage.labels).where(NoteImage.note_id == n.id).order_by(NoteImage.id)).all()
    return {"id": n.id, "title": n.title, "body": n.body, "lecture_id": n.lecture_id, "tags": n.tags or [], "scene": n.scene or [], "updated_at": n.updated_at.isoformat(),
            "images": [{"id": i.id, "kind": i.kind, "bytes": i.size_bytes, "attribution": i.attribution, "layout": {"x": i.lx, "y": i.ly, "scale": i.lscale, "rot": i.lrot} if i.kind == "sticker" else None, "labels": json.loads(i.labels) if i.labels else [], "url": f"/api/notes/{n.id}/images/{i.id}"} for i in imgs]}


def _check(body: NoteBody, db: Session, user: User) -> None:
    if len(body.body) > MAX_BODY or len(body.title) > 120:
        raise HTTPException(422, "note_too_long")
    if body.lecture_id is not None:
        lec = db.get(Lecture, body.lecture_id)
        if not lec or lec.user_id != user.id:
            raise HTTPException(404, "lecture_not_found")


def _filtered(db: Session, user: User, q: str, tag: str, lecture_id: int | None, subject_id: int | None) -> list[Note]:
    stmt = select(Note).where(Note.user_id == user.id)
    if lecture_id is not None:
        stmt = stmt.where(Note.lecture_id == lecture_id)
    if subject_id is not None:
        stmt = stmt.where(Note.lecture_id.in_(select(Lecture.id).where(Lecture.user_id == user.id, Lecture.subject_id == subject_id)))
    rows = db.scalars(stmt.order_by(Note.updated_at.desc()).limit(MAX_NOTES)).all()
    q, tag = q.strip().lower(), tag.strip().lower()
    if q:   # plain substring match in Python: no SQL pattern syntax from the user is ever interpreted
        rows = [n for n in rows if q in n.title.lower() or q in n.body.lower() or any(q in t.lower() for t in (n.tags or []))]
    if tag:
        rows = [n for n in rows if tag in [t.lower() for t in (n.tags or [])]]
    return rows


@router.get("/notes")
def list_notes(q: str = Query("", max_length=100), tag: str = Query("", max_length=30), lecture_id: int | None = None, subject_id: int | None = None,
               db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    """The student's notes, newest first. Optional search text (title, body, tags), one tag, a lecture or a subject."""
    return [_card(db, n) for n in _filtered(db, user, q, tag, lecture_id, subject_id)]


@router.get("/notes/tags")
def note_tags(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    counts: dict[str, int] = {}
    for n in db.scalars(select(Note).where(Note.user_id == user.id)):
        for t in n.tags or []:
            counts[t] = counts.get(t, 0) + 1
    return [{"tag": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


@router.get("/notes/review-file")
def review_file(q: str = Query("", max_length=100), tag: str = Query("", max_length=30), lecture_id: int | None = None, subject_id: int | None = None,
                db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    """One Markdown file with the matching notes, grouped by subject and lecture, for revision before an exam. Text only (images are not included)."""
    notes = _filtered(db, user, q, tag, lecture_id, subject_id)
    if not notes:
        raise HTTPException(404, "no_notes")
    lecs = {l.id: l for l in db.scalars(select(Lecture).where(Lecture.user_id == user.id))}
    subs = {s.id: s.name for s in db.scalars(select(Subject).where(Subject.user_id == user.id))}
    groups: dict[tuple[str, str], list[Note]] = {}
    for n in sorted(notes, key=lambda n: n.created_at):
        lec = lecs.get(n.lecture_id) if n.lecture_id else None
        groups.setdefault((subs.get(lec.subject_id, "") if lec else "", lec.title if lec else ""), []).append(n)
    out = ["# ملف المراجعة", ""]
    for (sub, lec), ns in sorted(groups.items()):
        out.append(f"## {sub or 'ملاحظات عامة'}" + (f" / {lec}" if lec else ""))
        out.append("")
        for n in ns:
            out.append(f"### {n.title or 'بدون عنوان'}")
            if n.tags:
                out.append("الوسوم: " + "، ".join(n.tags))
            out += ["", n.body.strip(), ""]
    return Response("\n".join(out), media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="review.md"', "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.post("/notes", status_code=201)
def create_note(body: NoteBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    _check(body, db, user)
    storage.lock_user(db, user.id)
    if db.scalar(select(func.count()).select_from(Note).where(Note.user_id == user.id)) >= MAX_NOTES:
        raise HTTPException(409, "too_many_notes")
    _room(db, user, len(body.body.encode()))
    n = Note(user_id=user.id, title=body.title.strip(), body=body.body, lecture_id=body.lecture_id, tags=clean_tags(body.tags or []))
    db.add(n); db.commit()
    return _card(db, n)


@router.put("/notes/{note_id}")
def save_note(note_id: int, body: NoteBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    n = _mine(db, user, note_id)
    _check(body, db, user)
    storage.lock_user(db, user.id)
    _room(db, user, len(body.body.encode()), replacing=len(n.body.encode()))
    n.title, n.body, n.lecture_id = body.title.strip(), body.body, body.lecture_id
    if body.tags is not None:
        n.tags = clean_tags(body.tags)
    db.commit()
    return _card(db, n)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    db.delete(_mine(db, user, note_id)); db.commit()


@router.post("/notes/{note_id}/images", status_code=201)
async def add_image(note_id: int, kind: str = Form("image"), file: UploadFile = File(...),
                    db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    n = _mine(db, user, note_id)
    if kind not in ("drawing", "image", "sticker"):   # sticker = the student's own sticker (no library credit line)
        raise HTTPException(422, "bad_kind")
    data = await file.read(MAX_IMAGE + 1)
    if not data or len(data) > MAX_IMAGE:
        raise HTTPException(413, "image_too_large")
    mime = sniff(data)
    if not mime:
        raise HTTPException(415, "unsupported_image")
    storage.lock_user(db, user.id)
    if db.scalar(select(func.count()).select_from(NoteImage).where(NoteImage.note_id == n.id)) >= MAX_IMAGES_PER_NOTE:
        raise HTTPException(409, "too_many_images")
    _room(db, user, len(data))
    db.add(NoteImage(note_id=n.id, user_id=user.id, kind=kind, mime=mime, size_bytes=len(data), data=data))
    n.body = n.body  # touch
    db.commit()
    return _card(db, n)


@router.get("/notes/{note_id}/images/{image_id}")
def get_image(note_id: int, image_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.note_id != note_id:
        raise HTTPException(404, "image_not_found")
    return Response(im.data, media_type=im.mime, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
                                                          "Content-Security-Policy": "default-src 'none'; sandbox"})


class Layout(BaseModel):
    x: float
    y: float
    scale: float
    rot: float


@router.patch("/notes/{note_id}/images/{image_id}/layout")
def set_layout(note_id: int, image_id: int, b: Layout, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    n = _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.note_id != note_id or im.kind != "sticker":
        raise HTTPException(404, "image_not_found")
    im.lx, im.ly = min(1.0, max(0.0, b.x)), min(1.0, max(0.0, b.y))
    im.lscale, im.lrot = min(3.0, max(0.3, b.scale)), ((b.rot + 180) % 360) - 180
    db.commit()
    return _card(db, n)


class KindBody(BaseModel):
    kind: str


@router.patch("/notes/{note_id}/images/{image_id}/kind")
def set_kind(note_id: int, image_id: int, b: KindBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """The student turns one of their own pictures or drawings into a sticker (or back). Only their own note image."""
    n = _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.note_id != note_id:
        raise HTTPException(404, "image_not_found")
    if b.kind not in ("image", "drawing", "sticker") or (im.kind == "sticker" and im.attribution and b.kind != "sticker"):
        raise HTTPException(422, "bad_kind")   # a library sticker keeps its credit line and stays a sticker
    im.kind = b.kind
    db.commit()
    return _card(db, n)


MAX_MY_STICKERS = 60


@router.get("/my-stickers")
def my_stickers(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    """The stickers the student made themselves (no library credit line), newest first, one per identical picture,
    so the same sticker can be used again in another note."""
    rows = db.scalars(select(NoteImage).where(NoteImage.user_id == user.id, NoteImage.kind == "sticker", NoteImage.attribution.is_(None))
                      .order_by(NoteImage.id.desc()).limit(200)).all()
    seen: set[bytes] = set()
    out: list[dict] = []
    for im in rows:
        h = hashlib.sha256(im.data).digest()
        if h in seen:
            continue
        seen.add(h)
        out.append({"id": im.id, "note_id": im.note_id, "bytes": im.size_bytes, "url": f"/api/notes/{im.note_id}/images/{im.id}"})
        if len(out) >= MAX_MY_STICKERS:
            break
    return out


@router.post("/notes/{note_id}/stickers/{image_id}", status_code=201)
def reuse_sticker(note_id: int, image_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Copy one of the student's own stickers into this note (a real copy, counted in their quota, survives deleting the source note)."""
    n = _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.user_id != user.id or im.kind != "sticker" or im.attribution:
        raise HTTPException(404, "sticker_not_found")
    storage.lock_user(db, user.id)
    if db.scalar(select(func.count()).select_from(NoteImage).where(NoteImage.note_id == n.id)) >= MAX_IMAGES_PER_NOTE:
        raise HTTPException(409, "too_many_images")
    _room(db, user, im.size_bytes)
    db.add(NoteImage(note_id=n.id, user_id=user.id, kind="sticker", mime=im.mime, size_bytes=im.size_bytes, data=im.data))
    db.flush()
    return _card(db, n)


class ReviewBody(BaseModel):
    request_id: str = Field(min_length=8, max_length=64)


@router.post("/notes/{note_id}/review")
def review_note(note_id: int, body: ReviewBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """The AI reads the student's own note text and returns what is missing, what needs a second look and review questions.
    The note is sent as data, never as instructions (see app/learning/notereview.py). Costs go through the budget gate;
    a long note is split into parts. Nothing is stored: the review is shown, not saved."""
    n = _mine(db, user, note_id)
    if not (n.body or "").strip():
        raise HTTPException(422, "note_empty")
    if not rate_limit(db, f"nrev:{user.id}", 10, 60):
        db.commit()
        raise HTTPException(429, "rate_limited")
    provider = registry.resolve(db, "explain", get_provider)
    if provider is None:
        raise HTTPException(409, "ai_not_connected")
    try:
        return notereview.review(db, user, n, provider, body.request_id)
    except notereview.ReviewError as e:
        raise HTTPException(e.status, e.code)


MAX_LABELS = 20


class Region(BaseModel):
    x: float
    y: float
    w: float
    h: float
    text: str


class Labels(BaseModel):
    regions: list[Region]


@router.put("/notes/{note_id}/images/{image_id}/labels")
def set_labels(note_id: int, image_id: int, b: Labels, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Named boxes the student draws on their own photo or drawing. Text is stored as plain text and clamped; nothing is read from the picture."""
    n = _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.note_id != note_id or im.kind not in ("image", "drawing"):
        raise HTTPException(404, "image_not_found")
    if len(b.regions) > MAX_LABELS:
        raise HTTPException(422, "too_many_labels")
    clean = []
    for r in b.regions:
        t = " ".join(r.text.split())[:40]
        if not t:
            raise HTTPException(422, "label_text_required")
        x, y = min(1.0, max(0.0, r.x)), min(1.0, max(0.0, r.y))
        clean.append({"x": x, "y": y, "w": min(1.0 - x, max(0.02, r.w)), "h": min(1.0 - y, max(0.02, r.h)), "text": t})
    im.labels = json.dumps(clean, ensure_ascii=False) if clean else None
    db.commit()
    return _card(db, n)


@router.delete("/notes/{note_id}/images/{image_id}", status_code=204)
def delete_image(note_id: int, image_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.note_id != note_id:
        raise HTTPException(404, "image_not_found")
    db.delete(im); db.commit()


# ---- past exams used as reference material (private, per student, never pooled) ----
from ..learning import emphasis as emphasis_mod, mastery as mastery_mod  # noqa: E402
from ..models import ExamRef, Subject  # noqa: E402

MAX_EXAM_BODY = 60_000
MAX_EXAMS = 20


class ExamBody(BaseModel):
    subject_id: int
    title: str
    lecturer: str = ""
    body: str


def _exam_card(e: ExamRef) -> dict:
    return {"id": e.id, "subject_id": e.subject_id, "title": e.title, "lecturer": e.lecturer, "chars": len(e.body),
            "questions": len(emphasis_mod.split_questions(e.body))}


@router.get("/exams")
def list_exams(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    return [_exam_card(e) for e in db.scalars(select(ExamRef).where(ExamRef.user_id == user.id).order_by(ExamRef.id.desc()))]


@router.post("/exams", status_code=201)
def add_exam(b: ExamBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    title, lecturer, body = b.title.strip(), b.lecturer.strip(), b.body.strip()
    if not 2 <= len(title) <= 120 or len(lecturer) > 80:
        raise HTTPException(422, "exam_title")
    if not 20 <= len(body) <= MAX_EXAM_BODY:
        raise HTTPException(422, "exam_body_size")
    sub = db.get(Subject, b.subject_id)
    if not sub or sub.user_id != user.id:
        raise HTTPException(404, "subject_not_found")
    storage.lock_user(db, user.id)
    if db.scalar(select(func.count()).select_from(ExamRef).where(ExamRef.user_id == user.id)) >= MAX_EXAMS:
        raise HTTPException(409, "too_many_exams")
    _room(db, user, len(body.encode()))
    e = ExamRef(user_id=user.id, subject_id=sub.id, title=title, lecturer=lecturer, body=body)
    db.add(e); db.commit()
    return _exam_card(e)


@router.delete("/exams/{exam_id}", status_code=204)
def delete_exam(exam_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    e = db.get(ExamRef, exam_id)
    if not e or e.user_id != user.id:
        raise HTTPException(404, "exam_not_found")
    db.delete(e); db.commit()


@router.get("/lectures/{lecture_id}/emphasis")
def lecture_emphasis(lecture_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id or not lec.pack:
        raise HTTPException(404, "not_found")
    exams = [(e.title, e.body) for e in db.scalars(select(ExamRef).where(ExamRef.user_id == user.id, ExamRef.subject_id == lec.subject_id).order_by(ExamRef.id))]
    return {**emphasis_mod.analyse(exams, mastery_mod.concepts_of(lec)), "basis": "your_own_pasted_exams_same_subject"}
