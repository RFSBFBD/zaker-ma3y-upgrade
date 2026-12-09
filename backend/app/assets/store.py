"""The asset storage boundary.

Bytes live behind this interface and nowhere else: the database keeps the id, the version and the checksum,
and the document only ever stores those. Swapping the vendor means implementing these four methods against
an object store and returning that from `store()`; no document, no API shape and no element changes.

Local disk today, under the media directory the app already owns (`MSP_MEDIA_DIR`), sharded by the first two
characters of the key so a directory never holds tens of thousands of files.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from ..lectures.storage import media_dir


class StoreUnavailable(RuntimeError):
    """A backend that holds a file is not reachable right now. Reads fail loudly; nothing is served from elsewhere."""

    def __init__(self, name: str):
        self.name = name
        super().__init__(f"store_unavailable: {name}")


class AssetStore:
    """The four operations the rest of the app may use. Nothing else touches the bytes."""

    def put(self, key: str, data: bytes) -> None:            # noqa: D401 - interface
        raise NotImplementedError

    def read(self, key: str) -> bytes:
        raise NotImplementedError

    def exists(self, key: str) -> bool:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError


class LocalAssetStore(AssetStore):
    """Files under one root. Writes are atomic: a half-written file is never visible under its final name."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _path(self, key: str) -> Path:
        safe = "".join(c for c in key if c.isalnum() or c in "._-")
        if not safe:
            raise ValueError("bad_asset_key")
        return self.root / safe[:2] / safe

    def put(self, key: str, data: bytes) -> None:
        target = self._path(key)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = target.with_suffix(target.suffix + ".part")
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.is_file():
            p.unlink()
        elif p.parent.is_dir() and not any(p.parent.iterdir()):
            shutil.rmtree(p.parent, ignore_errors=True)


class FakeAssetStore(AssetStore):
    """An in-memory backend for tests: same contract, no disk, and a way to take it down on purpose."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.down = False

    def put(self, key: str, data: bytes) -> None:
        if self.down:
            raise StoreUnavailable("fake")
        self.files[key] = data

    def read(self, key: str) -> bytes:
        if self.down:
            raise StoreUnavailable("fake")
        if key not in self.files:
            raise FileNotFoundError(key)
        return self.files[key]

    def exists(self, key: str) -> bool:
        return key in self.files

    def delete(self, key: str) -> None:
        self.files.pop(key, None)


_store: AssetStore | None = None


def store() -> AssetStore:
    global _store
    if _store is None:
        _store = LocalAssetStore(media_dir() / "assets")
    return _store


def override() -> AssetStore | None:
    """The store a test (or a one-off switch) installed. When set, the `local` backend uses it."""
    return _store


def set_store(s: AssetStore | None) -> None:
    """Tests (and a future object-store switch) replace the store here."""
    global _store
    _store = s


def key_for(owner_id: int, sha256: str, ext: str) -> str:
    return f"{owner_id:x}-{sha256}{ext}"
