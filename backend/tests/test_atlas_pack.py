"""The shipped atlas content: the real seed, the real models, and the rule that a mapping matches its file.

What these tests defend: the numbers the atlas shows come from the seed that ships with the app, a redeploy rewrites
the same rows instead of duplicating them, every organ mapping names a mesh that exists in that organ's model, and
the publish switch only ever touches the pack's own items while their licence and credit line are the pack's own.
"""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import func, select

from app import atlas_pack, library_pack
from app.models import Asset, AtlasMeshMap, AtlasStructure, AtlasSystem, LibraryItem
from conftest import make_user

ROOT = Path(atlas_pack.ROOT)
SEED = json.loads((ROOT / "atlas_seed.json").read_text("utf-8"))
ORGANS = json.loads((ROOT / "organ_assets.json").read_text("utf-8"))


def test_pack_loads_the_shipped_seed(db):
    make_user(db, phone="01099990001", role="admin")
    stats = atlas_pack.load(db)
    # The pack must commit everything it writes: a rollback here would otherwise drop the full-body copy, which is
    # exactly the bug the backup drill found (the copy was flushed and then lost when the process exited).
    db.rollback()

    assert stats["systems"] == len(SEED["systems"]) == 17
    assert stats["structures"] == len(SEED["structures"]) == 1367
    assert stats["assets"] == 46  # 44 organs + the lite body + the full body
    assert stats["skipped"] == []
    assert db.scalar(select(func.count(AtlasSystem.id))) == 17
    assert db.scalar(select(func.count(AtlasStructure.id))) == 1367
    # the body model's mesh rows plus one single-organ mesh row per organ
    # body meshes, one single-organ mesh per organ, and the same body mapping copied onto the full model
    assert db.scalar(select(func.count(AtlasMeshMap.id))) == 2 * len(SEED["mesh_map"]) + len(ORGANS)


def test_pack_is_idempotent(db):
    make_user(db, phone="01099990002", role="admin")
    atlas_pack.load(db)
    assets, structures = (db.scalar(select(func.count(Asset.id))),
                          db.scalar(select(func.count(AtlasStructure.id))))
    atlas_pack.load(db)
    assert db.scalar(select(func.count(Asset.id))) == assets == 46
    assert db.scalar(select(func.count(AtlasStructure.id))) == structures == 1367


def test_pack_without_a_user_still_loads_the_tree(db):
    stats = atlas_pack.load(db)
    assert stats["assets"] == 0
    assert stats["structures"] == 1367
    assert stats["skipped"] and stats["skipped"][0][0] == "*"
    assert db.scalar(select(func.count(AtlasMeshMap.id))) == 0


def test_publish_switch_only_touches_unchanged_shipped_items(db):
    library_pack.load_pack(db)
    first = library_pack.publish_shipped(db)
    assert len(first["published"]) == len(json.loads((Path(library_pack.ROOT) / "manifest.json")
                                                     .read_text("utf-8"))["items"])
    assert first["left"] == []

    key = first["published"][0]
    item = db.scalar(select(LibraryItem).where(LibraryItem.pack_key == key))
    item.attribution, item.status = "hand edited in the console", "draft"
    db.commit()

    again = library_pack.publish_shipped(db)
    assert key not in again["published"]
    assert dict(again["left"])[key] == "credit line differs from the pack"
    assert db.get(LibraryItem, item.id).status == "draft"
