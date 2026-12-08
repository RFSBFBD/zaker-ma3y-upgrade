"""Read-only atlas endpoints for the editor.

Browsing the atlas and resolving a structure anchor are student reads. Creating atlas content is deliberately not
exposed here: real anatomical models need a licence, an attribution and a specialist review before they exist in the
product, and that is a decision, not an endpoint.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..atlas import service as atlas
from ..models import User
from .deps import current_user, get_db

router = APIRouter(prefix="/api")


@router.get("/atlas/organisms")
def organisms(db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    return {"items": atlas.organisms(db)}


@router.get("/atlas/tree")
def tree(organism: str = Query("human", max_length=80), db: Session = Depends(get_db),
         user: User = Depends(current_user)) -> dict[str, Any]:
    """Organism, its systems, and the structure tree under each system."""
    return atlas.tree(db, organism)


@router.get("/atlas/lookup")
def lookup(asset_id: int = Query(..., ge=1), mesh: str = Query(..., max_length=120),
           db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """The structure this mesh name maps to inside this asset, or null when the atlas has no mapping for it.

    This is the direction the editor needs when a student picks a mesh in the viewer: the mesh name is what the
    model file reports, the structure key is what the document stores."""
    from sqlalchemy import select as _select
    from ..models import AtlasMeshMap, AtlasStructure
    row = db.scalar(_select(AtlasMeshMap).where(AtlasMeshMap.asset_id == asset_id, AtlasMeshMap.mesh_name == mesh))
    if row is None:
        return {"structure_id": None, "mesh": mesh}
    st = db.get(AtlasStructure, row.structure_id)
    return {"structure_id": st.key if st else None, "mesh": mesh,
            "name_ar": st.name_ar if st else "", "name_en": st.name_en if st else ""}


@router.get("/atlas/anchor")
def anchor(structure: str = Query(..., max_length=80), asset_id: int | None = Query(None, ge=1),
           db: Session = Depends(get_db), user: User = Depends(current_user)) -> dict[str, Any]:
    """Resolve a structure key to the mesh names that represent it in this asset.

    A structure with no mapping in this asset comes back with an empty mesh list, which is a real answer: the
    editor then falls back to the raw mesh name the model itself reported.
    """
    out = atlas.anchor(db, structure_key=structure, asset_id=asset_id)
    if out is None:
        raise HTTPException(404, "structure_not_found")
    return out
