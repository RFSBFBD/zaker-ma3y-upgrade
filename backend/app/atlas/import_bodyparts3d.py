"""Import the BodyParts3D atlas seed: organism, systems, structures and mesh mappings.

The seed file is generated from the source download by `tools/build_atlas.py`; this module only writes rows.
Nothing anatomical is invented here: names, FMA ids and the parent/child edges come from the seed, which comes
from the source. Arabic names in the seed are translations and are flagged per row with `ar_pending`.

Usage (inside the backend container):

    python -m app.atlas.import_bodyparts3d --seed /data/atlas_seed.json \
        --body-asset 12 --organ heart=13 --organ brain=14

`--body-asset` is the `assets.id` of the whole-body model: its mesh rows are the source file ids (FJ…).
`--organ slug=asset_id` maps a single-organ model, whose one mesh is named after the slug.
"""
from __future__ import annotations

import argparse
import json

from sqlalchemy.orm import Session

from . import service as atlas


def import_seed(db: Session, seed: dict, body_asset_id: int | None,
                organ_assets: dict[str, int],
                structure_keys: dict[str, str] | None = None) -> dict[str, int]:
    """`organ_assets` is slug -> asset id; `structure_keys` is slug -> structure key, for the organs whose slug is
    neither a structure key nor an FMA id in the seed (most of them)."""
    org = seed["organism"]
    atlas.upsert_organism(db, key=org["key"], name_ar=org["name_ar"], name_en=org["name_en"],
                          domain=org.get("domain", "human"), faculties=org.get("faculties"))
    for s in seed["systems"]:
        atlas.upsert_system(db, key=s["key"], organism=org["key"], name_ar=s["name_ar"],
                            name_en=s["name_en"], sort=s.get("sort", 0))
    for st in seed["structures"]:
        atlas.upsert_structure(db, key=st["key"], system=st["system"], name_ar=st["name_ar"],
                               name_en=st["name_en"], latin=st.get("latin", ""),
                               parent=st.get("parent"), sort=st.get("sort", 0))

    written = 0
    if body_asset_id:
        for row in seed["mesh_map"]:
            atlas.map_mesh(db, structure=row["structure"], asset_id=body_asset_id,
                           mesh_name=row["mesh"], note="BodyParts3D 4.0 " + row.get("file", ""))
            written += 1
    for slug, asset_id in organ_assets.items():
        wanted = (structure_keys or {}).get(slug)
        st = next((s for s in seed["structures"] if wanted and s["key"] == wanted), None)
        if st is None:
            st = next((s for s in seed["structures"] if s["key"] == slug or s["fma"] == slug), None)
        if st is None:
            raise SystemExit(f"unknown structure for organ asset: {slug}")
        atlas.map_mesh(db, structure=st["key"], asset_id=asset_id, mesh_name=slug,
                       note="BodyParts3D 4.0 single-organ model")
        written += 1
    db.commit()
    return {"systems": len(seed["systems"]), "structures": len(seed["structures"]), "mesh_rows": written}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", required=True)
    ap.add_argument("--body-asset", type=int, default=None)
    ap.add_argument("--organ", action="append", default=[], metavar="SLUG=ASSET_ID")
    args = ap.parse_args()
    organ_assets = {}
    for item in args.organ:
        slug, _, asset_id = item.partition("=")
        organ_assets[slug] = int(asset_id)

    from ..core.db import SessionLocal  # local import: keeps the module importable in tests
    with SessionLocal() as db:
        print(import_seed(db, json.load(open(args.seed, encoding="utf-8")),
                          args.body_asset, organ_assets))


if __name__ == "__main__":
    main()
