"""Bringing atlas content in, and tying it to real mesh names.

The editor never writes atlas rows: a structure tree and a mesh mapping come from licensed material, imported by an
importer or an admin. This module is that path, and it is deliberately strict:

- keys are the identity an annotation stores, so a bad key is refused, not fixed up;
- a mesh name is checked against the model file when the bytes are available, because a mapping that names a mesh
  the file does not have would be invisible for ever;
- importing twice is the same as importing once, so a corrected file can be re-run without duplicating anything.

Mapping lives on an asset row, and a student's model is a copy of the library's bytes. So the maps of a copy are
taken from any asset that already holds the same bytes (`copy_maps_by_sha`), which is what makes one admin mapping
cover every student who uses that model, before and after the mapping was written.
"""
from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..assets import glb
from ..assets import registry as asset_registry
from ..assets import store as asset_store
from ..lectures import storage
from ..models import Asset, AtlasMeshMap, AtlasOrganism, AtlasStructure, AtlasSystem, LibraryItem
from . import service as atlas


class ImportError_(ValueError):
    """A payload the atlas refuses, with a code the API can return verbatim."""


# ------------------------------------------------------------------ the structure tree

def import_tree(db: Session, payload: dict[str, Any]) -> dict[str, int]:
    """Organism, systems and the structure tree under them, upserted by key."""
    org = payload.get("organism") or {}
    if not str(org.get("key") or "").strip() or not str(org.get("name_ar") or "").strip():
        raise ImportError_("organism_key_and_name_required")
    try:
        organism = atlas.upsert_organism(db, key=org["key"], name_ar=org["name_ar"], name_en=org.get("name_en", ""),
                                        domain=org.get("domain", "human"), variant_of=org.get("variant_of"),
                                        faculties=org.get("faculties"))
    except ValueError as exc:
        raise ImportError_(str(exc)) from exc

    counts = {"organisms": 1, "systems": 0, "structures": 0}
    for sysd in payload.get("systems") or []:
        if not str(sysd.get("key") or "").strip() or not str(sysd.get("name_ar") or "").strip():
            raise ImportError_("system_key_and_name_required")
        try:
            atlas.upsert_system(db, key=sysd["key"], organism=organism.key, name_ar=sysd["name_ar"],
                                name_en=sysd.get("name_en", ""), sort=int(sysd.get("sort") or 0))
        except ValueError as exc:
            raise ImportError_(str(exc)) from exc
        counts["systems"] += 1

        def walk(nodes: list[dict[str, Any]], parent: str | None) -> None:
            for node in nodes:
                if not str(node.get("key") or "").strip() or not str(node.get("name_ar") or "").strip():
                    raise ImportError_("structure_key_and_name_required")
                try:
                    atlas.upsert_structure(db, key=node["key"], system=sysd["key"], name_ar=node["name_ar"],
                                           name_en=node.get("name_en", ""), latin=node.get("latin", ""),
                                           parent=parent, sort=int(node.get("sort") or 0))
                except ValueError as exc:
                    raise ImportError_(str(exc)) from exc
                counts["structures"] += 1
                walk(node.get("children") or [], node["key"])

        walk(sysd.get("structures") or [], None)
    db.flush()
    return counts


# ------------------------------------------------------------------ mesh mapping

def map_asset(db: Session, *, asset_id: int, mappings: list[dict[str, Any]], data: bytes | None = None) -> dict[str, Any]:
    """Tie mesh names inside one asset to structure keys.

    With the model's bytes in hand, a name the file does not report is reported back as `unknown` and not stored.
    """
    names = set(glb.mesh_names(data)) if data else None
    mapped: list[dict[str, str]] = []
    unknown: list[str] = []
    for m in mappings:
        mesh = str(m.get("mesh") or "").strip()
        key = str(m.get("structure") or "").strip()
        if not mesh or not key:
            raise ImportError_("mesh_and_structure_required")
        if names is not None and mesh not in names:
            unknown.append(mesh)
            continue
        try:
            atlas.map_mesh(db, structure=key, asset_id=asset_id, mesh_name=mesh, note=str(m.get("note") or ""))
        except ValueError as exc:
            raise ImportError_(str(exc)) from exc
        mapped.append({"mesh": mesh, "structure": key})
    db.flush()
    return {"mapped": mapped, "unknown": unknown, "checked_against_file": names is not None}


def copy_maps(db: Session, *, from_asset_id: int, to_asset_id: int) -> int:
    """Give one asset the maps another asset already has. Idempotent."""
    if from_asset_id == to_asset_id:
        return 0
    rows = list(db.scalars(select(AtlasMeshMap).where(AtlasMeshMap.asset_id == from_asset_id)))
    added = 0
    for row in rows:
        exists = db.scalar(select(AtlasMeshMap).where(AtlasMeshMap.structure_id == row.structure_id,
                                                      AtlasMeshMap.asset_id == to_asset_id,
                                                      AtlasMeshMap.mesh_name == row.mesh_name))
        if exists is None:
            db.add(AtlasMeshMap(structure_id=row.structure_id, asset_id=to_asset_id, mesh_name=row.mesh_name,
                                note=row.note))
            added += 1
    db.flush()
    return added


def copy_maps_by_sha(db: Session, *, sha256: str, to_asset_id: int) -> int:
    """A student's model is a copy of the library's bytes, so it inherits the mapping written on any copy."""
    source = db.scalar(select(Asset.id).where(Asset.sha256 == sha256, Asset.id != to_asset_id).limit(1))
    if source is None:
        return 0
    return copy_maps(db, from_asset_id=source, to_asset_id=to_asset_id)


def canonical_asset(db: Session, *, item: LibraryItem, owner_id: int) -> Asset:
    """The asset an admin maps meshes on for a library model: the bytes the library item already holds.

    Reused when it exists, created once when it does not, so a library model has exactly one mapping target that
    every student copy can inherit from.
    """
    data = item.model or b""
    if not data:
        raise ImportError_("item_has_no_model")
    sha = hashlib.sha256(data).hexdigest()
    row = db.scalar(select(Asset).where(Asset.sha256 == sha, Asset.deleted_at.is_(None)).order_by(Asset.id).limit(1))
    if row is not None:
        return row
    store_name, key = asset_registry.place(db, data=data, owner_id=owner_id, sha=sha, ext=".glb")
    row = Asset(owner_id=owner_id, kind="model3d", mime="model/gltf-binary", byte_size=len(data), sha256=sha,
                version=1, storage_key=key, store=store_name)
    db.add(row)
    db.flush()
    return row


def coverage_snapshot(db: Session) -> dict[str, Any]:
    """The one query both the model cards and the atlas browser read, so their numbers cannot disagree.

    Two answers, one pass over the same tables: how many structures each organism has, and how many of them each
    model's bytes actually carry. A model badge is a subset of its organism's count, never a separate arithmetic.
    """
    organism_rows = db.execute(
        select(AtlasOrganism.key, func.count(AtlasStructure.id))
        .select_from(AtlasSystem)
        .join(AtlasOrganism, AtlasOrganism.id == AtlasSystem.organism_id)
        .join(AtlasStructure, AtlasStructure.system_id == AtlasSystem.id)
        .group_by(AtlasOrganism.key)).all()
    systems_rows = db.execute(
        select(AtlasOrganism.key, func.count(AtlasSystem.id))
        .select_from(AtlasSystem)
        .join(AtlasOrganism, AtlasOrganism.id == AtlasSystem.organism_id)
        .group_by(AtlasOrganism.key)).all()
    model_rows = db.execute(
        select(Asset.sha256, func.count(func.distinct(AtlasMeshMap.structure_id)))
        .select_from(AtlasMeshMap)
        .join(Asset, Asset.id == AtlasMeshMap.asset_id)
        .where(Asset.deleted_at.is_(None))
        .group_by(Asset.sha256)).all()
    organisms = {key: {"structures": int(n or 0), "systems": 0} for key, n in organism_rows}
    for key, n in systems_rows:
        organisms.setdefault(key, {"structures": 0, "systems": 0})["systems"] = int(n or 0)
    return {"organisms": organisms,
            "models": {sha: int(n or 0) for sha, n in model_rows}}


# ------------------------------------------------------------------ coverage

def coverage(db: Session) -> dict[str, Any]:
    """How much atlas actually reaches a model, so a gap is visible instead of silent."""
    organisms_out = []
    for org in db.scalars(select(AtlasOrganism).order_by(AtlasOrganism.key)):
        systems = list(db.scalars(select(AtlasSystem).where(AtlasSystem.organism_id == org.id)))
        system_ids = [s.id for s in systems]
        structures = 0
        mapped_assets = 0
        if system_ids:
            structures = int(db.scalar(select(func.count()).select_from(AtlasStructure)
                                       .where(AtlasStructure.system_id.in_(system_ids))) or 0)
            mapped_assets = int(db.scalar(select(func.count(func.distinct(AtlasMeshMap.asset_id)))
                                          .join(AtlasStructure, AtlasStructure.id == AtlasMeshMap.structure_id)
                                          .where(AtlasStructure.system_id.in_(system_ids))) or 0)
        organisms_out.append({"key": org.key, "name_ar": org.name_ar, "systems": len(systems),
                              "structures": structures, "mapped_assets": mapped_assets})

    items = list(db.scalars(select(LibraryItem).where(LibraryItem.kind == "model3d").order_by(LibraryItem.id)))
    models_out = []
    for item in items:
        sha = hashlib.sha256(item.model or b"").hexdigest() if item.model else ""
        mapped_structures = 0
        if sha:
            asset_ids = list(db.scalars(select(Asset.id).where(Asset.sha256 == sha, Asset.deleted_at.is_(None))))
            if asset_ids:
                mapped_structures = int(db.scalar(select(func.count(func.distinct(AtlasMeshMap.structure_id)))
                                                  .where(AtlasMeshMap.asset_id.in_(asset_ids))) or 0)
        models_out.append({"library_id": item.id, "title": item.title, "status": item.status,
                           "faculties": item.faculties or [], "mapped": mapped_structures > 0,
                           "structures": mapped_structures})
    return {"organisms": organisms_out, "models": models_out,
            "mapped_models": sum(1 for m in models_out if m["mapped"]),
            "published_models": sum(1 for m in models_out if m["status"] == "published")}
