"""Where the bytes go.

The rest of the app never touches a filesystem path directly: it asks for the storage backend and hands it a key.
Today there is one implementation, `LocalStorage`, which writes under `MSP_MEDIA_DIR` exactly as the code always has,
so behaviour does not change. The point of the interface is that an S3-compatible or Neon Object Storage backend can be
added later without editing the upload pipeline, the quota accounting or the purge pass.

Nothing durable lives in this layer by design: originals are deleted after conversion and the student's real data is in
PostgreSQL (see docs/STORAGE_ARCHITECTURE.md).
"""
from __future__ import annotations
import os
from pathlib import Path
from typing import Iterable, Protocol


class Storage(Protocol):
    """The smallest set of operations the pipeline needs. Keys are opaque strings, never user-supplied names."""

    def put_bytes(self, key: str, data: bytes) -> str: ...
    def adopt(self, source_path: str, key: str) -> str: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...
    def size(self, key: str) -> int: ...
    def list(self, suffix: str) -> Iterable[str]: ...
    def health(self) -> bool: ...


class LocalStorage:
    """A private directory on the machine running the API or the worker.

    Files are created 0600 and named by the caller (a content hash plus the upload id), so a student's filename can
    never reach a path. On a platform with an ephemeral disk this is temporary by design.
    """

    def __init__(self, root: Path | str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root / key

    def ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def put_bytes(self, key: str, data: bytes) -> str:
        self.ensure()
        path = self._path(key)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return str(path)

    def adopt(self, source_path: str, key: str) -> str:
        """Move a spooled file into its final key. A rename in the same directory, so no bytes are copied."""
        self.ensure()
        path = self._path(key)
        os.replace(source_path, path)
        return str(path)

    def delete(self, key: str) -> None:
        """A key that is already gone is not an error: the purge pass runs after crashes too."""
        if not key:
            return
        try:
            os.remove(key)
        except FileNotFoundError:
            pass

    def exists(self, key: str) -> bool:
        return bool(key) and Path(key).exists()

    def size(self, key: str) -> int:
        try:
            return Path(key).stat().st_size
        except OSError:
            return 0

    def list(self, suffix: str) -> Iterable[str]:
        self.ensure()
        return [str(p) for p in self.root.glob(f"*{suffix}")]

    def health(self) -> bool:
        """Writable and readable right now. The admin console shows this so a broken volume is visible early."""
        try:
            probe = self.put_bytes(".health", b"ok")
            ok = self.size(probe) == 2
            self.delete(probe)
            return ok
        except OSError:
            return False


def storage_key(sha: str, upload_id: int) -> str:
    """The one place a stored name is built: the content hash and the upload id, never the student's file name."""
    return f"{sha[:16]}-{upload_id}.bin"
