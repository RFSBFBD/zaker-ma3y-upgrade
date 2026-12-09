"""The storage report, the 85% alert, and a move that keeps the checksum and the row honest."""
from __future__ import annotations

import hashlib
import json

import pytest

from app.assets import registry
from app.assets.store import LocalAssetStore, set_store
from app.models import Asset
from conftest import make_user
from test_library import login


@pytest.fixture(autouse=True)
def temp_store(tmp_path):
    set_store(LocalAssetStore(tmp_path / "assets"))
    registry.reset_health()
    yield
    set_store(None)
    registry.reset_health()


def spec(*rows):
    return json.dumps([dict(name=n, kind="fake", quota_bytes=q, priority=i + 1) for i, (n, q) in enumerate(rows)])


def add(db, u, data: bytes, store: str) -> Asset:
    sha = hashlib.sha256(data).hexdigest()
    name, key = registry.place(db, data=data, owner_id=u.id, sha=sha, ext=".png") if store == "auto" else (store, None)
    if key is None:
        for backend in registry.backends():
            if backend.name == store:
                key = f"{u.id:x}-{sha}.png"
                backend.store.put(key, data)
    a = Asset(owner_id=u.id, kind="image", mime="image/png", byte_size=len(data), sha256=sha, version=1,
              storage_key=key, store=store if store != "auto" else name)
    db.add(a)
    db.commit()
    return a


def test_report_counts_and_alerts_at_85(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("a", 1000), ("b", 100000)))
    u = make_user(db, phone="01099990031")
    add(db, u, b"x" * 850, "a")
    add(db, u, b"y" * 100, "b")
    rep = registry.report(db)
    stores = {s["store"]: s for s in rep["stores"]}
    assert stores["a"]["bytes"] == 850 and stores["a"]["free_bytes"] == 150
    assert stores["a"]["used_pct"] == 85.0 and stores["a"]["alert"] is True
    assert stores["b"]["alert"] is False
    assert rep["alerts"] == ["a"] and rep["total_bytes"] == 950


def test_move_copies_verifies_and_updates_the_row(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("a", 0), ("b", 0)))
    u = make_user(db, phone="01099990032")
    data = b"hello-bytes"
    a = add(db, u, data, "auto")
    out = registry.move(db, asset=a, to="b")
    assert out["moved"] and out["from"] == "a" and out["to"] == "b"
    assert a.store == "b" and registry.read(a) == data
    old = [b for b in registry.backends() if b.name == "a"][0]
    assert old.store.files == {}  # the old copy is deleted only after the row is committed


def test_move_refuses_when_the_target_has_no_room(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("a", 0), ("b", 4)))
    u = make_user(db, phone="01099990033")
    a = add(db, u, b"0123456789", "auto")
    with pytest.raises(registry.QuotaExceeded):
        registry.move(db, asset=a, to="b")
    assert a.store == "a" and registry.read(a) == b"0123456789"


def test_admin_only_report_endpoint(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("a", 1000)))
    make_user(db, phone="01099990034")
    c, h = login("01099990034")
    assert c.get("/api/admin/storage", headers=h).status_code == 403
    make_user(db, phone="01099990035", role="admin")
    c2, h2 = login("01099990035")
    r = c2.get("/api/admin/storage", headers=h2)
    assert r.status_code == 200, r.text
    assert r.json()["stores"][0]["store"] == "a"


def test_replication_covers_published_library_content_only(db, monkeypatch):
    """The second copy is for what the platform ships and has published. A student's upload is counted, not copied."""
    from sqlalchemy import select

    from app import library_pack
    from app.atlas import importer
    from app.models import LibraryItem

    monkeypatch.setenv("MSP_ASSET_STORES", spec(("a", 0), ("b", 0)))
    u = make_user(db, phone="01099990041", role="admin")
    library_pack.load_pack(db)
    library_pack.publish_shipped(db)
    item = db.scalar(select(LibraryItem).where(LibraryItem.status == "published",
                                              LibraryItem.model.isnot(None)).limit(1))
    canon = importer.canonical_asset(db, item=item, owner_id=u.id)
    db.commit()
    student = add(db, u, b"a-student-upload", "auto")
    assert canon.store == student.store == "a"

    out = registry.replicate(db, to="b")
    assert canon.id in out["copied"] and student.id not in out["copied"]
    assert out["missing_after"] == []
    assert out["not_replicated"] >= 1
    target = [b for b in registry.backends() if b.name == "b"][0]
    assert target.store.files  # the published model is there
    assert all(b"a-student-upload" not in v for v in target.store.files.values())
    # a second run finds everything already there
    again = registry.replicate(db, to="b")
    assert canon.id in again["already"] and again["copied"] == []
