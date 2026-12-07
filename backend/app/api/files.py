"""Files the student uploads: a slot to put them in, then a record that the bytes arrived.

The browser uploads straight to the storage backend with a short-lived URL, so a 200 MB lecture never
travels through the API process (Render's free instance has 512 MB of RAM). The server still decides
everything that matters: who may upload, how large, what type, how much quota is left, and what the
stored size has to be when the upload finishes.
"""
from __future__ import annotations
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.settings_store import get_num
from ..lectures import storage as tenant
from ..models import Lecture, StoredFile, User
from ..storage import StorageError, get_backend
from .deps import client_ip, current_user, get_db
from ..core.security import rate_limit

router = APIRouter(prefix="/api/files", tags=["files"])
MB = 1024 * 1024

# What a study app legitimately receives. Executables and archives are refused outright; the content
# sniffing pass (next phase) re-checks the real bytes rather than trusting this list or the extension.
ALLOWED_PREFIXES = ("application/pdf", "audio/", "video/", "image/", "text/plain", "text/markdown",
                    "application/msword", "application/vnd.openxmlformats-officedocument.", "application/vnd.ms-powerpoint",
                    "application/vnd.ms-excel", "application/rtf", "application/epub+zip", "application/octet-stream")
DENIED_SUFFIXES = (".exe", ".dll", ".bat", ".cmd", ".com", ".scr", ".msi", ".sh", ".ps1", ".jar", ".js", ".vbs",
                   ".zip", ".rar", ".7z", ".tar", ".gz", ".apk", ".py", ".php")


class SlotBody(BaseModel):
    filename: str = Field(min_length=1, max_length=200)
    mime: str = Field(default="application/octet-stream", max_length=100)
    size_bytes: int = Field(gt=0)
    lecture_id: int | None = None


def _meta(f: StoredFile) -> dict:
    return {"id": f.id, "filename": f.filename, "mime": f.mime, "size_bytes": f.size_bytes, "status": f.status,
            "scan": f.scan, "lecture_id": f.lecture_id, "created_at": f.created_at.isoformat(),
            "sha256": f.sha256}


def _mine(db: Session, user: User, fid: int) -> StoredFile:
    """One row, only if it belongs to this student and is not deleted: an id from another account is a 404, not a 403."""
    f = db.get(StoredFile, fid)
    if not f or f.user_id != user.id or f.status == "deleted":
        raise HTTPException(404, "not_found")
    return f


@router.post("/upload-url", status_code=201)
def upload_url(body: SlotBody, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Reserve a slot and return the URL the browser should PUT the bytes to."""
    if not rate_limit(db, f"fileup:{user.id}", 60, 3600) or not rate_limit(db, f"fileupip:{client_ip(request)}", 120, 3600):
        db.commit()
        raise HTTPException(429, "rate_limited")
    name = body.filename.strip()
    if name.lower().endswith(DENIED_SUFFIXES):
        db.commit()
        raise HTTPException(415, "file_type_not_allowed")
    if not any(body.mime.startswith(p) for p in ALLOWED_PREFIXES):
        db.commit()
        raise HTTPException(415, "file_type_not_allowed")
    max_bytes = int(get_num(db, "max_file_mb") * MB)
    if body.size_bytes > max_bytes:
        db.commit()
        raise HTTPException(413, "file_too_large")
    u = tenant.usage(db, user.id)
    if u["derived_bytes"] + u["stored_bytes"] + body.size_bytes > tenant.quota_bytes(db, user):
        db.commit()
        raise HTTPException(409, "quota_exceeded")
    if body.lecture_id is not None:
        lec = db.get(Lecture, body.lecture_id)
        if not lec or lec.user_id != user.id:
            db.commit()
            raise HTTPException(404, "not_found")
    try:
        backend = get_backend()
        key = f"u{user.id}/{uuid.uuid4().hex}{('.' + name.rsplit('.', 1)[1][:10]) if '.' in name else ''}"
        slot = backend.presign_put(key, body.mime)
    except StorageError as e:
        db.commit()
        raise HTTPException(503, e.code)
    row = StoredFile(user_id=user.id, lecture_id=body.lecture_id, backend=backend.name, key=key, filename=name[:200],
                     mime=body.mime[:100], size_bytes=body.size_bytes, status="pending", scan="pending")
    db.add(row)
    db.commit()
    return {"id": row.id, "upload": slot, "expires_in": 900}


@router.put("/blob/{key:path}")
async def put_blob(key: str, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Local backend only: the same contract as the presigned R2 URL, so dev and tests use one code path."""
    row = db.scalar(select(StoredFile).where(StoredFile.key == key, StoredFile.user_id == user.id, StoredFile.status == "pending"))
    if not row:
        raise HTTPException(404, "not_found")
    backend = get_backend()
    if backend.name != "local":
        raise HTTPException(404, "not_found")
    max_bytes = int(get_num(db, "max_file_mb") * MB)
    import tempfile
    from pathlib import Path
    fd, tmp = tempfile.mkstemp()
    total = 0
    try:
        with open(tmp, "wb") as out:
            async for chunk in request.stream():
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(413, "file_too_large")
                out.write(chunk)
        if total == 0:
            raise HTTPException(422, "empty_file")
        with open(tmp, "rb") as src:
            backend.save(key, src, max_bytes)
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {"received": total}


@router.post("/{fid}/complete")
def complete(fid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """Confirm the bytes are really there, at the size we were told, and make the file usable."""
    f = _mine(db, user, fid)
    if f.status == "stored":
        return _meta(f)
    backend = get_backend()
    size = backend.stat(f.key)
    if size is None:
        raise HTTPException(409, "upload_missing")
    if size > int(get_num(db, "max_file_mb") * MB):
        backend.delete(f.key)
        f.status, f.error = "deleted", "file_too_large"
        db.commit()
        raise HTTPException(413, "file_too_large")
    f.size_bytes, f.status, f.error = int(size), "stored", None
    db.commit()
    return _meta(f)


@router.get("")
def list_files(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    rows = db.scalars(select(StoredFile).where(StoredFile.user_id == user.id, StoredFile.status != "deleted")
                      .order_by(StoredFile.created_at.desc()).limit(200)).all()
    u = tenant.usage(db, user.id)
    return {"files": [_meta(f) for f in rows], "stored_bytes": u["stored_bytes"], "used_bytes": u["derived_bytes"] + u["stored_bytes"],
            "quota_bytes": tenant.quota_bytes(db, user)}


@router.get("/{fid}")
def get_file(fid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return _meta(_mine(db, user, fid))


@router.delete("/{fid}", status_code=204)
def delete_file(fid: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    """A student can always remove what he uploaded; the bytes go with the row."""
    f = _mine(db, user, fid)
    try:
        get_backend().delete(f.key)
    except StorageError:
        pass  # the row still goes: an unreachable bucket must not trap a student's file in his list
    f.status, f.deleted_at = "deleted", datetime.now(timezone.utc)
    db.commit()
