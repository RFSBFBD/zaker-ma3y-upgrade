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


class _Mem:
    """A tiny async reader over bytes, so a test can spool an exact payload."""
    def __init__(self, data: bytes): self.data, self.pos = data, 0
    async def read(self, n: int = -1) -> bytes:
        k = len(self.data) if n is None or n < 0 else min(n, len(self.data) - self.pos)
        chunk = self.data[self.pos:self.pos + k]; self.pos += k
        return chunk


def test_reuploading_a_file_whose_lecture_was_deleted_still_gets_its_own_job(db):
    """Real case seen in production: a lecture is deleted (uploads.lecture_id goes NULL, upload stays 'converted',
    its convert job already exists), then the same file is uploaded again. The new lecture must get a NEW convert
    job instead of inheriting the finished one, otherwise it sits in 'queued' forever with no job behind it."""
    import asyncio
    from sqlalchemy import select
    from conftest import make_user
    from app.models import Subject, Job, Lecture
    u = make_user(db, phone="01277770092")
    s = Subject(user_id=u.id, name="x"); db.add(s); db.flush()
    data = b"%PDF-1.4\n" + b"x" * 5000

    lec1, new1 = service.ingest_spooled(db, u, s.id, "first", asyncio.run(storage.spool_upload(_Mem(data), 10 ** 6)))
    assert new1
    db.flush()
    first_job = db.scalar(select(Job).where(Job.payload["lecture_id"].astext == str(lec1.id)))
    assert first_job is not None

    # what the cleanup did in production: lecture deleted, its upload row kept, the convert job already finished
    first_job.status = "done"
    up = db.scalar(select(storage.Upload).where(storage.Upload.sha256 == storage.sha256_bytes(data)))
    up.lecture_id, up.status = None, "converted"
    db.delete(db.get(Lecture, lec1.id)); db.flush()

    lec2, new2 = service.ingest_spooled(db, u, s.id, "second", asyncio.run(storage.spool_upload(_Mem(data), 10 ** 6)))
    db.flush()
    assert new2 and lec2.id != lec1.id
    jobs = list(db.scalars(select(Job).where(Job.payload["lecture_id"].astext == str(lec2.id))))
    assert len(jobs) == 1 and jobs[0].status == "queued", "the new lecture must have its own queued convert job"
    db.rollback()
