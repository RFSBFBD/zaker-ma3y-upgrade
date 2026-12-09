"""Admin-curated image/3D library: admin upload and review, student browse, and copy into a note.
Rules: only open licences from a fixed list; source, author and credit line are required; nothing is visible to students
until an admin publishes it (the review mark); an inserted copy is the student's own stored file and counts toward their quota."""
from __future__ import annotations
import re
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..faculties.registry import FACULTIES
from ..lectures import storage
from ..models import AuditLog, LibraryItem, Note, NoteImage, User
from .deps import admin_user, current_user, get_db
from .notes import MAX_IMAGES_PER_NOTE, sniff
from ..core.aiimage import AI_LABEL, AI_LICENSE

router = APIRouter(prefix="/api")

# Open licences only. "Free to view", non-commercial (NC), no-derivatives (ND) and unknown licences are refused.
LICENSES = {"CC0-1.0": "CC0 1.0", "PD": "Public domain", "CC-BY-4.0": "CC BY 4.0", "CC-BY-3.0": "CC BY 3.0",
            "CC-BY-SA-4.0": "CC BY-SA 4.0", "CC-BY-SA-3.0": "CC BY-SA 3.0", "CC-BY-SA-2.1-JP": "CC BY-SA 2.1 Japan"}
NEEDS_CREDIT = set(LICENSES) - {"CC0-1.0", "PD"}
MAX_PREVIEW = 400_000
MAX_MODEL = 1_500_000
PREVIEW_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600",
                   "Content-Security-Policy": "default-src 'none'; sandbox"}


def is_glb(b: bytes) -> bool:
    return len(b) > 20 and b[:4] == b"glTF" and int.from_bytes(b[4:8], "little") == 2 and int.from_bytes(b[8:12], "little") == len(b)


AI_DAILY_CAP = 5      # AI-drawn drafts per day: keeps well inside Cloudflare's free allowance (10,000 neurons/day)


def _meta(it: LibraryItem, admin: bool = False) -> dict:
    d = {"id": it.id, "faculties": it.faculties, "subjects": it.subjects, "topic": it.topic, "title": it.title, "title_en": it.title_en, "kind": it.kind,
         "license": it.license, "license_name": AI_LABEL if it.license == AI_LICENSE else LICENSES.get(it.license, it.license), "ai_generated": it.license == AI_LICENSE, "author": it.author, "source_url": it.source_url,
         "attribution": it.attribution, "preview_url": f"/api/library/{it.id}/preview",
         "model_url": f"/api/library/{it.id}/model" if it.model else None,
         "preview_bytes": len(it.preview), "model_bytes": len(it.model) if it.model else 0}
    if admin:
        d.update(builtin=bool(it.pack_key), status=it.status, reviewed_by=it.reviewed_by, reviewed_at=it.reviewed_at.isoformat() if it.reviewed_at else None)
    return d


# ---------------- admin ----------------
@router.post("/admin/library", status_code=201)
async def create_item(faculties: str = Form(...), subjects: str = Form(""), topic: str = Form(""), title: str = Form(...), title_en: str = Form(""),
                      source_url: str = Form(...), author: str = Form(...), license: str = Form(...), attribution: str = Form(""),
                      preview: UploadFile = File(...), model: UploadFile | None = File(None),
                      db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    facs = list(dict.fromkeys(x.strip() for x in faculties.split(",") if x.strip()))
    if not facs or (facs != ["*"] and (any(f not in FACULTIES for f in facs) or "*" in facs)):
        raise HTTPException(422, "bad_faculty")
    subs = list(dict.fromkeys(x.strip().lower() for x in subjects.split(",") if x.strip()))
    if len(subs) > 8 or any(not re.fullmatch(r"[a-z0-9\-]{2,30}", x) for x in subs):
        raise HTTPException(422, "bad_subjects")
    if license not in LICENSES:
        raise HTTPException(422, "license_not_allowed")
    title, author, attribution, source_url = title.strip(), author.strip(), attribution.strip(), source_url.strip()
    if not title or len(title) > 120 or len(topic) > 60 or len(title_en) > 120:
        raise HTTPException(422, "bad_title")
    if not author or len(author) > 200:
        raise HTTPException(422, "author_required")
    if not re.fullmatch(r"https://[^\s]{4,280}", source_url):
        raise HTTPException(422, "source_url_must_be_https")
    if license in NEEDS_CREDIT and not attribution:
        raise HTTPException(422, "attribution_required")
    if len(attribution) > 500:
        raise HTTPException(422, "attribution_too_long")
    pdata = await preview.read(MAX_PREVIEW + 1)
    if not pdata or len(pdata) > MAX_PREVIEW:
        raise HTTPException(413, "preview_too_large")
    pmime = sniff(pdata)
    if not pmime:
        raise HTTPException(415, "unsupported_image")
    mdata = None
    if model is not None and model.filename:
        mdata = await model.read(MAX_MODEL + 1)
        if len(mdata) > MAX_MODEL:
            raise HTTPException(413, "model_too_large")
        if not is_glb(mdata):
            raise HTTPException(415, "unsupported_model")
    it = LibraryItem(faculties=facs, subjects=subs, topic=topic.strip(), title=title, title_en=title_en.strip(), kind="model3d" if mdata else "image",
                     preview_mime=pmime, preview=pdata, model=mdata, source_url=source_url, author=author, license=license,
                     attribution=attribution or f"{author}, {LICENSES[license]}", status="draft")
    db.add(it)
    db.flush()
    db.add(AuditLog(actor_id=admin.id, action="library_created", detail={"id": it.id, "license": license}))
    return _meta(it, True)


class CommonsBody(BaseModel):
    title: str                 # "File:Name.jpg" or the commons.wikimedia.org/wiki/File:... URL
    faculties: str = "*"
    subjects: str = ""
    topic: str = ""
    title_ar: str = ""


@router.post("/admin/library/commons", status_code=201)
def import_commons(body: CommonsBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Import one open-licence image from Wikimedia Commons as a DRAFT. Licence, author, credit line and source URL come from Commons itself;
    non-open licences are refused. Nothing is visible to students until the admin publishes it."""
    from ..core import commons
    facs = list(dict.fromkeys(x.strip() for x in body.faculties.split(",") if x.strip()))
    if not facs or (facs != ["*"] and (any(f not in FACULTIES for f in facs) or "*" in facs)):
        raise HTTPException(422, "bad_faculty")
    subs = list(dict.fromkeys(x.strip().lower() for x in body.subjects.split(",") if x.strip()))
    if len(subs) > 8 or any(not re.fullmatch(r"[a-z0-9\-]{2,30}", x) for x in subs):
        raise HTTPException(422, "bad_subjects")
    try:
        f = commons.fetch(body.title)
    except commons.CommonsError as e:
        raise HTTPException(422, e.code)
    pmime = sniff(f["image"])
    if not pmime:
        raise HTTPException(415, "unsupported_image")
    name_en = re.sub(r"^File:|\.[A-Za-z0-9]{2,4}$", "", f["title"])[:120]
    it = LibraryItem(faculties=facs, subjects=subs, topic=body.topic.strip()[:60], title=(body.title_ar.strip() or name_en)[:120], title_en=name_en,
                     kind="image", preview_mime=pmime, preview=f["image"], source_url=f["source_url"], author=f["author"], license=f["license"],
                     attribution=f["attribution"], status="draft")
    db.add(it)
    db.flush()
    db.add(AuditLog(actor_id=admin.id, action="library_commons_import", detail={"id": it.id, "license": f["license"]}))
    return _meta(it, True)


class AiImageBody(BaseModel):
    prompt: str
    title: str
    faculties: str = "*"
    subjects: str = ""
    topic: str = ""


@router.post("/admin/library/ai-image", status_code=201)
def ai_image(body: AiImageBody, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    """Draw one illustration with the free Workers AI allowance. Saved as a DRAFT labelled as AI-generated; the admin approves it per image.
    Capped per day. A fictional or generic subject only: the admin writes the prompt, no student content goes in."""
    from sqlalchemy import func
    from ..core import aiimage, secrets
    from ..core.config import get_settings
    from ..models import AiProviderRow
    prompt, title = body.prompt.strip(), body.title.strip()
    if not (8 <= len(prompt) <= 300) or not (2 <= len(title) <= 120):
        raise HTTPException(422, "bad_prompt")
    facs = list(dict.fromkeys(x.strip() for x in body.faculties.split(",") if x.strip()))
    if not facs or (facs != ["*"] and (any(f not in FACULTIES for f in facs) or "*" in facs)):
        raise HTTPException(422, "bad_faculty")
    subs = list(dict.fromkeys(x.strip().lower() for x in body.subjects.split(",") if x.strip()))
    if len(subs) > 8 or any(not re.fullmatch(r"[a-z0-9\-]{2,30}", x) for x in subs):
        raise HTTPException(422, "bad_subjects")
    day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    if db.scalar(select(func.count()).select_from(LibraryItem).where(LibraryItem.license == AI_LICENSE, LibraryItem.created_at >= day)) >= AI_DAILY_CAP:
        raise HTTPException(429, "ai_image_daily_cap")
    row = db.scalar(select(AiProviderRow).where(AiProviderRow.kind == "cloudflare", AiProviderRow.enabled.is_(True), AiProviderRow.key_enc != "").order_by(AiProviderRow.id))
    if row and row.account_id:
        acct, token = row.account_id, secrets.decrypt(row.key_enc)
    else:
        st = get_settings(); acct, token = st.cloudflare_account_id or "", st.cloudflare_api_token or ""
    if not token:
        raise HTTPException(409, "no_cloudflare_key")
    # The image comes out of the same Workers AI free allowance the students' questions use, so it is booked like any
    # other model call: reserved before the network, released when it fails, settled at zero money after it works.
    # Without this the illustration sat outside the ledger and quietly ate the day's question quota.
    from ..orchestration import budget
    key = f"img:{admin.id}:{uuid.uuid4().hex[:24]}"
    res = budget.reserve(db, admin, "image", 1, 0.0, key, source="user")
    if not res.ok:
        raise HTTPException(429, res.reason or "budget")
    db.commit()   # الحجز يتسجل قبل نداء الشبكة
    try:
        img = aiimage.shrink(aiimage.generate(prompt, acct, token, aiimage_client()))
    except aiimage.AiImageError as e:
        budget.release(db, res.id or 0)
        db.commit()
        raise HTTPException(502 if e.code != "quota" else 429, f"ai_image_{e.code}")
    budget.finalize(db, res.id or 0, 0.0, "cloudflare-image", aiimage.MODEL, 0, 0)
    pmime = sniff(img)
    if not pmime:
        raise HTTPException(502, "ai_image_bad_response")
    it = LibraryItem(faculties=facs, subjects=subs, topic=body.topic.strip()[:60], title=title, title_en=title if title.isascii() else "", kind="image", preview_mime=pmime,
                     preview=img, source_url="https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/", author="Cloudflare Workers AI (FLUX.1 schnell)",
                     license=AI_LICENSE, attribution=f"{AI_LABEL}. Generated for Nibras; check it before relying on it.", status="draft")
    db.add(it)
    db.flush()
    db.add(AuditLog(actor_id=admin.id, action="library_ai_image", detail={"id": it.id}))
    return _meta(it, True)


aiimage_client = lambda: None     # tests replace this with a mocked httpx.Client


@router.get("/admin/library")
def admin_list(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> list[dict]:
    return [_meta(i, True) for i in db.scalars(select(LibraryItem).order_by(LibraryItem.id.desc()))]


def _item(db: Session, item_id: int) -> LibraryItem:
    it = db.get(LibraryItem, item_id)
    if not it:
        raise HTTPException(404, "item_not_found")
    return it


@router.post("/admin/library/{item_id}/publish")
def publish(item_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    it = _item(db, item_id)
    it.status, it.reviewed_by, it.reviewed_at = "published", admin.id, datetime.now(timezone.utc)
    db.add(AuditLog(actor_id=admin.id, action="library_published", detail={"id": it.id}))
    return _meta(it, True)


@router.post("/admin/library/{item_id}/retire")
def retire(item_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict:
    it = _item(db, item_id)
    it.status = "retired"
    db.add(AuditLog(actor_id=admin.id, action="library_retired", detail={"id": it.id}))
    return _meta(it, True)


@router.delete("/admin/library/{item_id}", status_code=204)
def delete_item(item_id: int, db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> None:
    it = _item(db, item_id)
    db.delete(it)
    db.add(AuditLog(actor_id=admin.id, action="library_deleted", detail={"id": item_id}))


# ---------------- student ----------------
def _visible(db: Session, user: User, item_id: int) -> LibraryItem:
    it = db.get(LibraryItem, item_id)
    if not it or it.status != "published" or not (it.faculties == ["*"] or user.faculty_id in it.faculties):
        raise HTTPException(404, "item_not_found")  # same answer for "missing", "draft" and "another faculty's"
    return it


def _visible_q(user: User):
    return select(LibraryItem).where(LibraryItem.status == "published",
                                     or_(LibraryItem.faculties.contains(["*"]), LibraryItem.faculties.contains([user.faculty_id])))


def _available(db: Session, user: User) -> list[str]:
    return sorted({t for i in db.scalars(_visible_q(user)) for t in i.subjects})


class MySubjectsBody(BaseModel):
    subjects: list[str]


@router.get("/my-subjects")
def my_subjects(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """The library subjects this student follows. Faculty still decides what is visible at all; this only narrows the default view."""
    return {"chosen": user.my_subjects or [], "available": _available(db, user)}


@router.put("/my-subjects")
def set_my_subjects(body: MySubjectsBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    subs = list(dict.fromkeys(x.strip().lower() for x in body.subjects if x.strip()))
    if len(subs) > 8 or any(not re.fullmatch(r"[a-z0-9\-]{2,30}", x) for x in subs):
        raise HTTPException(422, "bad_subjects")
    avail = set(_available(db, user))
    if any(x not in avail for x in subs):
        raise HTTPException(422, "unknown_subject")   # only subjects that exist in this student's faculty library
    user.my_subjects = subs or None
    return {"chosen": subs, "available": sorted(avail)}


@router.get("/library")
def list_items(subject: str = "", mine: bool = False, db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    q = _visible_q(user)
    if subject:
        q = q.where(LibraryItem.subjects.contains([subject.strip().lower()]))
    elif mine and user.my_subjects:
        q = q.where(or_(*[LibraryItem.subjects.contains([x]) for x in user.my_subjects]))
    return [_meta(i) for i in db.scalars(q.order_by(LibraryItem.topic, LibraryItem.id))]


@router.get("/library/{item_id}/preview")
def get_preview(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    it = _visible(db, user, item_id)
    return Response(it.preview, media_type=it.preview_mime, headers=PREVIEW_HEADERS)


@router.get("/library/{item_id}/model")
def get_model(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    it = _visible(db, user, item_id)
    if not it.model:
        raise HTTPException(404, "item_not_found")
    return Response(it.model, media_type="model/gltf-binary", headers=PREVIEW_HEADERS)


@router.post("/notes/{note_id}/library/{item_id}/snapshot", status_code=201)
async def insert_snapshot(note_id: int, item_id: int, file: UploadFile = File(...), db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """A picture of the 3D model as the student turned it (taken in their browser). Stored as a sticker with the item's credit line, in their quota."""
    from .notes import _card, _mine, _room, MAX_IMAGE
    n = _mine(db, user, note_id)
    it = _visible(db, user, item_id)
    data = await file.read(MAX_IMAGE + 1)
    if not data or len(data) > MAX_IMAGE:
        raise HTTPException(413, "image_too_large")
    mime = sniff(data)
    if not mime:
        raise HTTPException(415, "unsupported_image")
    storage.lock_user(db, user.id)
    if len(db.scalars(select(NoteImage.id).where(NoteImage.note_id == n.id)).all()) >= MAX_IMAGES_PER_NOTE:
        raise HTTPException(409, "too_many_images")
    _room(db, user, len(data))
    db.add(NoteImage(note_id=n.id, user_id=user.id, kind="sticker", mime=mime, size_bytes=len(data), data=data, attribution=it.attribution))
    db.flush()
    return _card(db, n)


@router.post("/notes/{note_id}/library/{item_id}", status_code=201)
def insert_into_note(note_id: int, item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Copy the item's picture into the student's own note as a sticker. The copy is stored with its credit line, counts toward
    the student's quota, and stays if the library item is later retired or deleted."""
    from .notes import _card, _mine, _room
    n = _mine(db, user, note_id)
    it = _visible(db, user, item_id)
    storage.lock_user(db, user.id)
    if len(db.scalars(select(NoteImage.id).where(NoteImage.note_id == n.id)).all()) >= MAX_IMAGES_PER_NOTE:
        raise HTTPException(409, "too_many_images")
    _room(db, user, len(it.preview))
    db.add(NoteImage(note_id=n.id, user_id=user.id, kind="sticker", mime=it.preview_mime, size_bytes=len(it.preview), data=it.preview,
                     attribution=it.attribution))
    n.body = n.body
    db.flush()
    return _card(db, n)
