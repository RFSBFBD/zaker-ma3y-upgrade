"""Importing atlas content, tying it to mesh names, and what a student sees when a model is not mapped.

The rule these tests defend: a mapping is checked against the model file itself, and a student's copy of a library
model inherits the mapping, because the copy is a copy of the same bytes and the annotation has to land on the right
structure in every copy, not only in the admin's.
"""
from __future__ import annotations

import json

from app.assets import glb
from conftest import make_user
from test_atlas import published
from test_library import FORM, GLB, PNG, login


def renamed_glb(name: str) -> bytes:
    """A valid GLB with the same geometry and a different mesh name, so two library models can differ in bytes."""
    clen = int.from_bytes(GLB[12:16], "little")
    doc = json.loads(GLB[20:20 + clen])
    for row in (doc.get("meshes") or []) + (doc.get("nodes") or []):
        if row.get("name"):
            row["name"] = name
    raw = json.dumps(doc, separators=(",", ":")).encode()
    raw += b" " * ((4 - len(raw) % 4) % 4)
    body = len(raw).to_bytes(4, "little") + b"JSON" + raw + GLB[20 + clen:]
    return b"glTF" + (2).to_bytes(4, "little") + (12 + len(body)).to_bytes(4, "little") + body


def published_glb(ac, h, data: bytes) -> int:
    r = ac.post("/api/admin/library", data=FORM,
                files={"preview": ("p.png", PNG, "image/png"), "model": ("m.glb", data, "model/gltf-binary")},
                headers=h)
    assert r.status_code == 201, r.text
    item = r.json()["id"]
    ac.post(f"/api/admin/library/{item}/publish", headers=h)
    return item

MESH = glb.mesh_names(GLB)[0]

TREE = {
    "organism": {"key": "human", "name_ar": "الإنسان", "name_en": "Human"},
    "systems": [{
        "key": "urinary", "name_ar": "الجهاز البولي", "name_en": "Urinary", "sort": 1,
        "structures": [{"key": "kidney", "name_ar": "كلية", "name_en": "Kidney",
                        "children": [{"key": "kidney.right", "name_ar": "كلية يمنى", "name_en": "Right kidney"}]}],
    }],
}


def admin(db, phone="01260000001"):
    make_user(db, phone=phone, role="admin")
    return login(phone)


def test_importing_the_same_tree_twice_keeps_one_row_per_key(db):
    ac, h = admin(db)
    first = ac.post("/api/admin/atlas/import", json=TREE, headers=h)
    assert first.status_code == 200, first.text
    assert first.json() == {"organisms": 1, "systems": 1, "structures": 2}

    again = ac.post("/api/admin/atlas/import", json=TREE, headers=h)
    assert again.status_code == 200 and again.json()["structures"] == 2

    orgs = ac.get("/api/atlas/organisms", headers=h).json()["items"]
    human = next(o for o in orgs if o["key"] == "human")
    assert human["structures"] == 2 and human["systems"] == 1        # coverage is visible before opening anything

    tree = ac.get("/api/atlas/tree?organism=human", headers=h).json()
    kidney = tree["systems"][0]["structures"][0]
    assert kidney["key"] == "kidney" and kidney["children"][0]["key"] == "kidney.right"


def test_a_bad_key_is_refused_not_repaired(db):
    ac, h = admin(db)
    bad = {"organism": {"key": "human", "name_ar": "الإنسان"},
           "systems": [{"key": "urinary", "name_ar": "البولي",
                        "structures": [{"key": "Kidney Right!", "name_ar": "كلية"}]}]}
    r = ac.post("/api/admin/atlas/import", json=bad, headers=h)
    assert r.status_code == 422 and r.json()["detail"] == "bad_structure_key"


def test_a_mapping_must_name_a_mesh_the_file_reports(db):
    ac, h = admin(db)
    ac.post("/api/admin/atlas/import", json=TREE, headers=h)
    item = published(ac, h)

    r = ac.post("/api/admin/atlas/map", headers=h, json={"library_id": item, "mappings": [
        {"mesh": MESH, "structure": "kidney.right"},
        {"mesh": "mesh_that_is_not_in_the_file", "structure": "kidney"},
    ]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["checked_against_file"] is True
    assert body["mapped"] == [{"mesh": MESH, "structure": "kidney.right"}]
    assert body["unknown"] == ["mesh_that_is_not_in_the_file"]

    got = ac.get(f"/api/atlas/assets/{body['asset_id']}", headers=h).json()
    assert got["mapped"] is True and got["mesh_count"] == 1
    assert got["structures"][0]["key"] == "kidney.right" and got["structures"][0]["meshes"] == [MESH]


def test_a_student_copy_of_a_mapped_model_carries_the_mapping(db):
    ac, h = admin(db)
    ac.post("/api/admin/atlas/import", json=TREE, headers=h)
    item = published(ac, h)
    ac.post("/api/admin/atlas/map", headers=h, json={"library_id": item,
                                                     "mappings": [{"mesh": MESH, "structure": "kidney.right"}]})

    make_user(db, phone="01260000002", role="student")
    sc, sh = login("01260000002")
    used = sc.post(f"/api/stickers/{item}/use", headers=sh)
    assert used.status_code == 200, used.text
    asset_id = used.json()["asset_id"]

    lookup = sc.get(f"/api/atlas/lookup?asset_id={asset_id}&mesh={MESH}", headers=sh).json()
    assert lookup["structure_id"] == "kidney.right"
    assert sc.get(f"/api/atlas/assets/{asset_id}", headers=sh).json()["mapped"] is True


def test_a_model_with_no_mapping_reports_itself_as_unmapped(db):
    make_user(db, phone="01260000003", role="student")
    c, h = login("01260000003")
    up = c.post("/api/assets", files={"file": ("k.glb", GLB, "model/gltf-binary")}, headers=h)
    assert up.status_code == 201, up.text
    got = c.get(f"/api/atlas/assets/{up.json()['id']}", headers=h).json()
    assert got == {"asset_id": up.json()["id"], "mapped": False, "mesh_count": 0, "structures": []}


def test_coverage_is_admin_only_and_shows_the_gap(db):
    ac, h = admin(db)
    ac.post("/api/admin/atlas/import", json=TREE, headers=h)
    mapped_item = published(ac, h)
    ac.post("/api/admin/atlas/map", headers=h, json={"library_id": mapped_item,
                                                     "mappings": [{"mesh": MESH, "structure": "kidney.right"}]})
    unmapped_item = published_glb(ac, h, renamed_glb("some_other_mesh"))

    make_user(db, phone="01260000004", role="student")
    sc, sh = login("01260000004")
    assert sc.get("/api/admin/atlas/coverage", headers=sh).status_code == 403

    cov = ac.get("/api/admin/atlas/coverage", headers=h).json()
    assert cov["organisms"][0]["structures"] == 2
    models = {m["library_id"]: m for m in cov["models"]}
    assert models[mapped_item]["mapped"] is True and models[mapped_item]["structures"] == 1
    assert models[unmapped_item]["mapped"] is False
    assert cov["mapped_models"] == 1 and cov["published_models"] == 2


def test_two_library_items_with_the_same_bytes_share_the_mapping(db):
    """A model published twice is the same file, so it must not read as unmapped the second time."""
    ac, h = admin(db)
    ac.post("/api/admin/atlas/import", json=TREE, headers=h)
    first = published(ac, h)
    ac.post("/api/admin/atlas/map", headers=h, json={"library_id": first,
                                                     "mappings": [{"mesh": MESH, "structure": "kidney.right"}]})
    twin = published(ac, h)                       # same GLB bytes, different library row
    cov = ac.get("/api/admin/atlas/coverage", headers=h).json()
    models = {m["library_id"]: m for m in cov["models"]}
    assert models[twin]["mapped"] is True and models[twin]["structures"] == 1
