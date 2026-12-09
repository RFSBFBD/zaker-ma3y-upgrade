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
        # Two steps, not elif: after deleting the file the shard directory is empty, and an empty shard left behind
        # accumulates one directory per deleted asset (the move command found it).
        if p.parent.is_dir() and not any(p.parent.iterdir()):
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


class S3AssetStore(AssetStore):
    """An S3-compatible object store (Cloudflare R2, Backblaze B2, Supabase Storage) over plain HTTP with SigV4.

    No SDK: the four operations are a signed PUT, GET, HEAD and DELETE, and the signing is the only subtle part, so it
    is here where it can be read and tested against a fake server. A 404 is a missing file; a 5xx, a timeout or a
    refused connection is `StoreUnavailable`, never a silent empty body.
    """

    def __init__(self, *, endpoint: str, bucket: str, access_key: str, secret_key: str, region: str = "auto"):
        self.endpoint = endpoint.rstrip("/")
        self.bucket = bucket
        self.access_key = access_key
        self.secret_key = secret_key
        self.region = region

    def _sign(self, method: str, key: str, payload: bytes) -> dict[str, str]:
        import datetime as _dt
        import hashlib as _h
        import hmac as _hm
        from urllib.parse import quote

        url_path = f"/{self.bucket}/{quote(key)}"
        host = self.endpoint.split("://", 1)[-1]
        now = _dt.datetime.now(_dt.timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date = now.strftime("%Y%m%d")
        payload_hash = _h.sha256(payload).hexdigest()
        canonical_headers = f"host:{host}\nx-amz-content-sha256:{payload_hash}\nx-amz-date:{amz_date}\n"
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join([method, url_path, "", canonical_headers, signed_headers, payload_hash])
        scope = f"{date}/{self.region}/s3/aws4_request"
        to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                             _h.sha256(canonical_request.encode()).hexdigest()])
        k = ("AWS4" + self.secret_key).encode()
        for part in (date, self.region, "s3", "aws4_request"):
            k = _hm.new(k, part.encode(), _h.sha256).digest()
        signature = _hm.new(k, to_sign.encode(), _h.sha256).hexdigest()
        return {
            "Authorization": f"AWS4-HMAC-SHA256 Credential={self.access_key}/{scope}, "
                             f"SignedHeaders={signed_headers}, Signature={signature}",
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }

    def _call(self, method: str, key: str, data: bytes | None = None):
        import httpx

        url = f"{self.endpoint}/{self.bucket}/{key}"
        headers = self._sign(method, key, data or b"")
        try:
            with httpx.Client(timeout=30) as client:
                resp = client.request(method, url, content=data, headers=headers)
        except httpx.HTTPError as exc:  # refused, timed out, DNS: the store is not reachable, say so
            raise StoreUnavailable(self.bucket) from exc
        if resp.status_code == 404:
            raise FileNotFoundError(key)
        if resp.status_code >= 500:
            raise StoreUnavailable(self.bucket)
        if resp.status_code >= 400:
            raise OSError(f"s3 {method} {key}: {resp.status_code} {resp.text[:200]}")
        return resp

    def put(self, key: str, data: bytes) -> None:
        self._call("PUT", key, data)

    def read(self, key: str) -> bytes:
        return self._call("GET", key).content

    def exists(self, key: str) -> bool:
        try:
            self._call("HEAD", key)
            return True
        except FileNotFoundError:
            return False

    def delete(self, key: str) -> None:
        try:
            self._call("DELETE", key)
        except FileNotFoundError:
            pass
