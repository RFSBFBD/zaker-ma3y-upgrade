"""Writing atlas content: an importer or an admin, never the editor.

Browsing the atlas and anchoring an annotation are student reads (`app/api/atlas.py`). Everything that creates a
structure or ties a mesh name to one lives here, behind `admin_user`, because it is curated content that has to be
licensed, attributed and reviewed before a student sees it.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..assets import store as asset_store
from ..atlas import importer
from ..models import Asset, LibraryItem, User
from .deps import admin_user, get_db

router = APIRouter(prefix="/api")


class MappingIn(BaseModel):
    mesh: str = Field(min_length=1, max_length=120)
    structure: str = Field(min_length=1, max_length=80)
    note: str = Field(default="", max_length=200)


class MapIn(BaseModel):
    """Map meshes on one asset, or on a library model (which resolves to the asset holding those bytes)."""
    asset_id: int | None = Field(default=None, ge=1)
    library_id: int | None = Field(default=None, ge=1)
    mappings: list[MappingIn] = Field(min_length=1, max_length=500)


@router.post("/admin/atlas/import")
def import_atlas(payload: dict[str, Any], db: Session = Depends(get_db),
                 admin: User = Depends(admin_user)) -> dict[str, Any]:
    """Organism, systems and the structure tree. Idempotent by key, so a corrected file can be re-run."""
    try:
        counts = importer.import_tree(db, payload)
    except importer.ImportError_ as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return counts


@router.post("/admin/atlas/map")
def map_meshes(body: MapIn, db: Session = Depends(get_db),
               admin: User = Depends(admin_user)) -> dict[str, Any]:
    """Tie mesh names to structure keys, checked against the model file's own mesh list when the bytes are here."""
    asset: Asset | None = None
    if body.asset_id:
        asset = db.get(Asset, body.asset_id)
    elif body.library_id:
        item = db.get(LibraryItem, body.library_id)
        if item is None or not item.model:
            raise HTTPException(404, "item_not_found")
        asset = importer.canonical_asset(db, item=item, owner_id=admin.id)
    else:
        raise HTTPException(422, "asset_id_or_library_id_required")
    if asset is None or asset.deleted_at is not None:
        raise HTTPException(404, "asset_not_found")

    data: bytes | None = None
    if asset.mime == "model/gltf-binary":
        try:
            data = asset_store.store().read(asset.storage_key)
        except (FileNotFoundError, OSError):
            data = None
    try:
        result = importer.map_asset(db, asset_id=asset.id, mappings=[m.model_dump() for m in body.mappings], data=data)
    except importer.ImportError_ as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return {"asset_id": asset.id, **result}


@router.get("/admin/atlas/coverage")
def coverage(db: Session = Depends(get_db), admin: User = Depends(admin_user)) -> dict[str, Any]:
    """Per organism: systems, structures and mapped assets. Per model: mapped or not, so a gap is visible."""
    return importer.coverage(db)
