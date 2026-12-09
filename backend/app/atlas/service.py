"""The atlas domain model.

A 3D file is not an atlas, and a sticker is not a structure. This module owns the few entities an annotation needs
so that it stays valid while the content underneath it changes:

    organism  ->  system  ->  structure (a structure nests inside a structure)  ->  mesh mapping  ->  asset

A structure's stable identity is its `key`, a slug. Not the row id, and not a mesh name: a mesh name is a property
of one particular model file and changes when a better model is uploaded. The mapping table is what ties a key to
the mesh names inside one asset, so replacing the asset rewrites the mapping and leaves every annotation pointing
at `heart.left_ventricle` untouched.

Nothing here invents anatomical content. Rows are created by an importer or an admin, from licensed and reviewed
material; this module only defines the shape and the reads the editor needs.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Asset, AtlasMeshMap, AtlasOrganism, AtlasStructure, AtlasSystem

KEY_MAX = 300


def _key(value: str) -> str:
    """A structure key: lowercase, dots for nesting, no spaces. Stable for the life of the row."""
    k = (value or "").strip().lower().replace(" ", "_")
    if not k or len(k) > KEY_MAX:
        raise ValueError("bad_structure_key")
    allowed = set("abcdefghijklmnopqrstuvwxyz0123456789._-")
    if any(ch not in allowed for ch in k) or k[0] in "._-":
        raise ValueError("bad_structure_key")
    return k


# ------------------------------------------------------------------ writes (importer / admin, not the editor)

def upsert_organism(db: Session, *, key: str, name_ar: str, name_en: str = "", domain: str = "human",
                    variant_of: str | None = None, faculties: list[str] | None = None) -> AtlasOrganism:
    k = _key(key)
    row = db.scalar(select(AtlasOrganism).where(AtlasOrganism.key == k))
    parent = db.scalar(select(AtlasOrganism).where(AtlasOrganism.key == _key(variant_of))) if variant_of else None
    if row is None:
        row = AtlasOrganism(key=k, name_ar=name_ar, name_en=name_en, domain=domain,
                            variant_of_id=parent.id if parent else None, faculties=faculties or ["*"])
        db.add(row)
    else:
        row.name_ar, row.name_en, row.domain = name_ar, name_en or row.name_en, domain
        row.variant_of_id = parent.id if parent else row.variant_of_id
    db.flush()
    return row


def upsert_system(db: Session, *, key: str, organism: str, name_ar: str, name_en: str = "", sort: int = 0) -> AtlasSystem:
    k = _key(key)
    org = db.scalar(select(AtlasOrganism).where(AtlasOrganism.key == _key(organism)))
    if org is None:
        raise ValueError("unknown_organism")
    row = db.scalar(select(AtlasSystem).where(AtlasSystem.key == k))
    if row is None:
        row = AtlasSystem(key=k, organism_id=org.id, name_ar=name_ar, name_en=name_en, sort=sort)
        db.add(row)
    else:
        row.name_ar, row.name_en, row.sort = name_ar, name_en or row.name_en, sort
    db.flush()
    return row


def upsert_structure(db: Session, *, key: str, system: str, name_ar: str, name_en: str = "", latin: str = "",
                     parent: str | None = None, sort: int = 0) -> AtlasStructure:
    k = _key(key)
    sys_row = db.scalar(select(AtlasSystem).where(AtlasSystem.key == _key(system)))
    if sys_row is None:
        raise ValueError("unknown_system")
    par = db.scalar(select(AtlasStructure).where(AtlasStructure.key == _key(parent))) if parent else None
    if parent and par is None:
        raise ValueError("unknown_parent_structure")
    row = db.scalar(select(AtlasStructure).where(AtlasStructure.key == k))
    if row is None:
        row = AtlasStructure(key=k, system_id=sys_row.id, parent_id=par.id if par else None,
                             name_ar=name_ar, name_en=name_en, latin=latin, sort=sort)
        db.add(row)
    else:
        row.name_ar, row.name_en, row.latin, row.sort = name_ar, name_en or row.name_en, latin or row.latin, sort
        row.system_id = sys_row.id
        row.parent_id = par.id if par else row.parent_id
    db.flush()
    return row


def map_mesh(db: Session, *, structure: str, asset_id: int, mesh_name: str, note: str = "") -> AtlasMeshMap:
    """Tie one mesh name inside one asset to a structure. Many meshes may serve one structure, and one mesh may
    serve several (a fused block of bone that belongs to two structures is a real case)."""
    st = db.scalar(select(AtlasStructure).where(AtlasStructure.key == _key(structure)))
    if st is None:
        raise ValueError("unknown_structure")
    if db.get(Asset, asset_id) is None:
        raise ValueError("unknown_asset")
    row = db.scalar(select(AtlasMeshMap).where(AtlasMeshMap.structure_id == st.id, AtlasMeshMap.asset_id == asset_id,
                                               AtlasMeshMap.mesh_name == mesh_name))
    if row is None:
        row = AtlasMeshMap(structure_id=st.id, asset_id=asset_id, mesh_name=mesh_name[:120], note=note[:200])
        db.add(row)
        db.flush()
    return row


# ------------------------------------------------------------------ reads (the editor)

def structure(db: Session, key: str) -> AtlasStructure | None:
    try:
        k = _key(key)
    except ValueError:
        return None
    return db.scalar(select(AtlasStructure).where(AtlasStructure.key == k))


def anchor(db: Session, *, structure_key: str, asset_id: int | None) -> dict[str, Any] | None:
    """What the viewer needs to highlight a structure: its names and the mesh names that represent it in this asset.

    An empty mesh list is a real answer: the structure exists in the atlas but this model does not represent it.
    The editor then keeps the raw mesh name the model itself reported, so an unmapped model still works.
    """
    st = structure(db, structure_key)
    if st is None:
        return None
    meshes: list[str] = []
    if asset_id:
        meshes = [m.mesh_name for m in db.scalars(
            select(AtlasMeshMap).where(AtlasMeshMap.structure_id == st.id, AtlasMeshMap.asset_id == asset_id)
            .order_by(AtlasMeshMap.mesh_name))]
    parent = db.get(AtlasStructure, st.parent_id) if st.parent_id else None
    return {"key": st.key, "name_ar": st.name_ar, "name_en": st.name_en, "latin": st.latin,
            "parent": parent.key if parent else None, "meshes": meshes}


def tree(db: Session, organism_key: str) -> dict[str, Any]:
    """Organisms, their systems, and the structure tree under each system, in one read."""
    org = db.scalar(select(AtlasOrganism).where(AtlasOrganism.key == _key(organism_key)))
    if org is None:
        return {"organism": None, "systems": []}
    systems = list(db.scalars(select(AtlasSystem).where(AtlasSystem.organism_id == org.id)
                              .order_by(AtlasSystem.sort, AtlasSystem.id)))
    out = []
    for s in systems:
        rows = list(db.scalars(select(AtlasStructure).where(AtlasStructure.system_id == s.id)
                               .order_by(AtlasStructure.sort, AtlasStructure.id)))
        by_parent: dict[int | None, list[AtlasStructure]] = {}
        for r in rows:
            by_parent.setdefault(r.parent_id, []).append(r)

        def node(r: AtlasStructure) -> dict[str, Any]:
            return {"key": r.key, "name_ar": r.name_ar, "name_en": r.name_en, "latin": r.latin,
                    "children": [node(c) for c in by_parent.get(r.id, [])]}

        out.append({"key": s.key, "name_ar": s.name_ar, "name_en": s.name_en,
                    "structures": [node(r) for r in by_parent.get(None, [])]})
    return {"organism": {"key": org.key, "name_ar": org.name_ar, "name_en": org.name_en, "domain": org.domain},
            "systems": out}


def organisms(db: Session) -> list[dict[str, Any]]:
    """Every organism, with how much atlas it actually carries, so a student can see coverage before opening one."""
    from sqlalchemy import func
    rows = list(db.scalars(select(AtlasOrganism).order_by(AtlasOrganism.domain, AtlasOrganism.key)))
    by_id = {r.id: r.key for r in rows}
    out = []
    for r in rows:
        systems = list(db.scalars(select(AtlasSystem.id).where(AtlasSystem.organism_id == r.id)))
        structures = 0
        if systems:
            structures = int(db.scalar(select(func.count()).select_from(AtlasStructure)
                                       .where(AtlasStructure.system_id.in_(systems))) or 0)
        out.append({"key": r.key, "name_ar": r.name_ar, "name_en": r.name_en, "domain": r.domain,
                    "variant_of": by_id.get(r.variant_of_id), "systems": len(systems),
                    "structures": structures})
    return out
