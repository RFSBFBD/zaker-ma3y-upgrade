"""Uploaded assets: the files a notebook element points at by id and version.

The document never carries bytes. An element stores `asset_id` + `asset_version`, the API stores the bytes
behind `app.assets.store`, and the checksum lets a client prove it fetched exactly what was uploaded.

Uploads are content-addressed per student: the same bytes uploaded twice return the same asset instead of
creating a second copy. Nothing here touches `/api/notes` or its images.
"""
from __future__ import annotations

import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..assets import registry as asset_registry
from ..assets import store as asset_store
from ..lectures import storage
from ..models import Asset, User
from .deps import current_user, get_db

router = APIRouter(prefix="/api")

MB = 1024 * 1024
MAX_IMAGE = 8 * MB
MAX_MODEL = 25 * MB
MAX_ASSET = MAX_MODEL

EXT = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "model/gltf-binary": ".glb"}


def sniff(data: bytes) -> str | None:
    """The type from the bytes, never from the client's claim. Only formats the editor can render."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] == b"glTF":
        return "model/gltf-binary"
    return None


def dimensions(data: bytes, mime: str) -> tuple[int | None, int | None]:
    """Pixel size for the formats we accept, so the editor can place an image at its real aspect ratio."""
    try:
        if mime == "image/png":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        if mime == "image/jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h = int.from_bytes(data[i + 5:i + 7], "big")
                    w = int.from_bytes(data[i + 7:i + 9], "big")
                    return w, h
                seg = int.from_bytes(data[i + 2:i + 4], "big")
                i += 2 + seg
        if mime == "image/webp" and data[12:16] == b"VP8X":
            w = int.from_bytes(data[24:27], "little") + 1
            h = int.from_bytes(data[27:30], "little") + 1
            return w, h
    except Exception:      # a truncated header must not fail the upload; the size is only a hint
        return None, None
    return None, None


def kind_of(mime: str) -> str:
    return "model3d" if mime == "model/gltf-binary" else "image"


def _card(a: Asset) -> dict:
    return {
        "id": a.id, "kind": a.kind, "mime": a.mime, "byte_size": a.byte_size, "sha256": a.sha256,
        "version": a.version, "width": a.width, "height": a.height, "created_at": a.created_at.isoformat(),
        "url": f"/api/assets/{a.id}",
    }


def _mine(db: Session, user: User, asset_id: int) -> Asset:
    a = db.get(Asset, asset_id)
    if not a or a.owner_id != user.id or a.deleted_at is not None:
        raise HTTPException(404, "asset_not_found")
    return a


@router.post("/assets", status_code=201)
async def upload_asset(file: UploadFile = File(...), db: Session = Depends(get_db),
                       user: User = Depends(current_user)) -> dict:
    """One upload. Same bytes twice returns the asset already stored, so a retried upload cannot duplicate it."""
    data = await file.read(MAX_ASSET + 1)
    if not data:
        raise HTTPException(422, "empty_file")
    mime = sniff(data)
    if not mime:
        raise HTTPException(415, "unsupported_asset")
    cap = MAX_IMAGE if mime.startswith("image/") else MAX_MODEL
    if len(data) > cap:
        raise HTTPException(413, "asset_too_large")

    sha = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(Asset).where(Asset.owner_id == user.id, Asset.sha256 == sha,
                                             Asset.deleted_at.is_(None)))
    if existing:
        return _card(existing)

    storage.lock_user(db, user.id)
    used = storage.usage(db, user.id)["derived_bytes"]
    if used + len(data) > storage.quota_bytes(db, user):
        raise HTTPException(409, "quota_exceeded")

    try:
        store_name, key = asset_registry.place(db, data=data, owner_id=user.id, sha=sha, ext=EXT[mime])
    except asset_registry.QuotaExceeded as exc:
        # Refuse, and say what each backend actually has left. Nothing spills to a store that was not chosen.
        raise HTTPException(507, {"code": "quota_exceeded", "message": "no storage backend has room",
                                  "stores": exc.stores})
    w, h = dimensions(data, mime)
    a = Asset(owner_id=user.id, kind=kind_of(mime), mime=mime, byte_size=len(data), sha256=sha,
              version=1, storage_key=key, store=store_name, width=w, height=h)
    db.add(a)
    db.commit()
    return _card(a)


@router.get("/assets")
def list_assets(limit: int = Query(60, ge=1, le=200), db: Session = Depends(get_db),
                user: User = Depends(current_user)) -> dict:
    rows = db.scalars(select(Asset).where(Asset.owner_id == user.id, Asset.deleted_at.is_(None))
                      .order_by(Asset.created_at.desc()).limit(limit)).all()
    total = db.scalar(select(func.count()).select_from(Asset).where(Asset.owner_id == user.id,
                                                                   Asset.deleted_at.is_(None))) or 0
    return {"items": [_card(a) for a in rows], "count": int(total)}


@router.get("/assets/{asset_id}")
def get_asset(asset_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> Response:
    """The bytes, owner-scoped. Immutable by id: the checksum is the ETag and the cache never revalidates."""
    a = _mine(db, user, asset_id)
    try:
        data = asset_registry.read(a)
    except asset_registry.StoreUnavailable as exc:
        raise HTTPException(503, {"code": "store_unavailable", "message": "the store holding this file is not reachable",
                                  "store": exc.name})
    except FileNotFoundError:
        raise HTTPException(410, "asset_bytes_missing")
    return Response(data, media_type=a.mime, headers={
        "ETag": f'"{a.sha256}"',
        "Cache-Control": "private, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "inline",
    })


@router.get("/assets/{asset_id}/meta")
def asset_meta(asset_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict:
    return _card(_mine(db, user, asset_id))


@router.delete("/assets/{asset_id}", status_code=204)
def delete_asset(asset_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)) -> None:
    """Soft delete: the row leaves the picker and stops counting toward quota. Notebooks that already point
    at it keep their reference until they are saved again, which is where the missing-asset check fires."""
    a = _mine(db, user, asset_id)
    a.deleted_at = func.now()
    db.commit()
