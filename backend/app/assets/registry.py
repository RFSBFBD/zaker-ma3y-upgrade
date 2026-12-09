"""Which storage backends exist, in which order, and where a new file goes.

The rule, and the only rule: a new file goes to the first backend with room, in priority order. If no backend has
room the write is refused, and the refusal names every backend with its free space - nothing spills to a backend that
was not chosen for it, and nothing is silently dropped. Every asset row records the backend that holds it, so a read
never guesses.
"""
from __future__ import annotations

import hashlib
import json
import os
import time

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..lectures.storage import media_dir
from ..models import Asset
from . import store as asset_store
from .store import AssetStore, FakeAssetStore, LocalAssetStore, S3AssetStore, StoreUnavailable

__all__ = ["Backend", "QuotaExceeded", "StoreUnavailable", "backends", "place", "read", "usage_by_store",
           "mark_down", "is_down", "reset_health", "report", "move"]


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
        elif kind == "s3":
            # Credentials come from the environment, never from the config list, so the list can be logged.
            store = S3AssetStore(endpoint=row["endpoint"], bucket=row["bucket"],
                                 access_key=os.environ.get("MSP_S3_ACCESS_KEY", ""),
                                 secret_key=os.environ.get("MSP_S3_SECRET_KEY", ""),
                                 region=row.get("region", "auto"))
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


ALERT_AT = 0.85


def report(db: Session) -> dict:
    """What each backend holds, what room it has, whether it answers, and which ones are close to full.

    One query for the bytes and one for the object count, so a number shown twice cannot disagree with itself. A store
    is alerted at 85% of its configured limit; a store with no limit is never alerted, because there is nothing to
    compare against.
    """
    used = usage_by_store(db)
    counts = db.execute(select(Asset.store, func.count(Asset.id))
                        .where(Asset.deleted_at.is_(None)).group_by(Asset.store)).all()
    objects = {(row[0] or "local"): int(row[1]) for row in counts}
    stores = []
    for backend in backends():
        bytes_used = used.get(backend.name, 0)
        pct = None if backend.quota_bytes <= 0 else round(100 * bytes_used / backend.quota_bytes, 1)
        stores.append({
            "store": backend.name,
            "objects": objects.get(backend.name, 0),
            "bytes": bytes_used,
            "limit_bytes": backend.quota_bytes,
            "free_bytes": backend.free(bytes_used),
            "used_pct": pct,
            "healthy": not is_down(backend.name),
            "alert": pct is not None and pct >= ALERT_AT * 100,
        })
    return {"stores": stores, "alerts": [s["store"] for s in stores if s["alert"]],
            "total_bytes": sum(used.values())}


def move(db: Session, *, asset, to: str, dry_run: bool = False) -> dict:
    """Copy one asset's bytes to another backend, check the checksum, record the new place, then delete the old copy.

    The order matters: the row is only updated after the bytes are written, and the old copy is only deleted after the
    commit. A crash in the middle leaves a duplicate, never a missing file.
    """
    target = next((b for b in backends() if b.name == to), None)
    if target is None:
        raise LookupError(f"unknown store: {to}")
    if (asset.store or "local") == to:
        return {"moved": False, "reason": "already in that store"}
    data = read(asset)
    if hashlib.sha256(data).hexdigest() != asset.sha256:
        raise ValueError("checksum_mismatch")
    free = target.free(usage_by_store(db).get(to, 0))
    if free is not None and free < len(data):
        raise QuotaExceeded([{"store": to, "free_bytes": free, "limit_bytes": target.quota_bytes,
                              "needed_bytes": len(data)}])
    if dry_run:
        return {"moved": False, "would_move_bytes": len(data)}
    ext = os.path.splitext(asset.storage_key)[1] or ".bin"
    key = asset_store.key_for(asset.owner_id, asset.sha256, ext)
    target.store.put(key, data)
    old_name, old_key = asset.store or "local", asset.storage_key
    asset.store, asset.storage_key = to, key
    db.commit()
    for backend in backends():
        if backend.name == old_name:
            backend.store.delete(old_key)
    return {"moved": True, "from": old_name, "to": to, "bytes": len(data)}


def published_assets(db: Session) -> list:
    """The assets that back published library content: a published library item's model, or a mapped atlas model.

    This is the whole set the second copy is for. A student's own upload is never in it: their files are their files,
    and replicating them would double every upload and every quota.
    """
    from ..models import AtlasMeshMap, LibraryItem

    shas = {hashlib.sha256(it.model).hexdigest()
            for it in db.scalars(select(LibraryItem).where(LibraryItem.status == "published",
                                                           LibraryItem.model.isnot(None)))}
    mapped = set(db.scalars(select(AtlasMeshMap.asset_id).distinct()))
    if not shas and not mapped:
        return []
    rows = db.scalars(select(Asset).where(Asset.deleted_at.is_(None),
                                          or_(Asset.sha256.in_(shas) if shas else False,
                                              Asset.id.in_(mapped) if mapped else False))).all()
    return list(rows)


def replicate(db: Session, *, to: str, dry_run: bool = False) -> dict:
    """Copy published library content to another backend, and report exactly what is there and what is not.

    A copy, not a move: the row keeps pointing at the store it already uses, so reads do not change. The report counts
    what was copied, what was already there, what failed the checksum, and - separately - how many assets exist that
    this rule deliberately does not replicate, so nobody has to guess what the second copy covers.
    """
    target = next((b for b in backends() if b.name == to), None)
    if target is None:
        raise LookupError(f"unknown store: {to}")
    out: dict = {"copied": [], "already": [], "failed": [], "missing_after": [], "not_replicated": 0}
    wanted = published_assets(db)
    wanted_ids = {a.id for a in wanted}
    out["not_replicated"] = int(db.scalar(select(func.count(Asset.id))
                                          .where(Asset.deleted_at.is_(None))) or 0) - len(wanted_ids)
    for asset in wanted:
        ext = os.path.splitext(asset.storage_key)[1] or ".bin"
        key = asset_store.key_for(asset.owner_id, asset.sha256, ext)
        try:
            if target.store.exists(key):
                out["already"].append(asset.id)
                continue
            data = read(asset)
            if hashlib.sha256(data).hexdigest() != asset.sha256:
                out["failed"].append(asset.id)
                continue
            if not dry_run:
                target.store.put(key, data)
            out["copied"].append(asset.id)
        except (StoreUnavailable, FileNotFoundError, OSError):
            out["failed"].append(asset.id)
    if not dry_run:
        for asset in wanted:
            ext = os.path.splitext(asset.storage_key)[1] or ".bin"
            if not target.store.exists(asset_store.key_for(asset.owner_id, asset.sha256, ext)):
                out["missing_after"].append(asset.id)
    return out
