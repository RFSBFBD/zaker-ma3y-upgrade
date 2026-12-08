"""The atlas domain model and the sticker library.

The atlas is what lets an annotation survive a model upgrade: a structure has a key, one model maps mesh names onto
that key, and the notebook stores the key. The sticker library is what makes an educational sticker a first-class
element without a second asset path: the bytes land in the student's own assets and the element points at an id.
"""
from __future__ import annotations

from app.atlas import service as atlas
from app.main import app
from app.models import AtlasStructure
from conftest import make_user
from test_library import GLB, PNG, add, login


def published(ac, h, **over) -> int:
    r = add(ac, h, **over)
    assert r.status_code == 201, r.text
    iid = r.json()["id"]
    ac.post(f"/api/admin/library/{iid}/publish", headers=h)
    return iid


def text_doc(**over) -> dict:
    d = {"schema": "nibras.notebook/v1", "schema_version": 1, "mode": "canvas",
         "elements": [{"id": "e1", "type": "text", "geometry": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.1},
                       "content": {"text": "قلب"}}]}
    d.update(over)
    return d


# ---------------------------------------------------------------- sticker library

def test_sticker_library_shows_only_published_items_of_my_faculty(db):
    make_user(db, phone="01250000061", role="admin", faculty="pharmacy")
    ac, h = login("01250000061")
    mine = published(ac, h, faculties="pharmacy", subjects="anatomy")
    published(ac, h, faculties="human-medicine", subjects="anatomy")            # another faculty
    draft = add(ac, h, faculties="pharmacy", subjects="anatomy").json()["id"]   # never published

    make_user(db, phone="01250000062", faculty="pharmacy")
    c, sh = login("01250000062")
    got = c.get("/api/stickers", headers=sh).json()
    ids = [i["library_id"] for i in got["items"]]
    assert ids == [mine] and draft not in ids
    assert got["categories"] == [{"key": "anatomy", "count": 1}]
    assert got["interactive_count"] == 1        # add() uploads a model, so the item is a 3D sticker


def test_using_a_sticker_copies_it_once_into_my_assets(db):
    make_user(db, phone="01250000063", role="admin", faculty="pharmacy")
    ac, h = login("01250000063")
    iid = published(ac, h, faculties="pharmacy", subjects="anatomy")
    make_user(db, phone="01250000064", faculty="pharmacy")
    c, sh = login("01250000064")

    first = c.post(f"/api/stickers/{iid}/use", headers=sh).json()
    second = c.post(f"/api/stickers/{iid}/use", headers=sh).json()
    assert first["asset_id"] == second["asset_id"]
    assert first["asset_version"] == 1 and first["kind"] == "model3d" and first["interactive"] is True
    assert first["attribution"] and first["library_id"] == iid

    got = c.get(f"/api/assets/{first['asset_id']}", headers=sh)
    assert got.status_code == 200
    assert got.headers["etag"].strip('"')      # the checksum travels with the asset


def test_another_students_sticker_use_does_not_reuse_my_asset(db):
    make_user(db, phone="01250000065", role="admin", faculty="pharmacy")
    ac, h = login("01250000065")
    iid = published(ac, h, faculties="pharmacy", subjects="anatomy")
    make_user(db, phone="01250000066", faculty="pharmacy")
    a1, h1 = login("01250000066")
    make_user(db, phone="01250000067", faculty="pharmacy")
    a2, h2 = login("01250000067")
    x = a1.post(f"/api/stickers/{iid}/use", headers=h1).json()
    y = a2.post(f"/api/stickers/{iid}/use", headers=h2).json()
    assert x["asset_id"] != y["asset_id"]
    assert a2.get(f"/api/assets/{x['asset_id']}", headers=h2).status_code == 404


def test_a_3d_sticker_round_trips_with_its_asset_camera_and_structure(db):
    make_user(db, phone="01250000068", role="admin", faculty="pharmacy")
    ac, h = login("01250000068")
    iid = published(ac, h, faculties="pharmacy", subjects="anatomy")
    make_user(db, phone="01250000069", faculty="pharmacy")
    c, sh = login("01250000069")
    used = c.post(f"/api/stickers/{iid}/use", headers=sh).json()

    doc = text_doc(elements=[{
        "id": "e1", "type": "sticker3d",
        "geometry": {"x": 0.2, "y": 0.2, "w": 0.25, "h": 0.25},
        "content": {"asset_id": used["asset_id"], "asset_version": used["asset_version"],
                    "camera": {"position": [0, 0, 2.6], "target": [0, 0, 0], "zoom": 1},
                    "structure": "atrium", "structure_id": "heart.atrium",
                    "meta": {"frozen": True}},
    }])
    r = c.post("/api/notebooks", json={"title": "ستيكر", "mode": "page", "document": doc}, headers=sh)
    assert r.status_code == 201, r.text
    got = c.get(f"/api/notebooks/{r.json()['id']}", headers=sh).json()["document"]["elements"][0]
    assert got["type"] == "sticker3d"
    assert got["content"]["structure_id"] == "heart.atrium"
    assert got["content"]["structure"] == "atrium"
    assert got["content"]["camera"]["position"] == [0, 0, 2.6]
    assert got["content"]["meta"]["frozen"] is True


def test_a_structure_id_must_be_a_key_not_a_mesh_name(db):
    make_user(db, phone="01250000070", faculty="pharmacy")
    c, h = login("01250000070")
    doc = text_doc(elements=[{
        "id": "e1", "type": "model3d", "geometry": {"x": 0.2, "y": 0.2, "w": 0.2, "h": 0.2},
        "content": {"asset_id": 1, "asset_version": 1, "structure": "Left Atrium", "structure_id": "Left Atrium"},
    }])
    assert c.post("/api/notebooks", json={"title": "x", "document": doc}, headers=h).status_code == 422


# ---------------------------------------------------------------- atlas domain

def seed_atlas(db) -> None:
    atlas.upsert_organism(db, key="human", name_ar="الإنسان", name_en="Human", domain="human")
    atlas.upsert_system(db, key="cardiovascular", organism="human", name_ar="الدوري", name_en="Cardiovascular")
    atlas.upsert_structure(db, key="heart", system="cardiovascular", name_ar="القلب", name_en="Heart", latin="Cor")
    atlas.upsert_structure(db, key="heart.atrium", system="cardiovascular", name_ar="الأذين",
                           name_en="Atrium", parent="heart")
    db.commit()


def test_atlas_tree_nests_structures_under_systems(db):
    make_user(db, phone="01250000071", faculty="human-medicine")
    c, h = login("01250000071")
    seed_atlas(db)
    got = c.get("/api/atlas/tree?organism=human", headers=h).json()
    assert got["organism"]["key"] == "human"
    system = got["systems"][0]
    assert system["key"] == "cardiovascular"
    heart = system["structures"][0]
    assert heart["key"] == "heart" and heart["children"][0]["key"] == "heart.atrium"
    assert c.get("/api/atlas/organisms", headers=h).json()["items"][0]["key"] == "human"


def test_anchor_maps_a_structure_to_meshes_and_admits_when_it_cannot(db):
    make_user(db, phone="01250000072", faculty="human-medicine")
    c, h = login("01250000072")
    seed_atlas(db)

    up = c.post("/api/assets", files={"file": ("m.glb", GLB, "model/gltf-binary")}, headers=h).json()
    other = c.post("/api/assets", files={"file": ("p.png", PNG, "image/png")}, headers=h).json()
    atlas.map_mesh(db, structure="heart.atrium", asset_id=up["id"], mesh_name="atrium")
    db.commit()

    got = c.get(f"/api/atlas/anchor?structure=heart.atrium&asset_id={up['id']}", headers=h).json()
    assert got["meshes"] == ["atrium"] and got["parent"] == "heart" and got["name_en"] == "Atrium"

    # a model that does not represent the structure is not an error: the mesh list is simply empty
    empty = c.get(f"/api/atlas/anchor?structure=heart.atrium&asset_id={other['id']}", headers=h).json()
    assert empty["meshes"] == []

    assert c.get("/api/atlas/anchor?structure=nope.nope", headers=h).status_code == 404


def test_upserting_a_structure_twice_keeps_one_row_and_the_same_key(db):
    """The key is the identity: an importer that runs twice updates names, it does not create a second structure."""
    seed_atlas(db)
    again = atlas.upsert_structure(db, key="heart.atrium", system="cardiovascular", name_ar="الأذين الأيمن",
                                   name_en="Atrium", parent="heart")
    db.commit()
    assert again.key == "heart.atrium"
    assert db.query(AtlasStructure).filter_by(key="heart.atrium").count() == 1
    assert again.name_ar == "الأذين الأيمن"
