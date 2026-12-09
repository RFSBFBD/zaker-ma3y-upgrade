"""Versioned notebook documents: create, save with optimistic concurrency, history, restore, delete.

The document format lives in `app/notebook/schema.py` and the rules in `app/notebook/service.py`; this
module is only the HTTP surface. It deliberately leaves the existing `/api/notes` routes and their data
alone, so a deployed front end keeps working while the new notebook is built next to it.
"""
from __future__ import annotations

import os
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..access.service import get_access
from ..core.security import rate_limit
from ..models import User
from ..notebook import service
from ..notebook.service import NotebookError
from .deps import current_user, get_db

router = APIRouter(prefix="/api")

SAVE_PER_MINUTE = 240     # a debounced autosave is a handful per minute; this stops a loop, not a student

# The single switch for the locked-account question (audit §12, decision 1). Off by default: today a locked
# account can still write its own notebook, and this module behaves exactly as it did before the switch existed.
# Set MSP_NOTEBOOK_WRITE_REQUIRES_ACCESS=1 and the write path starts refusing locked accounts, in one place.
WRITE_REQUIRES_ACCESS = os.getenv("MSP_NOTEBOOK_WRITE_REQUIRES_ACCESS", "0").strip().lower() in {"1", "true", "yes", "on"}


def _guard_write(db: Session, user: User) -> None:
    """Refuse writes from a locked account when the switch is on. Reads stay open either way: a locked
    student keeps everything already saved, the same rule `/api/student` follows for AI work."""
    if not WRITE_REQUIRES_ACCESS:
        return
    if get_access(db, user).state == "locked":
        raise HTTPException(403, {"code": "account_locked", "message": "الحساب مقفول. شغلك المحفوظ زي ما هو، بس التعديل موقوف لحد ما الإدارة تفتحه."})


# PDF export switch. "raster" is the default because it is the only path that shapes Arabic correctly today: the
# page is captured as pixels, so the text in the PDF is not selectable. The vector path needs a shaping pipeline and
# a font licence, which is the owner's decision (docs/NOTEBOOK_EDITOR.md). Set MSP_NOTEBOOK_PDF_EXPORT=off to hide
# the button entirely without touching the front end.
PDF_EXPORT = os.getenv("MSP_NOTEBOOK_PDF_EXPORT", "raster").strip().lower()
# The notebook replaces the old notes workspace, so the old one is out of the UI by default. The switch keeps
# the old page reachable for a while without a second release: MSP_OLD_NOTES_UI=1 brings it back, code intact.
OLD_NOTES_UI = os.getenv("MSP_OLD_NOTES_UI", "0").strip().lower() in {"1", "true", "yes", "on"}


class CreateBody(BaseModel):
    title: str = Field("", max_length=120)
    subject_id: int | None = None
    lecture_id: int | None = None
    mode: Literal["canvas", "page"] = "canvas"
    document: dict[str, Any] | None = None


class SaveBody(BaseModel):
    base_version: int = Field(ge=0)
    request_id: str = Field(min_length=8, max_length=64)
    document: dict[str, Any]


class LectureBody(BaseModel):
    lecture_id: int | None = None


class RestoreBody(BaseModel):
    version: int = Field(ge=1)
    base_version: int = Field(ge=0)
    request_id: str = Field(min_length=8, max_length=64)


def _fail(e: NotebookError) -> None:
    """One refusal shape for every notebook error, with the code the client switches on."""
    raise HTTPException(e.status, {"code": e.code, "message": e.message, **e.extra})


@router.get("/features")
def features() -> dict:
    """What the UI is allowed to show. One place, so a switch flips the whole surface at once."""
    return {"old_notes": OLD_NOTES_UI, "notebook_pdf": PDF_EXPORT}


@router.post("/notebooks", status_code=201)
def create_notebook(body: CreateBody, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """A new notebook. The body may carry a first document; without one the server writes an empty
    valid document, so a client never has to invent the format."""
    _guard_write(db, user)
    try:
        return service.create(db, user, title=body.title, subject_id=body.subject_id, lecture_id=body.lecture_id,
                              mode=body.mode, document=body.document)
    except NotebookError as e:
        _fail(e)
        raise  # unreachable, keeps the type checker honest


@router.get("/notebooks")
def list_notebooks(limit: int = Query(50, ge=1, le=200), cursor: str | None = Query(None, max_length=80),
                   lecture_id: int | None = Query(None, ge=1),
                   db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    """The student's notebooks, newest first, **without** their documents: a list request never ships
    the whole workspace."""
    try:
        return service.list_page(db, user, limit=limit, cursor=cursor, lecture_id=lecture_id)
    except NotebookError as e:
        _fail(e)
        raise


@router.get("/notebooks/export")
def export_config(user: User = Depends(current_user)) -> dict[str, Any]:
    """What the editor may offer for export, and what that export costs."""
    mode = PDF_EXPORT if PDF_EXPORT in {"raster", "off"} else "raster"
    return {"pdf": mode, "selectable_text": False}


@router.get("/notebooks/{notebook_id}")
def get_notebook(notebook_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    try:
        return service.get(db, user, notebook_id)
    except NotebookError as e:
        _fail(e)
        raise


@router.post("/notebooks/{notebook_id}/lecture")
def attach_lecture(notebook_id: int, body: LectureBody, db: Session = Depends(get_db),
                   user: User = Depends(current_user)) -> dict:
    """Hang this notebook on one of the student's lectures, or take it off with `null`.

    This is the link the old notes workspace had and the notebook did not: the lecture page can then ask for its
    notebook instead of the student hunting through a list.
    """
    try:
        return service.set_lecture(db, user, notebook_id, lecture_id=body.lecture_id)
    except NotebookError as e:
        _fail(e)
        raise


@router.put("/notebooks/{notebook_id}")
def save_notebook(notebook_id: int, body: SaveBody, db: Session = Depends(get_db),
                  user: User = Depends(current_user)) -> dict:
    """Store one revision.

    `base_version` is the version the client edited. If the stored notebook has moved on, the answer is
    409 with `code: version_conflict`, `current_version` and the server's `document`, and nothing is
    overwritten. Repeating the same `request_id` returns the stored state without a new version.
    """
    _guard_write(db, user)
    if not rate_limit(db, f"nbsave:{user.id}", SAVE_PER_MINUTE, 60):
        db.commit()      # keep the rate events; the request handler would roll them back on the 429
        raise HTTPException(429, "rate_limited")
    try:
        return service.save(db, user, notebook_id, base_version=body.base_version,
                            request_id=body.request_id, document=body.document)
    except NotebookError as e:
        _fail(e)
        raise


@router.get("/notebooks/{notebook_id}/versions")
def list_versions(notebook_id: int, limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db),
                  user: User = Depends(current_user)) -> dict:
    try:
        return service.versions(db, user, notebook_id, limit=limit)
    except NotebookError as e:
        _fail(e)
        raise


@router.get("/notebooks/{notebook_id}/versions/{version}")
def get_version(notebook_id: int, version: int, db: Session = Depends(get_db),
                user: User = Depends(current_user)) -> dict:
    try:
        return service.version_document(db, user, notebook_id, version)
    except NotebookError as e:
        _fail(e)
        raise


@router.post("/notebooks/{notebook_id}/restore")
def restore_version(notebook_id: int, body: RestoreBody, db: Session = Depends(get_db),
                    user: User = Depends(current_user)) -> dict:
    """Bring an old version back as a new version. Earlier versions are never rewritten or deleted."""
    _guard_write(db, user)
    if not rate_limit(db, f"nbsave:{user.id}", SAVE_PER_MINUTE, 60):
        db.commit()
        raise HTTPException(429, "rate_limited")
    try:
        return service.restore(db, user, notebook_id, version=body.version, base_version=body.base_version,
                               request_id=body.request_id)
    except NotebookError as e:
        _fail(e)
        raise


@router.delete("/notebooks/{notebook_id}", status_code=204)
def delete_notebook(notebook_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    """Soft delete: the notebook leaves the list and stops counting toward quota, and an admin can
    still recover it."""
    _guard_write(db, user)
    try:
        service.delete(db, user, notebook_id)
    except NotebookError as e:
        _fail(e)
        raise
