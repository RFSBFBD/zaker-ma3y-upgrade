"""The educational sticker library, as the notebook sees it.

A sticker is not a new kind of content. It is a library item that is already curated, licensed and reviewed, or one
of the student's own uploads, and it enters the document the same way every other element does: the bytes are
copied once into the student's own assets (deduplicated by checksum) and the element stores an asset id and version.

That copy is deliberate. The library is admin-curated and can be retired; a notebook that a student keeps for a year
must not go blank because an item was retired, and the credit line has to travel with the sticker.

Nothing here invents anatomy. An item that is not published and visible to the student's faculty does not exist as
far as this endpoint is concerned.
"""
from __future__ import annotations

import hashlib
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..assets import store as asset_store
from ..lectures import storage
from ..models import Asset, LibraryItem, User
from .assets import EXT, MAX_IMAGE, MAX_MODEL, dimensions, kind_of
from .deps import current_user, get_db

router = APIRouter(prefix="/api")


def _visible_q(user: User):
    return select(LibraryItem).where(
        LibraryItem.status == "published",
        or_(LibraryItem.faculties.contains(["*"]), LibraryItem.faculties.contains([user.faculty_id])),
    )


def _visible(db: Session, user: User, item_id: int) -> LibraryItem:
    it = db.scalar(_visible_q(user).where(LibraryItem.id == item_id))
    if not it:
        raise HTTPException(404, "item_not_found")
    return it


def _card(it: LibraryItem) -> dict[str, Any]:
    return {
        "library_id": it.id, "title": it.title, "title_en": it.title_en, "topic": it.topic,
        "kind": it.kind, "interactive": it.kind == "model3d",
        "categories": it.subjects or [], "attribution": it.attribution,
        "thumb": f"/api/library/{it.id}/preview",
    }


@router.get("/stickers")
def sticker_library(subject: str = Query("", max_length=30), db: Session = Depends(get_db),
                    user: User = Depends(current_user)) -> dict[str, Any]:
    """Every sticker this student may use, with the categories the library already tags them with."""
    rows = list(db.scalars(_visible_q(user).order_by(LibraryItem.topic, LibraryItem.id)))
    counts: dict[str, int] = {}
    for it in rows:
        for s in it.subjects or []:
            counts[s] = counts.get(s, 0) + 1
    items = [_card(it) for it in rows if not subject or subject in (it.subjects or [])]
    return {
        "categories": [{"key": k, "count": v} for k, v in sorted(counts.items())],
        "items": items,
        "interactive_count": sum(1 for i in items if i["interactive"]),
    }


@router.post("/stickers/{item_id}/use")
def use_sticker(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Copy a sticker into the student's assets and return the id and version the element will point at.

    Idempotent by content: using the same sticker twice returns the asset already stored, so a sticker costs
    quota once no matter how many times it is dropped on a page.
    """
    it = _visible(db, user, item_id)
    if it.kind == "model3d":
        if not it.model:
            raise HTTPException(404, "item_not_found")
        data, mime = it.model, "model/gltf-binary"
    else:
        data, mime = it.preview, it.preview_mime
    if mime not in EXT:
        raise HTTPException(415, "unsupported_asset")
    if len(data) > (MAX_MODEL if mime == "model/gltf-binary" else MAX_IMAGE):
        raise HTTPException(413, "asset_too_large")

    sha = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Asset).where(Asset.owner_id == user.id, Asset.sha256 == sha,
                                             Asset.deleted_at.is_(None)))
    if existing:
        return _used(existing, it)

    storage.lock_user(db, user.id)
    if storage.usage(db, user.id)["derived_bytes"] + len(data) > storage.quota_bytes(db, user):
        raise HTTPException(409, "quota_exceeded")

    key = asset_store.key_for(user.id, sha, EXT[mime])
    asset_store.store().put(key, data)
    w, h = dimensions(data, mime)
    a = Asset(owner_id=user.id, kind=kind_of(mime), mime=mime, byte_size=len(data), sha256=sha, version=1,
              storage_key=key, width=w, height=h)
    db.add(a)
    db.commit()
    return _used(a, it)


def _used(a: Asset, it: LibraryItem) -> dict[str, Any]:
    return {"asset_id": a.id, "asset_version": a.version, "kind": a.kind,
            "interactive": it.kind == "model3d", "attribution": it.attribution,
            "title": it.title, "library_id": it.id}
