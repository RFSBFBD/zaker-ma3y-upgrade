"""Which storage backends exist, in which order, and where a new file goes.

The rule, and the only rule: a new file goes to the first backend with room, in priority order. If no backend has
room the write is refused, and the refusal names every backend with its free space - nothing spills to a backend that
was not chosen for it, and nothing is silently dropped. Every asset row records the backend that holds it, so a read
never guesses.
"""
from __future__ import annotations

import json
import os
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..lectures.storage import media_dir
from ..models import Asset
from . import store as asset_store
from .store import AssetStore, FakeAssetStore, LocalAssetStore, StoreUnavailable

__all__ = ["Backend", "QuotaExceeded", "StoreUnavailable", "backends", "place", "read", "usage_by_store",
           "mark_down", "is_down", "reset_health"]


class QuotaExceeded(RuntimeError):
    """No backend had room. `stores` is what the caller is told: each backend and the room it actually has."""

    def __init__(self, stores: list[dict]):
        self.stores = stores
        super().__init__("quota_exceeded")


class Backend:
    def __init__(self, name: str, store: AssetStore, quota_bytes: int, priority: int):
        self.name, self.store, self.quota_bytes, self.priority = name, store, quota_bytes, priority

    def free(self, used: int) -> int | None:
        """Room left in bytes, or None when this backend has no limit."""
        return None if self.quota_bytes <= 0 else max(0, self.quota_bytes - used)

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Backend {self.name} quota={self.quota_bytes}>"


_down: dict[str, float] = {}
# In-memory backends must outlive one call: a file written by `place` has to be there when `read` looks for it.
_fakes: dict[str, FakeAssetStore] = {}


def mark_down(name: str, seconds: int = 60) -> None:
    _down[name] = time.time() + seconds


def reset_health() -> None:
    _down.clear()
    _fakes.clear()


def is_down(name: str) -> bool:
    until = _down.get(name)
    if until is None:
        return False
    if until < time.time():
        _down.pop(name, None)
        return False
    return True


def backends() -> list[Backend]:
    """The configured backends, highest priority first. `MSP_ASSET_STORES` is a JSON list; one local disk otherwise."""
    spec = os.environ.get("MSP_ASSET_STORES", "").strip()
    rows = json.loads(spec) if spec else [{
        "name": "local", "kind": "local", "priority": 1,
        "quota_bytes": int(os.environ.get("MSP_ASSET_STORE_QUOTA_BYTES") or 0),
    }]
    out: list[Backend] = []
    for row in rows:
        name, kind = row["name"], row.get("kind", "local")
        if kind == "local":
            root = media_dir() / "assets" if name == "local" else media_dir() / f"assets-{name}"
            # An explicitly installed store wins for `local`, so tests (and a one-off switch) keep their isolation.
            store: AssetStore = (asset_store.override() if name == "local" else None) or LocalAssetStore(root)
        elif kind == "fake":
            store = _fakes.setdefault(name, FakeAssetStore())
        else:
            raise ValueError(f"unknown store kind: {kind}")
        out.append(Backend(name, store, int(row.get("quota_bytes") or 0), int(row.get("priority") or 100)))
    return sorted(out, key=lambda b: b.priority)


def usage_by_store(db: Session) -> dict[str, int]:
    rows = db.execute(select(Asset.store, func.coalesce(func.sum(Asset.byte_size), 0))
                      .where(Asset.deleted_at.is_(None)).group_by(Asset.store)).all()
    return {(r[0] or "local"): int(r[1]) for r in rows}


def place(db: Session, *, data: bytes, owner_id: int, sha: str, ext: str) -> tuple[str, str]:
    """Write the bytes to the first backend with room and return (backend name, storage key)."""
    used = usage_by_store(db)
    report: list[dict] = []
    for backend in backends():
        free = backend.free(used.get(backend.name, 0))
        if free is None or free >= len(data):
            key = asset_store.key_for(owner_id, sha, ext)
            backend.store.put(key, data)
            return backend.name, key
        report.append({"store": backend.name, "free_bytes": free, "limit_bytes": backend.quota_bytes,
                       "needed_bytes": len(data)})
    raise QuotaExceeded(report)


def read(asset) -> bytes:
    """Read an asset's bytes from the backend its row records. A backend that is down raises StoreUnavailable."""
    name = getattr(asset, "store", None) or "local"
    for backend in backends():
        if backend.name != name:
            continue
        if is_down(name):
            raise StoreUnavailable(name)
        return backend.store.read(asset.storage_key)
    raise StoreUnavailable(name)
