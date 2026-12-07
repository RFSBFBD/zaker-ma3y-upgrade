"""Backend implementations behind the storage interface.

`r2` talks to Cloudflare R2 through its S3-compatible API; boto3 is imported lazily so a dev or test
run never needs it. `local` keeps bytes in the media folder and serves them through the app, which is
what the test suite and a laptop use.
"""
from __future__ import annotations
import hashlib
import os
import tempfile
from pathlib import Path
from typing import BinaryIO, Protocol

from ..core.config import get_settings


class StorageError(Exception):
    """A storage problem the caller can show as a calm message: unavailable, too large, gone."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class StorageBackend(Protocol):
    name: str

    def presign_put(self, key: str, content_type: str, expires: int = 900) -> dict:
        """How the browser should send the bytes: {"url", "method", "headers"}."""

    def save(self, key: str, src: BinaryIO, max_bytes: int) -> int:
        """Server-side write (local backend, Drive imports, tests). Returns the stored size."""

    def stat(self, key: str) -> int | None:
        """Size of the stored object, or None when it is not there."""

    def delete(self, key: str) -> None: ...


class LocalBackend:
    name = "local"

    def __init__(self, root: Path | None = None):
        self.root = Path(root or get_settings().media_dir) / "objects"

    def _path(self, key: str) -> Path:
        safe = key.replace("..", "_").lstrip("/")
        p = self.root / safe
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        return p

    def presign_put(self, key: str, content_type: str, expires: int = 900) -> dict:
        return {"url": f"/api/files/blob/{key}", "method": "PUT", "headers": {"Content-Type": content_type}}

    def save(self, key: str, src: BinaryIO, max_bytes: int) -> int:
        p = self._path(key)
        total = 0
        with open(p, "wb") as out:
            while chunk := src.read(1024 * 256):
                total += len(chunk)
                if total > max_bytes:
                    out.close()
                    p.unlink(missing_ok=True)
                    raise StorageError("file_too_large")
                out.write(chunk)
        return total

    def stat(self, key: str) -> int | None:
        p = self._path(key)
        return p.stat().st_size if p.exists() else None

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class R2Backend:
    """Cloudflare R2. Needs MSP_R2_BUCKET, MSP_R2_ENDPOINT and the S3 access key pair."""

    name = "r2"

    def __init__(self) -> None:
        s = get_settings()
        if not (s.r2_bucket and s.r2_endpoint and s.r2_access_key_id and s.r2_secret_access_key):
            raise StorageError("storage_not_configured")
        self.bucket, self.endpoint = s.r2_bucket, s.r2_endpoint
        self._key_id, self._secret = s.r2_access_key_id, s.r2_secret_access_key

    def _client(self):
        try:
            import boto3  # noqa: PLC0415 - only the R2 path needs it
        except ImportError as e:  # pragma: no cover - requirements include boto3 in production
            raise StorageError("storage_unavailable") from e
        return boto3.client("s3", endpoint_url=self.endpoint, aws_access_key_id=self._key_id,
                            aws_secret_access_key=self._secret, region_name="auto")

    def presign_put(self, key: str, content_type: str, expires: int = 900) -> dict:
        url = self._client().generate_presigned_url("put_object", Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type}, ExpiresIn=expires)
        return {"url": url, "method": "PUT", "headers": {"Content-Type": content_type}}

    def save(self, key: str, src: BinaryIO, max_bytes: int) -> int:
        fd, tmp = tempfile.mkstemp()
        p = Path(tmp)
        os.close(fd)
        try:
            total = 0
            with open(p, "wb") as out:
                while chunk := src.read(1024 * 256):
                    total += len(chunk)
                    if total > max_bytes:
                        raise StorageError("file_too_large")
                    out.write(chunk)
            self._client().upload_file(str(p), self.bucket, key, ExtraArgs={"ContentType": "application/octet-stream"})
            return total
        finally:
            p.unlink(missing_ok=True)

    def stat(self, key: str) -> int | None:
        try:
            return int(self._client().head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except Exception:  # noqa: BLE001 - a missing object is the answer, not a crash
            return None

    def delete(self, key: str) -> None:
        try:
            self._client().delete_object(Bucket=self.bucket, Key=key)
        except Exception:  # noqa: BLE001 - deleting something already gone is fine
            pass


def get_backend() -> StorageBackend:
    """The configured backend. One place decides, so tests can point MSP_STORAGE_BACKEND at local."""
    name = (os.environ.get("MSP_STORAGE_BACKEND") or get_settings().storage_backend or "local").lower()
    return R2Backend() if name == "r2" else LocalBackend()


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 256):
            h.update(chunk)
    return h.hexdigest()
