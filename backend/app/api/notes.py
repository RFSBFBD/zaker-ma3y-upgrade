from __future__ import annotations
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..lectures import storage
from ..models import Lecture, Note, NoteImage, User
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


class NoteBody(BaseModel):
    title: str = ""
    body: str = ""
    lecture_id: int | None = None


def _mine(db: Session, user: User, note_id: int) -> Note:
    n = db.get(Note, note_id)
    if not n or n.user_id != user.id:  # same answer for "missing" and "someone else's"
        raise HTTPException(404, "note_not_found")
    return n


def _room(db: Session, user: User, add: int, replacing: int = 0) -> None:
    if storage.usage(db, user.id)["derived_bytes"] - replacing + add > storage.quota_bytes(db, user):
        raise HTTPException(409, "quota_exceeded")


def _card(db: Session, n: Note) -> dict:
    imgs = db.execute(select(NoteImage.id, NoteImage.kind, NoteImage.size_bytes).where(NoteImage.note_id == n.id).order_by(NoteImage.id)).all()
    return {"id": n.id, "title": n.title, "body": n.body, "lecture_id": n.lecture_id, "updated_at": n.updated_at.isoformat(),
            "images": [{"id": i.id, "kind": i.kind, "bytes": i.size_bytes, "url": f"/api/notes/{n.id}/images/{i.id}"} for i in imgs]}


def _check(body: NoteBody, db: Session, user: User) -> None:
    if len(body.body) > MAX_BODY or len(body.title) > 120:
        raise HTTPException(422, "note_too_long")
    if body.lecture_id is not None:
        lec = db.get(Lecture, body.lecture_id)
        if not lec or lec.user_id != user.id:
            raise HTTPException(404, "lecture_not_found")


@router.get("/notes")
def list_notes(db: Session = Depends(get_db), user: User = Depends(current_user)) -> list[dict]:
    return [_card(db, n) for n in db.scalars(select(Note).where(Note.user_id == user.id).order_by(Note.updated_at.desc()).limit(MAX_NOTES))]


@router.post("/notes", status_code=201)
def create_note(body: NoteBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    _check(body, db, user)
    storage.lock_user(db, user.id)
    if db.scalar(select(func.count()).select_from(Note).where(Note.user_id == user.id)) >= MAX_NOTES:
        raise HTTPException(409, "too_many_notes")
    _room(db, user, len(body.body.encode()))
    n = Note(user_id=user.id, title=body.title.strip(), body=body.body, lecture_id=body.lecture_id)
    db.add(n); db.commit()
    return _card(db, n)


@router.put("/notes/{note_id}")
def save_note(note_id: int, body: NoteBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    n = _mine(db, user, note_id)
    _check(body, db, user)
    storage.lock_user(db, user.id)
    _room(db, user, len(body.body.encode()), replacing=len(n.body.encode()))
    n.title, n.body, n.lecture_id = body.title.strip(), body.body, body.lecture_id
    db.commit()
    return _card(db, n)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    db.delete(_mine(db, user, note_id)); db.commit()


@router.post("/notes/{note_id}/images", status_code=201)
async def add_image(note_id: int, kind: str = Form("image"), file: UploadFile = File(...),
                    db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    n = _mine(db, user, note_id)
    if kind not in ("drawing", "image"):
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


@router.delete("/notes/{note_id}/images/{image_id}", status_code=204)
def delete_image(note_id: int, image_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    _mine(db, user, note_id)
    im = db.get(NoteImage, image_id)
    if not im or im.note_id != note_id:
        raise HTTPException(404, "image_not_found")
    db.delete(im); db.commit()
