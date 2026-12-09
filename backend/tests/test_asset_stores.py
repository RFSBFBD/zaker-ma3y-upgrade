"""Where a new file goes, what a refusal says, and what a read does when the backend holding it is down.

The rules these tests defend: first backend with room wins, in priority order; when none has room the write is refused
with every backend's real free space (nothing spills); every asset row records its backend; a backend that is down is
a 503, never a silent read from somewhere else.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.assets import registry
from app.assets.store import LocalAssetStore, set_store
from app.models import Asset
from conftest import make_user
from test_library import login

PNG = bytes.fromhex("89504e470d0a1a0a0000000d494844520000000200000003") + b"\x00" * 48


@pytest.fixture(autouse=True)
def temp_store(tmp_path):
    set_store(LocalAssetStore(tmp_path / "assets"))
    registry.reset_health()
    yield
    set_store(None)
    registry.reset_health()


def spec(*rows):
    return json.dumps([dict(name=n, kind="fake", quota_bytes=q, priority=i + 1) for i, (n, q) in enumerate(rows)])


def test_first_backend_with_room_wins_and_the_row_records_it(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("small", 1000), ("big", 100000)))
    u = make_user(db, phone="01099990021")
    db.add(Asset(owner_id=u.id, kind="image", mime="image/png", byte_size=900, sha256="a" * 64,
                 version=1, storage_key="k0", store="small"))
    db.commit()

    name, key = registry.place(db, data=b"x" * 200, owner_id=u.id, sha="b" * 64, ext=".png")
    assert name == "big"
    assert registry.read(Asset(store=name, storage_key=key)) == b"x" * 200


def test_refusal_names_every_backend_and_writes_nothing(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("a", 10), ("b", 20)))
    u = make_user(db, phone="01099990022")
    with pytest.raises(registry.QuotaExceeded) as err:
        registry.place(db, data=b"x" * 100, owner_id=u.id, sha="c" * 64, ext=".png")
    stores = {s["store"]: s for s in err.value.stores}
    assert stores["a"]["free_bytes"] == 10 and stores["b"]["free_bytes"] == 20
    assert all(s["needed_bytes"] == 100 for s in err.value.stores)
    for backend in registry.backends():
        assert backend.store.files == {}  # nothing was written anywhere


def test_a_backend_without_a_limit_always_takes_it(db, monkeypatch):
    monkeypatch.setenv("MSP_ASSET_STORES", spec(("free", 0)))
    u = make_user(db, phone="01099990023")
    name, _ = registry.place(db, data=b"y" * 5_000_000, owner_id=u.id, sha="d" * 64, ext=".png")
    assert name == "free"


def test_upload_records_the_backend_and_a_down_store_is_503(db, monkeypatch):
    make_user(db, phone="01099990024")
    c, h = login("01099990024")
    r = c.post("/api/assets", files={"file": ("x.png", PNG, "image/png")}, headers=h)
    assert r.status_code == 201, r.text
    asset = db.scalar(select(Asset).where(Asset.id == r.json()["id"]))
    assert asset.store == "local"
    assert c.get(f"/api/assets/{asset.id}", headers=h).content == PNG

    registry.mark_down("local", 60)
    down = c.get(f"/api/assets/{asset.id}", headers=h)
    assert down.status_code == 503
    assert down.json()["detail"]["code"] == "store_unavailable"
    assert down.json()["detail"]["store"] == "local"


def test_delete_takes_the_empty_shard_directory_with_it(tmp_path):
    """The move command found this: deleting a file left one empty shard directory behind per asset."""
    store = LocalAssetStore(tmp_path / "assets")
    store.put("1-abc.png", b"x")
    assert (tmp_path / "assets" / "1-").is_dir()
    store.delete("1-abc.png")
    assert not (tmp_path / "assets" / "1-").exists()
