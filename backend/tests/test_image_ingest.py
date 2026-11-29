"""Photos (pages, board, handwriting) become one lecture: text is extracted, the photos are deleted, duplicates are blocked,
only text counts toward quota, a failed photo is not paid twice."""
from __future__ import annotations
import os
import struct
import zlib
import pytest
from sqlalchemy import select

from app.jobs import worker
from app.lectures import service, storage
from app.models import Lecture, Upload
from app.orchestration.provider import GenResult, ProviderError
from conftest import FakeProvider, GOOD_PACK, make_user
from test_lifecycle import subj


def png(seed: int) -> bytes:
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raw = b"".join(b"\x00" + bytes([(seed + x) % 256 for x in range(8)]) for _ in range(8))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 8, 8, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class Ocr(FakeProvider):
    def __init__(self, texts, fail_on=None):
        super().__init__(GOOD_PACK)
        self.texts, self.fail_on, self.n = texts, fail_on, 0

    def ocr_image(self, data, mime):
        self.n += 1
        if self.fail_on == self.n:
            self.fail_on = None
            raise ProviderError("boom")
        assert mime == "image/png"
        return GenResult(self.texts[(self.n - 1) % len(self.texts)], 300, 100)


def drain(db, p):
    while worker.run_once(db, p):
        pass
    db.expire_all()


T1 = "الصفحة الأولى: وحدة الميرون بتنظم مادة الأوكسيرين في الجسم الافتراضي."
T2 = "الصفحة التانية: عدد الخلايا حوالي أربعين ألف خلية من النوع الخاص."


def test_several_photos_one_lecture_text_only_originals_deleted(db):
    u = make_user(db); s = subj(db, u)
    lec, new = service.ingest_images(db, u, s.id, "صور", [png(1), png(2)])
    db.commit()
    ups = list(db.scalars(select(Upload).where(Upload.lecture_id == lec.id)))
    paths = [x.temp_path for x in ups]
    assert new and len(ups) == 2 and all(os.path.exists(p) for p in paths)
    assert storage.usage(db, u.id)["derived_bytes"] == 0          # waiting photos are temp space, not quota
    p = Ocr([T1, T2])
    drain(db, p)
    lec = db.get(Lecture, lec.id)
    assert p.n == 2 and lec.source == "image" and "## صفحة 1" in lec.transcript and "## صفحة 2" in lec.transcript
    assert "الميرون" in lec.transcript and "أربعين" in lec.transcript
    ups = list(db.scalars(select(Upload).where(Upload.lecture_id == lec.id)))
    assert all(x.temp_path is None and x.original_deleted_at and x.partial is None for x in ups)
    assert not any(os.path.exists(x) for x in paths)
    us = storage.usage(db, u.id)
    assert us["temp_bytes"] == 0 and us["derived_bytes"] == lec.md_bytes + lec.pack_bytes


def test_same_photo_twice_is_not_stored_or_charged_twice(db):
    u = make_user(db); s = subj(db, u)
    lec, new = service.ingest_images(db, u, s.id, "صور", [png(10), png(10), png(11)])
    db.commit()
    assert new
    assert len(list(db.scalars(select(Upload).where(Upload.lecture_id == lec.id)))) == 2
    drain(db, Ocr([T1, T2]))
    lec2, new2 = service.ingest_images(db, u, s.id, "تاني", [png(10)])
    assert not new2 and lec2.id == lec.id                           # re-upload returns the existing lecture


def test_a_failed_photo_keeps_finished_text_and_is_not_paid_twice(db, monkeypatch):
    monkeypatch.setattr(service, "AUTO_RETRIES", 0)   # server auto-retry is covered in test_problems
    u = make_user(db); s = subj(db, u)
    lec, _ = service.ingest_images(db, u, s.id, "صور", [png(20), png(21)])
    db.commit()
    p = Ocr([T1, T2], fail_on=2)
    drain(db, p)
    lec = db.get(Lecture, lec.id)
    assert lec.status == "failed" and lec.error == "provider_error"
    first = p.n
    from app.lectures.service import retry_lecture
    assert retry_lecture(db, u, lec.id)
    db.commit()
    drain(db, p)
    assert db.get(Lecture, lec.id).transcript and p.n == first + 1    # only the failed photo was read again


def test_not_an_image_and_too_many_are_refused(db):
    u = make_user(db); s = subj(db, u)
    with pytest.raises(service.IngestError) as e:
        service.ingest_images(db, u, s.id, "x", [png(30), b"not an image at all"])
    assert e.value.code == "unsupported_type"
    with pytest.raises(service.IngestError) as e:
        service.ingest_images(db, u, s.id, "x", [png(i) for i in range(40, 40 + service.MAX_IMAGES + 1)])
    assert e.value.code == "too_many_images"


def test_no_text_in_photos_fails_with_too_little_text(db):
    u = make_user(db); s = subj(db, u)
    lec, _ = service.ingest_images(db, u, s.id, "صور", [png(50)])
    db.commit()
    drain(db, Ocr([""]))
    lec = db.get(Lecture, lec.id)
    assert lec.status == "failed" and lec.error == "too_little_text"


def test_provider_without_vision_is_reported(db):
    u = make_user(db); s = subj(db, u)
    lec, _ = service.ingest_images(db, u, s.id, "صور", [png(60)])
    db.commit()
    drain(db, FakeProvider(GOOD_PACK))
    assert db.get(Lecture, lec.id).error == "ocr_not_supported"


def test_endpoint_accepts_several_files(db):
    from test_library import login
    u = make_user(db, phone="01277770031"); s = subj(db, u)
    db.commit()
    c, h = login("01277770031")
    r = c.post("/api/lectures/images", headers=h, data={"subject_id": str(s.id), "title": "صور"},
               files=[("files", ("a.png", png(70), "image/png")), ("files", ("b.png", png(71), "image/png"))])
    assert r.status_code == 201 and r.json()["new"] is True
    bad = c.post("/api/lectures/images", headers=h, data={"subject_id": str(s.id)}, files=[("files", ("a.txt", b"hello hello hello", "text/plain"))])
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "unsupported_type"
