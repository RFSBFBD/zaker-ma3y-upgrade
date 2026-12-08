"""Tenant storage: accounting, quotas, content-addressed temp files, cleanup.

Policy (from the user's instructions):
  * Original files are NOT kept. They exist only while being converted, then are deleted after the
    conversion has been verified. Only metadata (hash, size, mime, timestamps, status) remains.
  * Derived artifacts count toward the student's quota: the Markdown text and the study pack.
  * Originals waiting for conversion count against a separate temporary quota.
  * A failed conversion keeps the original for a bounded time (failed_retention_hours) so the student
    can retry, then it is deleted. Abandoned uploads are deleted after abandoned_upload_hours.
"""
from __future__ import annotations
import hashlib
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.settings_store import get_num
from ..models import AgentRun, AiCache, Mastery, QuizItem, AuditLog, ChatMessage, Lecture, Notebook, Upload, User

MB = 1024 * 1024


class QuotaError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def media_dir() -> Path:
    p = Path(get_settings().media_dir)
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def quota_bytes(db: Session, user: User) -> int:
    return user.quota_bytes if user.quota_bytes is not None else int(get_num(db, "default_quota_mb") * MB)


def usage(db: Session, user_id: int) -> dict[str, int]:
    derived = db.execute(select(func.coalesce(func.sum(Lecture.md_bytes + Lecture.pack_bytes), 0)).where(Lecture.user_id == user_id)).scalar_one()
    temp = db.execute(select(func.coalesce(func.sum(Upload.size_bytes), 0)).where(
        Upload.user_id == user_id, Upload.temp_path.is_not(None))).scalar_one()
    from ..models import Note, NoteImage
    notes = db.execute(select(func.coalesce(func.sum(func.octet_length(Note.body)), 0)).where(Note.user_id == user_id)).scalar_one()
    imgs = db.execute(select(func.coalesce(func.sum(NoteImage.size_bytes), 0)).where(NoteImage.user_id == user_id)).scalar_one()
    from ..models import ExamRef
    exams = db.execute(select(func.coalesce(func.sum(func.octet_length(ExamRef.body)), 0)).where(ExamRef.user_id == user_id)).scalar_one()
    # Notebook documents are derived content too: a soft-deleted notebook stops counting.
    books = db.execute(select(func.coalesce(func.sum(Notebook.doc_bytes), 0)).where(
        Notebook.owner_id == user_id, Notebook.deleted_at.is_(None))).scalar_one()
    from ..models import Asset
    assets = db.execute(select(func.coalesce(func.sum(Asset.byte_size), 0)).where(
        Asset.owner_id == user_id, Asset.deleted_at.is_(None))).scalar_one()
    return {"derived_bytes": int(derived) + int(notes) + int(imgs) + int(exams) + int(books) + int(assets),
            "temp_bytes": int(temp)}


def lock_user(db: Session, user_id: int) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": 1_000_000 + user_id})


def reserve_upload(db: Session, user: User, size: int, mime: str, sha: str) -> tuple[Upload, bool]:
    """Reserve temp space for an upload. Returns (upload, is_new). Identical bytes from the same student
    return the existing upload instead of storing or charging twice."""
    lock_user(db, user.id)
    same = db.scalar(select(Upload).where(Upload.user_id == user.id, Upload.sha256 == sha,
                                          Upload.status.in_(("receiving", "stored", "converting", "converted", "duplicate"))))
    if same:
        return same, False
    if size <= 0 or size > get_num(db, "max_upload_mb") * MB:
        raise QuotaError("file_too_large")
    u = usage(db, user.id)
    if u["derived_bytes"] >= quota_bytes(db, user):
        raise QuotaError("quota_full")
    if u["temp_bytes"] + size > get_num(db, "temp_quota_mb") * MB:
        raise QuotaError("temp_quota")
    up = Upload(user_id=user.id, sha256=sha, size_bytes=size, mime=mime, status="receiving")
    db.add(up)
    db.flush()
    return up, True


def write_temp(up: Upload, data: bytes) -> str:
    # The file name is the content hash plus the upload id: never the student's file name.
    path = media_dir() / f"{up.sha256[:16]}-{up.id}.bin"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)  # private: owner only, never world-readable
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    return str(path)


SPOOL_HEAD = 200_000
CHUNK = 1024 * 1024


class Spooled:
    """An upload written to disk in 1 MB pieces: only the first 200 KB (for type sniffing) and the hash are held in memory."""
    def __init__(self, path: str, size: int, sha: str, head: bytes, too_big: bool):
        self.path, self.size, self.sha, self.head, self.too_big = path, size, sha, head, too_big

    def discard(self) -> None:
        try:
            os.unlink(self.path)
        except OSError:
            pass


async def spool_upload(file, limit: int) -> Spooled:
    """Stream an UploadFile to a private file under media_dir without ever holding the whole file in RAM. Stops reading at limit+1 bytes."""
    h, head, n = hashlib.sha256(), b"", 0
    fd, path = tempfile.mkstemp(prefix="spool-", suffix=".part", dir=media_dir())
    os.chmod(path, 0o600)
    with os.fdopen(fd, "wb") as out:
        while n <= limit:
            chunk = await file.read(min(CHUNK, limit + 1 - n))
            if not chunk:
                break
            if len(head) < SPOOL_HEAD:
                head += chunk[:SPOOL_HEAD - len(head)]
            h.update(chunk); out.write(chunk); n += len(chunk)
    return Spooled(path, n, h.hexdigest(), head, n > limit)


def spool_bytes(data: bytes) -> Spooled:
    fd, path = tempfile.mkstemp(prefix="spool-", suffix=".part", dir=media_dir())
    os.chmod(path, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
    return Spooled(path, len(data), hashlib.sha256(data).hexdigest(), data[:SPOOL_HEAD], False)


def adopt_spool(up: Upload, sp: Spooled) -> str:
    path = media_dir() / f"{up.sha256[:16]}-{up.id}.bin"
    os.replace(sp.path, path)          # same directory: a rename, no copy
    sp.path = str(path)
    return sp.path


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def delete_original(db: Session, up: Upload, status: str | None = None) -> None:
    if up.temp_path:
        try:
            os.remove(up.temp_path)
        except FileNotFoundError:
            pass
    up.temp_path = None
    up.partial = None  # unfinished chunk text goes with the original
    up.original_deleted_at = datetime.now(timezone.utc)
    if status:
        up.status = status
    db.flush()


def check_derived_fits(db: Session, user: User, add_bytes: int, replacing: int = 0) -> None:
    lock_user(db, user.id)
    if usage(db, user.id)["derived_bytes"] - replacing + add_bytes > quota_bytes(db, user):
        raise QuotaError("quota_exceeded")


def delete_lecture(db: Session, user: User, lecture_id: int) -> bool:
    """Deletion propagates to: originals still on disk, chat, agent runs and checkpoints, cached packs.
    Ledger rows stay (billing audit, no content). An audit row records what was removed, no content."""
    lec = db.get(Lecture, lecture_id)
    if not lec or lec.user_id != user.id:
        return False
    lock_user(db, user.id)
    for up in db.scalars(select(Upload).where(Upload.lecture_id == lec.id)):
        delete_original(db, up, "expired" if up.status != "converted" else None)
    if lec.audio_path:
        try:
            os.remove(lec.audio_path)
        except FileNotFoundError:
            pass
    db.execute(delete(ChatMessage).where(ChatMessage.lecture_id == lec.id))
    db.execute(delete(AgentRun).where(AgentRun.lecture_id == lec.id))  # steps cascade
    db.execute(delete(AiCache).where(AiCache.lecture_id == lec.id))
    db.execute(delete(Mastery).where(Mastery.lecture_id == lec.id))
    db.execute(delete(QuizItem).where(QuizItem.lecture_id == lec.id))
    freed = lec.md_bytes + lec.pack_bytes
    db.add(AuditLog(actor_id=user.id, action="lecture_deleted", detail={"lecture_id": lec.id, "freed_bytes": freed}))
    db.delete(lec)
    db.flush()
    return True


def purge_expired(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Cleanup pass for the worker: failed originals past retention, abandoned uploads, orphan files."""
    now = now or datetime.now(timezone.utc)
    counts = {"failed_expired": 0, "abandoned": 0, "orphans": 0}
    for up in db.scalars(select(Upload).where(Upload.status == "failed", Upload.temp_path.is_not(None), Upload.retain_until < now)):
        delete_original(db, up, "expired")
        counts["failed_expired"] += 1
    cutoff = now - timedelta(hours=get_num(db, "abandoned_upload_hours"))
    for up in db.scalars(select(Upload).where(Upload.status.in_(("receiving", "stored")), Upload.created_at < cutoff)):
        delete_original(db, up, "expired")
        counts["abandoned"] += 1
    known = {p for (p,) in db.execute(select(Upload.temp_path).where(Upload.temp_path.is_not(None))) } | \
            {p for (p,) in db.execute(select(Lecture.audio_path).where(Lecture.audio_path.is_not(None)))}
    for f in media_dir().glob("*.bin"):
        if str(f) not in known and datetime.fromtimestamp(f.stat().st_mtime, timezone.utc) < now - timedelta(minutes=10):
            f.unlink(missing_ok=True)
            counts["orphans"] += 1
    db.flush()
    return counts
