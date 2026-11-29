from __future__ import annotations
import asyncio
import os
from pathlib import Path
from app.lectures import storage, service
from app.core.config import get_settings


class FakeUpload:
    """Hands out at most `n` bytes per read, records the biggest read it was asked for, and counts bytes served."""
    def __init__(self, total: int):
        self.left, self.served, self.max_ask = total, 0, 0

    async def read(self, n: int = -1) -> bytes:
        self.max_ask = max(self.max_ask, n)
        k = min(n, self.left)
        self.left -= k; self.served += k
        return b"a" * k


def test_spool_streams_in_chunks_and_stops_just_past_the_limit():
    f = FakeUpload(50 * 1024 * 1024)
    sp = asyncio.run(storage.spool_upload(f, 5 * 1024 * 1024))
    try:
        assert sp.too_big and sp.size == 5 * 1024 * 1024 + 1
        assert f.served == sp.size                      # it stopped reading; the other 45 MB were never pulled
        assert f.max_ask <= storage.CHUNK               # never asked for more than 1 MB at a time
        assert len(sp.head) == storage.SPOOL_HEAD       # memory holds only the head, not the file
        assert os.path.getsize(sp.path) == sp.size and oct(os.stat(sp.path).st_mode & 0o777) == "0o600"
    finally:
        sp.discard()
    assert not Path(sp.path).exists()


def test_spool_hash_matches_and_small_files_are_not_too_big():
    f = FakeUpload(3000)
    sp = asyncio.run(storage.spool_upload(f, 10_000))
    try:
        import hashlib
        assert not sp.too_big and sp.size == 3000 and sp.sha == hashlib.sha256(b"a" * 3000).hexdigest()
    finally:
        sp.discard()


def test_oversize_upload_is_refused_and_leaves_no_file(db):
    from conftest import make_user
    from app.models import Subject
    u = make_user(db, phone="01277770081")
    s = Subject(user_id=u.id, name="x"); db.add(s); db.flush()
    before = set(os.listdir(storage.media_dir()))
    sp = asyncio.run(storage.spool_upload(FakeUpload(4096), 1024))
    try:
        service.ingest_spooled(db, u, s.id, "t", sp)
        assert False
    except service.IngestError as e:
        assert e.code == "file_too_large"
    assert not Path(sp.path).exists() and set(os.listdir(storage.media_dir())) == before     # the spool file is deleted on refusal
    db.rollback()
