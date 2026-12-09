"""Load atlas content from a file: `python -m app.atlas_import path.json`.

Two shapes are accepted, because two kinds of content arrive separately:

    {"organism": {...}, "systems": [...]}      a structure tree
    {"library_id": 12, "mappings": [...]}      mesh names of one library model, tied to structure keys

Both are idempotent, so a corrected file is simply run again. Nothing here is student-facing: a model with no
mapping stays usable, and the editor says so instead of pretending.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def run(payload: dict) -> dict:
    from .assets import store as asset_store
    from .atlas import importer
    from .core import db as dbm
    from .models import LibraryItem

    dbm.init_engine()
    session = dbm.new_session()
    try:
        if "systems" in payload or "organism" in payload:
            out = importer.import_tree(session, payload)
            session.commit()
            return out
        item = session.get(LibraryItem, int(payload["library_id"]))
        if item is None:
            raise SystemExit("library item not found")
        admin_id = int(payload.get("owner_id") or 0)
        if not admin_id:
            raise SystemExit("owner_id is required to own the canonical asset")
        asset = importer.canonical_asset(session, item=item, owner_id=admin_id)
        data = asset_store.store().read(asset.storage_key)
        out = importer.map_asset(session, asset_id=asset.id, mappings=payload.get("mappings") or [], data=data)
        session.commit()
        return {"asset_id": asset.id, **out}
    finally:
        session.close()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("usage: python -m app.atlas_import path.json")
    print(json.dumps(run(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))), ensure_ascii=False, indent=2))
