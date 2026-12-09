"""Built-in atlas content: the BodyParts3D seed and the 45 shipped models, loaded idempotently at deploy.

Nothing here invents anatomy. Names, FMA ids and the parent/child edges come from `atlas_seed.json`, which comes from
the source download (see `NOTICE/bodyparts3d.md`); the rows are written by `app.atlas.import_bodyparts3d`, the same
importer an admin's upload goes through. What this module adds is the part the pack cannot do alone:

* each shipped model is stored once as an asset (same bytes, same asset, every deploy), so a mapping points at a row
  that exists and the atlas can serve the file it maps;
* an organ's mesh name is checked against the model file before the mapping is written, so a mismatch is a skip with a
  reason in the log instead of a mapping that lands on nothing;
* the whole thing is idempotent: a second deploy rewrites the same rows and creates no duplicates.

Two whole-body models ship: `human-body-lite.glb` (5.7 MB, 127k triangles) is the default everywhere, and
`human-body.glb` (10.2 MB, 298k triangles) is the desktop/opt-in one. Both carry the same mesh names, so the seed's
mappings are written on the lite model and copied to the full one: whichever the viewer asks for, every structure
resolves. Nothing here makes the browser fetch either file; that is the viewer's rule (`docs/NOTEBOOK_ATLAS.md`).
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .assets import glb, registry as asset_registry, store as asset_store
from .atlas import importer, import_bodyparts3d
from .models import Asset, User

ROOT = Path(__file__).resolve().parent / "atlas_content"
BODY = "human-body-lite"
BODY_FULL = "human-body"


def _owner_id(db: Session) -> int | None:
    """Atlas assets belong to an admin: the first admin, else the first user. No user at all means no assets yet."""
    row = db.scalar(select(User).where(User.role == "admin").order_by(User.id).limit(1))
    if row is None:
        row = db.scalar(select(User).order_by(User.id).limit(1))
    return None if row is None else row.id


def _asset(db: Session, owner_id: int, data: bytes) -> Asset:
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


def load(db: Session, root: Path = ROOT) -> dict:
    seed = json.loads((root / "atlas_seed.json").read_text("utf-8"))
    organs_meta = json.loads((root / "organ_assets.json").read_text("utf-8"))
    fma_by_slug = {e["slug"]: e["fma"] for e in organs_meta}

    assets: dict[str, int] = {}
    skipped: list[tuple[str, str]] = []
    owner_id = _owner_id(db)
    if owner_id is None:
        skipped.append(("*", "no user exists yet, so no asset rows; the structures and systems still load"))
    else:
        for path in sorted((root / "models").glob("*.glb")):
            data = path.read_bytes()
            names = glb.mesh_names(data) or []
            if path.stem not in (BODY, BODY_FULL) and path.stem not in names:
                skipped.append((path.stem, "the model file has no mesh with that name"))
                continue
            assets[path.stem] = _asset(db, owner_id, data).id

    struct_by_fma = {st.get("fma"): st["key"] for st in seed["structures"] if st.get("fma")}
    structure_keys = {slug: struct_by_fma[fma] for slug, fma in fma_by_slug.items() if fma in struct_by_fma}
    organ_assets = {slug: aid for slug, aid in assets.items() if slug not in (BODY, BODY_FULL)}

    stats = import_bodyparts3d.import_seed(db, seed, assets.get(BODY), organ_assets, structure_keys)
    # The full body carries the same mesh names as the lite one, so the mapping written on lite holds for both.
    if assets.get(BODY) and assets.get(BODY_FULL):
        stats["body_maps_copied"] = importer.copy_maps(db, from_asset_id=assets[BODY], to_asset_id=assets[BODY_FULL])
        # copy_maps only flushes; the importer commits its own rows, so without this commit the copy is lost when the
        # process exits. The drill found it: the full body had an asset and no mappings at all.
        db.commit()
    stats["assets"] = len(assets)
    stats["skipped"] = skipped
    return stats


def main() -> None:
    from .core import db as dbm

    dbm.init_engine()
    session = dbm.new_session()
    stats = load(session)
    print(f"[atlas] systems {stats['systems']}, structures {stats['structures']}, "
          f"mesh rows {stats['mesh_rows']}, models {stats['assets']}, "
          f"full-body maps copied {stats.get('body_maps_copied', 0)}")
    for name, why in stats["skipped"]:
        print(f"[atlas] skipped {name}: {why}")


if __name__ == "__main__":
    main()
