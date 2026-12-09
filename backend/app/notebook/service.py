"""Notebook persistence: create, save (versioned, idempotent), history, restore, delete.

Design rules this module exists to enforce:

* **Every query is scoped to the owner.** A notebook that exists but belongs to someone else answers
  exactly like a notebook that does not exist (404), the same convention the notes API already uses.
* **A save never overwrites a newer version.** The client sends the version it edited (`base_version`);
  if the row has moved on, the server answers 409 with its own current version and document, and the
  client resolves it. Nothing is lost silently.
* **A retried save is not a second save.** Each save carries a `request_id`; a replay of the last one
  returns the stored state without bumping the version or writing history.
* **History is append-only.** Restoring an old version writes a *new* version; it never rewrites or
  deletes an earlier one, so the student's record cannot be quietly destroyed.
* **Referenced assets are checked.** A document may only point at a published library asset its
  faculty can see, at the student's own note images, at their own lecture, or at a published medical
  source. An asset version the server cannot verify yet (asset versioning lands with the asset
  pipeline) is refused rather than trusted.
"""
from __future__ import annotations

import base64
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session

from ..lectures import storage
from ..models import Asset, Lecture, LibraryItem, MedicalSource, NoteImage, Notebook, NotebookVersion, Subject, User
from .schema import (
    SCHEMA_VERSION,
    NotebookDocument,
    SchemaError,
    asset_refs,
    document_stats,
    dump_document,
    empty_document,
    validate_document,
)

MAX_NOTEBOOKS = 300
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class NotebookError(Exception):
    """A refusal with the HTTP status and the code the client shows."""

    def __init__(self, status: int, code: str, message: str = "", **extra: Any) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message or code
        self.extra = extra


def _doc_or_raise(raw: Any, owner_id: int) -> NotebookDocument:
    try:
        return validate_document(raw, owner_id=owner_id)
    except SchemaError as e:
        raise NotebookError(422, e.code, e.message)


def _get(db: Session, user: User, notebook_id: int, *, lock: bool = False) -> Notebook:
    stmt = select(Notebook).where(Notebook.id == notebook_id, Notebook.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update()
    nb = db.scalars(stmt).first()
    if not nb or nb.owner_id != user.id:  # same answer for "missing" and "someone else's"
        raise NotebookError(404, "notebook_not_found")
    return nb


def _room(db: Session, user: User, add: int) -> None:
    """The document counts toward the student's quota, like every other derived artifact."""
    used = storage.usage(db, user.id)["derived_bytes"]
    if used + max(0, add) > storage.quota_bytes(db, user):
        raise NotebookError(409, "quota_exceeded")


def _check_refs(db: Session, user: User, doc: NotebookDocument) -> None:
    """Faculty, ownership and publication checks for everything the document points at."""
    refs = asset_refs(doc)

    if refs["library_asset"]:
        rows = db.execute(select(LibraryItem.id, LibraryItem.status, LibraryItem.faculties)
                          .where(LibraryItem.id.in_(refs["library_asset"]))).all()
        visible = {r.id for r in rows if r.status == "published" and (r.faculties == ["*"] or user.faculty_id in r.faculties)}
        missing = sorted(refs["library_asset"] - visible)
        if missing:
            raise NotebookError(422, "asset_not_visible", f"library asset not available to this student: {missing[:5]}")

    # A library asset has exactly one version today, so a pin the server cannot verify is still refused
    # rather than stored as a number nothing honours. Uploaded assets below get a real version check.
    for e in doc.iter_elements():
        if (e.content.asset_version is not None and e.content.asset_version != 1
                and e.content.asset_id in refs["library_asset"]):
            raise NotebookError(422, "asset_version_unknown", f"{e.id}: library assets have a single version")

    if refs["note_image"]:
        owned = set(db.scalars(select(NoteImage.id).where(NoteImage.id.in_(refs["note_image"]), NoteImage.user_id == user.id)).all())
        missing = sorted(refs["note_image"] - owned)
        if missing:
            raise NotebookError(422, "image_not_owned", f"note image not owned by this student: {missing[:5]}")

    if refs["lecture"]:
        owned = set(db.scalars(select(Lecture.id).where(Lecture.id.in_(refs["lecture"]), Lecture.user_id == user.id)).all())
        missing = sorted(refs["lecture"] - owned)
        if missing:
            raise NotebookError(422, "lecture_not_found", f"lecture not owned by this student: {missing[:5]}")

    if refs["upload"]:
        owned = set(db.scalars(select(Asset.id).where(
            Asset.id.in_(refs["upload"]), Asset.owner_id == user.id, Asset.deleted_at.is_(None))).all())
        missing = sorted(refs["upload"] - owned)
        if missing:
            raise NotebookError(422, "asset_not_found", f"asset not available to this student: {missing[:5]}")

    if refs["medical_source"]:
        published = set(db.scalars(select(MedicalSource.id).where(
            MedicalSource.id.in_(refs["medical_source"]), MedicalSource.status == "published")).all())
        missing = sorted(refs["medical_source"] - published)
        if missing:
            raise NotebookError(422, "source_not_published", f"reference not published: {missing[:5]}")

    # Uploaded assets: every element that points at one must point at the student's own live asset, and a
    # pinned version must be the version the server actually holds. A stale pin is refused rather than stored.
    upload_els = [e for e in doc.iter_elements()
                  if e.content.asset_id and any(r.kind == "upload" for r in e.refs)]
    ids = {e.content.asset_id for e in upload_els}
    if ids:
        rows = db.execute(select(Asset.id, Asset.version).where(
            Asset.id.in_(ids), Asset.owner_id == user.id, Asset.deleted_at.is_(None))).all()
        live = {r.id: r.version for r in rows}
        missing = sorted(i for i in ids if i not in live)
        if missing:
            raise NotebookError(422, "asset_not_found", f"asset not available to this student: {missing[:5]}")
        for e in upload_els:
            if e.content.asset_version is not None and e.content.asset_version != live[e.content.asset_id]:
                raise NotebookError(409, "asset_version_stale",
                                    f"{e.id}: asset {e.content.asset_id} is at version {live[e.content.asset_id]}")


def _card(nb: Notebook, *, with_document: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": nb.id, "title": nb.title, "subject_id": nb.subject_id, "lecture_id": nb.lecture_id,
        "mode": nb.mode, "version": nb.doc_version, "schema_version": nb.schema_version,
        "faculty_id": nb.faculty_id, "doc_bytes": nb.doc_bytes, "element_count": nb.element_count,
        "created_at": nb.created_at.isoformat(), "updated_at": nb.updated_at.isoformat(),
    }
    if with_document:
        out["document"] = nb.document
    return out


def create(db: Session, user: User, *, title: str = "", subject_id: int | None = None,
           lecture_id: int | None = None, mode: str = "canvas", document: Any | None = None) -> dict[str, Any]:
    title = (title or "").strip()
    if len(title) > 120:
        raise NotebookError(422, "bad_title")
    if subject_id is not None:
        sub = db.get(Subject, subject_id)
        if not sub or sub.user_id != user.id:
            raise NotebookError(404, "subject_not_found")
    if lecture_id is not None:
        lec = db.get(Lecture, lecture_id)
        if not lec or lec.user_id != user.id:
            raise NotebookError(404, "lecture_not_found")
    doc = _doc_or_raise(document if document is not None else empty_document(mode), user.id)
    _check_refs(db, user, doc)
    payload = dump_document(doc)
    nbytes, count = document_stats(doc)

    storage.lock_user(db, user.id)
    live = db.scalar(select(func.count()).select_from(Notebook)
                     .where(Notebook.owner_id == user.id, Notebook.deleted_at.is_(None))) or 0
    if live >= MAX_NOTEBOOKS:
        raise NotebookError(409, "too_many_notebooks")
    _room(db, user, nbytes)

    nb = Notebook(owner_id=user.id, title=title, subject_id=subject_id, lecture_id=lecture_id,
                  faculty_id=user.faculty_id, mode=doc.mode, schema_version=SCHEMA_VERSION,
                  doc_version=1, document=payload, doc_bytes=nbytes, element_count=count)
    db.add(nb)
    db.flush()
    db.add(NotebookVersion(notebook_id=nb.id, version=1, document=payload, doc_bytes=nbytes,
                           element_count=count, request_id=None, created_by=user.id))
    db.flush()
    return _card(nb, with_document=True)


def save(db: Session, user: User, notebook_id: int, *, base_version: int, request_id: str,
         document: Any) -> dict[str, Any]:
    """Store one document revision. Returns the stored card (with the document).

    Raises 409 `version_conflict` carrying the server's current version and document when the client
    edited an older revision. A replay of the last `request_id` returns the current state untouched.
    """
    if not _REQUEST_ID.match(request_id or ""):
        raise NotebookError(422, "bad_request_id")
    nb = _get(db, user, notebook_id, lock=True)

    if nb.last_request_id and nb.last_request_id == request_id:
        return _card(nb, with_document=True)          # a retried save, already applied

    if base_version != nb.doc_version:
        raise NotebookError(409, "version_conflict", "the notebook has a newer version",
                            current_version=nb.doc_version, document=nb.document)

    doc = _doc_or_raise(document, user.id)
    _check_refs(db, user, doc)
    payload = dump_document(doc)
    nbytes, count = document_stats(doc)

    if payload == nb.document:                        # nothing changed: no version, no history row
        nb.last_request_id = request_id
        db.flush()
        return _card(nb, with_document=True)

    storage.lock_user(db, user.id)
    _room(db, user, nbytes - nb.doc_bytes)
    nb.document, nb.doc_bytes, nb.element_count = payload, nbytes, count
    nb.mode = doc.mode
    nb.doc_version += 1
    nb.last_request_id = request_id
    nb.updated_at = datetime.now(timezone.utc)
    db.add(NotebookVersion(notebook_id=nb.id, version=nb.doc_version, document=payload, doc_bytes=nbytes,
                           element_count=count, request_id=request_id, created_by=user.id))
    db.flush()
    return _card(nb, with_document=True)


def get(db: Session, user: User, notebook_id: int) -> dict[str, Any]:
    return _card(_get(db, user, notebook_id), with_document=True)


def _encode_cursor(ts: datetime, notebook_id: int) -> str:
    """URL-safe cursor: a timestamp and an id, so paging survives an id being deleted."""
    raw = f"{ts.isoformat()}|{notebook_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        pad = "=" * (-len(cursor) % 4)
        raw = base64.urlsafe_b64decode(cursor + pad).decode()
        ts_raw, id_raw = raw.rsplit("|", 1)
        return datetime.fromisoformat(ts_raw), int(id_raw)
    except (ValueError, TypeError, AttributeError):
        raise NotebookError(422, "bad_cursor")


def list_page(db: Session, user: User, *, limit: int = 50, cursor: str | None = None,
              lecture_id: int | None = None) -> dict[str, Any]:
    limit = max(1, min(200, int(limit)))
    stmt = select(Notebook).where(Notebook.owner_id == user.id, Notebook.deleted_at.is_(None))
    if lecture_id is not None:
        # The lecture page asks "which notebook is mine for this lecture": a filter, not a separate endpoint.
        stmt = stmt.where(Notebook.lecture_id == lecture_id)
    if cursor:
        ts, nid = _decode_cursor(cursor)
        stmt = stmt.where(tuple_(Notebook.updated_at, Notebook.id) < tuple_(ts, nid))
    rows = db.scalars(stmt.order_by(Notebook.updated_at.desc(), Notebook.id.desc()).limit(limit + 1)).all()
    more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = _encode_cursor(rows[-1].updated_at, rows[-1].id) if more and rows else None
    return {"items": [_card(nb) for nb in rows], "next_cursor": next_cursor}


def set_lecture(db: Session, user: User, notebook_id: int, *, lecture_id: int | None) -> dict[str, Any]:
    """Attach a notebook to one of the student's lectures, or detach it with None.

    The lecture has to be the student's own: the same check creation makes, so a notebook cannot be hung on someone
    else's lecture by guessing an id.
    """
    nb = _get(db, user, notebook_id)
    if lecture_id is not None:
        lec = db.get(Lecture, lecture_id)
        if not lec or lec.user_id != user.id:
            raise NotebookError(404, "lecture_not_found")
    nb.lecture_id = lecture_id
    db.commit()
    return _card(nb)


def versions(db: Session, user: User, notebook_id: int, *, limit: int = 50) -> dict[str, Any]:
    _get(db, user, notebook_id)
    limit = max(1, min(200, int(limit)))
    rows = db.execute(select(NotebookVersion.version, NotebookVersion.doc_bytes, NotebookVersion.element_count,
                             NotebookVersion.request_id, NotebookVersion.created_at, NotebookVersion.created_by)
                      .where(NotebookVersion.notebook_id == notebook_id)
                      .order_by(NotebookVersion.version.desc()).limit(limit)).all()
    return {"items": [{"version": r.version, "doc_bytes": r.doc_bytes, "element_count": r.element_count,
                       "request_id": r.request_id, "created_at": r.created_at.isoformat(),
                       "created_by": r.created_by} for r in rows]}


def version_document(db: Session, user: User, notebook_id: int, version: int) -> dict[str, Any]:
    _get(db, user, notebook_id)
    row = db.execute(select(NotebookVersion).where(NotebookVersion.notebook_id == notebook_id,
                                                  NotebookVersion.version == version)).scalars().first()
    if not row:
        raise NotebookError(404, "version_not_found")
    return {"version": row.version, "created_at": row.created_at.isoformat(), "document": row.document}


def restore(db: Session, user: User, notebook_id: int, *, version: int, base_version: int,
            request_id: str) -> dict[str, Any]:
    """Bring an old version back as a **new** version; history is never rewritten."""
    old = version_document(db, user, notebook_id, version)
    return save(db, user, notebook_id, base_version=base_version, request_id=request_id, document=old["document"])


def delete(db: Session, user: User, notebook_id: int) -> None:
    """Soft delete: the notebook leaves the student's list and stops counting toward quota.

    The rows stay so an admin can recover a notebook a student removed by accident, and so the
    version history keeps matching the ids it references.
    """
    nb = _get(db, user, notebook_id, lock=True)
    nb.deleted_at = datetime.now(timezone.utc)
    db.flush()
