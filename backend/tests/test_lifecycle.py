from __future__ import annotations
import os
import threading
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select

from app.core import db as dbm
from app.core.settings_store import set_setting
from app.jobs import worker
from app.lectures import service, storage
from app.models import AiCache, Lecture, Subject, Upload
from conftest import FakeProvider, GOOD_PACK, LECTURE, make_user


def subj(db, u):
    s = service.create_subject(db, u, "تشريح")
    db.commit()
    return s


def test_pdf_with_no_text_fails_and_original_is_kept_only_briefly(db):
    u = make_user(db)
    s = subj(db, u)
    from pypdf import PdfWriter
    import io
    w = PdfWriter(); w.add_blank_page(100, 100); b = io.BytesIO(); w.write(b)
    lec, _ = service.ingest(db, u, s.id, "ملف", b.getvalue())
    db.commit()
    while worker.run_once(db, None):
        pass
    db.refresh(lec)
    assert lec.status == "failed" and lec.error in ("no_text_layer", "image_content_not_converted")
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id))
    assert up.retain_until is not None  # bounded failure retention


def test_purge_removes_expired_failed_originals(db):
    u = make_user(db)
    s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "t", LECTURE.encode())
    db.commit()
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id))
    path = up.temp_path
    assert os.path.exists(path)
    up.status, up.retain_until = "failed", datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    r = storage.purge_expired(db)
    db.commit()
    assert not os.path.exists(path) and r


def test_dedupe_same_bytes_once(db):
    u = make_user(db)
    s = subj(db, u)
    a, n1 = service.ingest(db, u, s.id, "a", LECTURE.encode())
    b, n2 = service.ingest(db, u, s.id, "b", LECTURE.encode())
    db.commit()
    assert n1 and not n2 and a.id == b.id


def test_quota_blocks_when_full_and_admin_override(db):
    u = make_user(db)
    s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "a", LECTURE.encode())
    db.commit()
    while worker.run_once(db, FakeProvider(GOOD_PACK)):
        pass
    u.quota_bytes = 10
    db.commit()
    with pytest.raises(service.IngestError) as e:
        service.ingest(db, u, s.id, "b", (LECTURE + " زيادة").encode())
    assert e.value.code == "quota_full"
    u.quota_bytes = 5 * storage.MB
    db.commit()
    service.ingest(db, u, s.id, "b", (LECTURE + " زيادة").encode())


def test_delete_propagates_to_cache_and_files(db):
    u = make_user(db)
    s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "a", LECTURE.encode())
    db.commit()
    while worker.run_once(db, FakeProvider(GOOD_PACK)):
        pass
    assert db.scalar(select(AiCache).where(AiCache.lecture_id == lec.id)) is not None
    assert storage.delete_lecture(db, u, lec.id)
    db.commit()
    assert db.scalar(select(AiCache).where(AiCache.lecture_id == lec.id)) is None
    assert db.get(Lecture, lec.id) is None
    assert storage.usage(db, u.id) == {"derived_bytes": 0, "temp_bytes": 0}


def test_cannot_delete_other_users_lecture(db):
    a = make_user(db)
    b = make_user(db, phone="01122223333")
    s = subj(db, a)
    lec, _ = service.ingest(db, a, s.id, "a", LECTURE.encode())
    db.commit()
    assert storage.delete_lecture(db, b, lec.id) is False


def test_concurrent_uploads_cannot_exceed_temp_quota(db, pg_url):
    u = make_user(db)
    s = subj(db, u)
    set_setting(db, "temp_quota_mb", "1")
    db.commit()
    uid, sid = u.id, s.id
    results = []

    def go(i):
        sess = dbm.new_session()
        try:
            from app.models import User
            user = sess.get(User, uid)
            data = (f"محاضرة رقم {i} " * 40000).encode()  # ~0.6MB each, distinct bytes
            service.ingest(sess, user, sid, f"t{i}", data)
            sess.commit()
            results.append("ok")
        except service.IngestError as e:
            sess.rollback()
            results.append(e.code)
        finally:
            sess.close()

    ts = [threading.Thread(target=go, args=(i,)) for i in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    db.expire_all()
    assert storage.usage(db, uid)["temp_bytes"] <= 1 * storage.MB
    assert results.count("ok") >= 1 and "temp_quota" in results
