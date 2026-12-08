"""Assets: upload, dedupe, owner scoping, bytes, and the notebook pin check.

The store is swapped for a temporary directory in these tests, so nothing is written into the app's media
directory and the boundary itself (the four methods) is what gets exercised.
"""
from __future__ import annotations

import hashlib

import pytest

from app.assets.store import LocalAssetStore, set_store
from conftest import make_user
from test_library import login
from test_notebook_engine import create, doc, save

# 24 bytes: the PNG signature, the IHDR length and tag, then width=2 and height=3. Enough for the sniff and the
# dimension parser; the rest of a real file is irrelevant to this layer.
PNG = bytes.fromhex("89504e470d0a1a0a0000000d494844520000000200000003") + b"\x00" * 48


@pytest.fixture(autouse=True)
def temp_store(tmp_path):
    set_store(LocalAssetStore(tmp_path / "assets"))
    yield
    set_store(None)


def upload(c, h, data: bytes = PNG, name: str = "x.png"):
    return c.post("/api/assets", files={"file": (name, data, "image/png")}, headers=h)


def test_upload_stores_bytes_and_reports_id_version_and_checksum(db):
    make_user(db, phone="01250000051")
    c, h = login("01250000051")
    r = upload(c, h)
    assert r.status_code == 201, r.text
    a = r.json()
    assert a["mime"] == "image/png" and a["kind"] == "image" and a["version"] == 1
    assert a["sha256"] == hashlib.sha256(PNG).hexdigest() and a["byte_size"] == len(PNG)
    assert (a["width"], a["height"]) == (2, 3)
    assert a["url"] == f"/api/assets/{a['id']}"

    got = c.get(f"/api/assets/{a['id']}", headers=h)
    assert got.status_code == 200 and got.content == PNG
    assert got.headers["content-type"] == "image/png"
    assert got.headers["etag"].strip('"') == a["sha256"]
    assert "immutable" in got.headers["cache-control"]


def test_same_bytes_twice_returns_the_same_asset(db):
    make_user(db, phone="01250000052")
    c, h = login("01250000052")
    first = upload(c, h).json()
    second = upload(c, h).json()
    assert first["id"] == second["id"]
    assert len(c.get("/api/assets", headers=h).json()["items"]) == 1


def test_asset_is_owner_scoped(db):
    make_user(db, phone="01250000053")
    make_user(db, phone="01250000054")
    c1, h1 = login("01250000053")
    c2, h2 = login("01250000054")
    a = upload(c1, h1).json()
    assert c2.get(f"/api/assets/{a['id']}", headers=h2).status_code == 404
    assert c2.get(f"/api/assets/{a['id']}/meta", headers=h2).status_code == 404
    assert c2.get("/api/assets", headers=h2).json()["items"] == []


def test_unsupported_and_empty_files_are_refused(db):
    make_user(db, phone="01250000055")
    c, h = login("01250000055")
    assert upload(c, h, b"not an image at all").status_code == 415
    assert upload(c, h, b"").status_code == 422


def test_notebook_pin_must_match_the_stored_version_and_owner(db):
    make_user(db, phone="01250000056")
    make_user(db, phone="01250000057")
    c, h = login("01250000056")
    c2, h2 = login("01250000057")
    a = upload(c, h).json()

    d = doc("صورة")
    d["elements"].append({"id": "e2", "type": "image",
                          "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.2},
                          "content": {"asset_id": a["id"], "asset_version": 1},
                          "refs": [{"kind": "upload", "id": a["id"], "version": 1}]})
    nb = create(c, h, document=d)
    assert nb.status_code == 201, nb.text

    stale = doc("صورة")
    stale["elements"].append({"id": "e2", "type": "image",
                              "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.2},
                              "content": {"asset_id": a["id"], "asset_version": 7},
                              "refs": [{"kind": "upload", "id": a["id"], "version": 1}]})
    r = create(c, h, document=stale)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "asset_version_stale"

    foreign = doc("صورة")
    foreign["elements"].append({"id": "e2", "type": "image",
                                "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.2},
                                "content": {"asset_id": a["id"], "asset_version": 1},
                          "refs": [{"kind": "upload", "id": a["id"], "version": 1}]})
    r2 = create(c2, h2, document=foreign)
    assert r2.status_code == 422 and r2.json()["detail"]["code"] == "asset_not_found"


def test_deleted_asset_disappears_from_the_picker(db):
    make_user(db, phone="01250000058")
    c, h = login("01250000058")
    a = upload(c, h).json()
    assert c.delete(f"/api/assets/{a['id']}", headers=h).status_code == 204
    assert c.get("/api/assets", headers=h).json()["items"] == []
    assert c.get(f"/api/assets/{a['id']}", headers=h).status_code == 404
