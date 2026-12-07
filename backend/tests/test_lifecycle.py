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
    assert storage.usage(db, u.id) == {"derived_bytes": 0, "temp_bytes": 0, "stored_bytes": 0}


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


def _mixed_pdf() -> bytes:
    """Page 1 has text; page 2 has an image. Hand-built so the test needs no PDF library."""
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 6 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Contents 8 0 R /Resources << /XObject << /Im0 7 0 R >> >> >>",
        None, None,
    ]
    text = b"BT /F1 12 Tf 20 250 Td (Zorb is measured in glimmers per second and is a fictional unit.) Tj ET"
    img = b"\xff\x00\x00" * 4
    streams = {4: (b"", text), 7: (b"/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 ", img), 8: (b"", b"q 100 0 0 100 20 20 cm /Im0 Do Q")}
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode()
        if o is None:
            d, body = streams[i]
            out += b"<< " + d + f"/Length {len(body)} >>\nstream\n".encode() + body + b"\nendstream"
        else:
            out += o
        out += b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Root 1 0 R /Size {len(objs) + 1} >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def test_mixed_pdf_fails_until_student_accepts_image_loss_then_converts(db):
    u = make_user(db)
    s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "mixed", _mixed_pdf())
    db.commit()
    while worker.run_once(db, None):
        pass
    db.refresh(lec)
    assert lec.status == "failed" and lec.error == "image_content_not_converted"
    assert service.retry_lecture(db, u, lec.id, accept_loss=False)  # plain retry cannot succeed
    db.commit()
    while worker.run_once(db, None):
        pass
    db.refresh(lec)
    assert lec.error == "image_content_not_converted"
    assert service.retry_lecture(db, u, lec.id, accept_loss=True)
    db.commit()
    while worker.run_once(db, None):
        pass
    db.refresh(lec)
    assert lec.error != "image_content_not_converted" and "Zorb" in lec.transcript


def test_retention_journey_abandoned_orphan_and_retry_after_purge(db):
    from app.lectures import storage as st
    u = make_user(db)
    s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "t", LECTURE.encode())
    db.commit()
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id))
    path = up.temp_path
    # an upload nobody converted for longer than the abandoned window is removed
    r = st.purge_expired(db, now=datetime.now(timezone.utc) + timedelta(hours=2))
    db.commit()
    assert r["abandoned"] == 1 and not os.path.exists(path)
    # an unreferenced file older than 10 minutes is removed, a fresh one is kept
    old, fresh = st.media_dir() / "orphan-old.bin", st.media_dir() / "orphan-new.bin"
    old.write_bytes(b"x"); fresh.write_bytes(b"x")
    os.utime(old, (1, 1))
    r = st.purge_expired(db)
    assert r["orphans"] >= 1 and not old.exists() and fresh.exists()
    fresh.unlink()
    # after a failed original is purged, retry is refused (the student must upload again)
    db.refresh(lec)
    lec.status = "failed"
    db.commit()
    assert service.retry_lecture(db, u, lec.id) is False


def test_purge_never_touches_converted_markdown(db):
    from app.lectures import storage as st
    u = make_user(db)
    s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "t", LECTURE.encode())
    db.commit()
    while worker.run_once(db, None):
        pass
    db.refresh(lec)
    assert lec.transcript
    st.purge_expired(db, now=datetime.now(timezone.utc) + timedelta(days=30))
    db.commit()
    db.refresh(lec)
    assert lec.transcript and lec.md_bytes > 0
