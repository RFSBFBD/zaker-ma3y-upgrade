"""Text-only study material: recordings and PDFs are turned into text, the original is deleted, only text counts,
near-duplicates are blocked, a failed recording never loses finished chunks or pays twice."""
from __future__ import annotations
import os
import stat
import subprocess
import pytest
from sqlalchemy import select

from app.core.settings_store import set_setting
from app.jobs import worker
from app.lectures import convert, service, similar, storage
from app.models import Lecture, Upload
from conftest import FakeProvider, GOOD_PACK, LECTURE, make_user
from test_lifecycle import _mixed_pdf, subj
from test_library import login


def tone(path, seconds, freq=440):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", str(path)], check=True)
    return open(path, "rb").read()


class Texts(FakeProvider):
    """Each transcription returns the next text; optionally fails once on a given call number."""
    def __init__(self, texts, fail_on=None):
        super().__init__(GOOD_PACK)
        self.texts, self.fail_on, self.n = texts, fail_on, 0

    def transcribe(self, audio, mime):
        from app.orchestration.provider import GenResult, ProviderError
        self.n += 1
        if self.fail_on == self.n:
            self.fail_on = None
            raise ProviderError("boom")
        return GenResult(self.texts[(self.n - 1) % len(self.texts)], 100, 50)


def drain(db, p):
    while worker.run_once(db, p):
        pass
    db.expire_all()


def test_recording_is_transcribed_original_deleted_only_text_counts(db, tmp_path):
    u = make_user(db); s = subj(db, u)
    lec, new = service.ingest(db, u, s.id, "تسجيل", tone(tmp_path / "a.wav", 3))
    db.commit()
    up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id))
    path = up.temp_path
    assert new and os.path.exists(path)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600           # private while it waits
    assert u.id and storage.usage(db, u.id)["derived_bytes"] == 0   # the waiting file is temp space, not student quota
    drain(db, Texts(["محاضرة عن الكلية والترشيح الكبيبي في الجسم"]))
    lec, up = db.get(Lecture, lec.id), db.get(Upload, up.id)
    assert lec.transcript and lec.status in ("ready", "processing")
    assert up.temp_path is None and not os.path.exists(path) and up.original_deleted_at and up.partial is None
    us = storage.usage(db, u.id)
    assert us["temp_bytes"] == 0 and us["derived_bytes"] == lec.md_bytes + lec.pack_bytes   # only text (and the pack) counts
    assert not [f for f in storage.media_dir().glob("*.bin") if f.name.startswith(up.sha256[:16])]


def test_failed_recording_keeps_finished_chunks_and_retry_does_not_pay_twice(db, tmp_path, monkeypatch):
    monkeypatch.setattr(convert, "CHUNK_SECONDS", 2); monkeypatch.setattr(service, "AUTO_RETRIES", 0)
    u = make_user(db); s = subj(db, u)
    lec, _ = service.ingest(db, u, s.id, "طويل", tone(tmp_path / "b.wav", 7, 523))
    db.commit()
    p = Texts([f"الجزء رقم {i} من المحاضرة عن وظائف الكلية والترشيح" for i in range(1, 9)], fail_on=3)
    drain(db, p)
    lec = db.get(Lecture, lec.id); up = db.scalar(select(Upload).where(Upload.lecture_id == lec.id))
    assert lec.status == "failed" and lec.error == "provider_error" and not lec.transcript
    assert up.temp_path and os.path.exists(up.temp_path) and len(up.partial) == 2   # original kept briefly for the retry, 2 chunks saved
    assert service.retry_lecture(db, u, lec.id); db.commit()
    drain(db, p)
    lec = db.get(Lecture, lec.id); up = db.get(Upload, up.id)
    assert lec.transcript and p.n == 5     # 4 chunks: 2 done, 1 failed, then only the 2 missing ones; never 6 calls
    assert "الجزء رقم 1" in lec.transcript and up.temp_path is None and up.partial is None


def test_exact_same_file_is_blocked_before_any_ai(db, tmp_path):
    u = make_user(db); s = subj(db, u)
    data = tone(tmp_path / "c.wav", 3, 330)
    a, n1 = service.ingest(db, u, s.id, "a", data); db.commit()
    b, n2 = service.ingest(db, u, s.id, "b", data); db.commit()
    assert n1 and not n2 and a.id == b.id


def test_near_duplicate_text_is_still_converted_and_only_noted(db):
    """A lecture that looks like another one the student has is never thrown away: it is converted like any
    other and the card carries a quiet note. Only the exact same file is stopped before any work."""
    u = make_user(db); s = subj(db, u)
    p = FakeProvider(GOOD_PACK)
    a, _ = service.ingest(db, u, s.id, "a", LECTURE.encode()); db.commit(); drain(db, p)
    before = storage.usage(db, u.id)["derived_bytes"]; calls = p.calls
    b, new = service.ingest(db, u, s.id, "b", (LECTURE + "\n\nجملة زيادة صغيرة.").encode()); db.commit()
    assert new                                                    # different bytes, so the exact hash does not catch it
    drain(db, p)
    b = db.get(Lecture, b.id); upb = db.scalar(select(Upload).where(Upload.lecture_id == b.id))
    assert b.status == "ready" and b.transcript and b.md_bytes > 0            # kept, converted, studyable
    assert b.error == "similar_content"                                       # only a note, never a failure
    assert upb.temp_path is None and upb.status == "converted"
    assert p.calls > calls                                                    # the pack was really built
    assert storage.usage(db, u.id)["derived_bytes"] > before                   # and it is charged like any other
    c, new = service.ingest(db, u, s.id, "c", (LECTURE + "\n\nجملة زيادة صغيرة.").encode()); db.commit()
    assert not new and c.id == b.id                                # the same file again is stopped without any work


def test_near_duplicate_pdf_and_other_students_content_is_not_compared(db):
    u = make_user(db); o = make_user(db, phone="01220000612"); s = subj(db, u); so = subj(db, o)
    p = FakeProvider(GOOD_PACK)
    a, _ = service.ingest(db, u, s.id, "a", _mixed_pdf(), True); db.commit(); drain(db, p)
    assert db.get(Lecture, a.id).transcript
    b, new = service.ingest(db, u, s.id, "b", _mixed_pdf() + b"\n%x\n", True); db.commit(); assert new; drain(db, p)
    assert db.get(Lecture, b.id).error == "similar_content" and db.get(Lecture, b.id).transcript
    d, _ = service.ingest(db, o, so.id, "same", _mixed_pdf() + b"\n%y\n", True); db.commit(); drain(db, p)
    assert db.get(Lecture, d.id).transcript                        # another student may study the same document


def test_similarity_ignores_diacritics_and_headings_and_separates_different_texts():
    a = "## الجزء 1 (من الدقيقة 0)\n\nالكُلْيَةُ تُرَشِّحُ الدَّمَ في الكُبَيْبَةِ ثم تُعِيدُ امتصاصَ الماءِ والأملاحِ"
    b = "الكلية ترشح الدم في الكبيبة ثم تعيد امتصاص الماء والأملاح"
    assert similar.similarity(similar.shingles(a), similar.shingles(b)) > 0.9
    c = "القلب له اربع حجرات وصمامات تفتح وتغلق مع كل نبضة لتوجيه الدم"
    assert similar.similarity(similar.shingles(a), similar.shingles(c)) < 0.2


def test_recording_longer_than_the_limit_is_refused_before_anything_is_stored(db, tmp_path):
    u = make_user(db); s = subj(db, u)
    set_setting(db, "max_recording_min", "0.02"); db.commit()
    with pytest.raises(service.IngestError) as e:
        service.ingest(db, u, s.id, "x", tone(tmp_path / "d.wav", 3, 600))
    assert e.value.code == "recording_too_long"
    assert not db.scalars(select(Upload).where(Upload.user_id == u.id)).all()


def test_api_marks_a_repeat_upload_and_the_youtube_route_is_gone(db):
    make_user(db, phone="01220000611")
    c, h = login("01220000611")
    sid = c.post("/api/subjects", json={"name": "مادة"}, headers=h).json()["id"]
    f = {"file": ("a.txt", LECTURE.encode(), "text/plain")}
    r1 = c.post("/api/lectures", data={"subject_id": sid}, files=f, headers=h).json()
    r2 = c.post("/api/lectures", data={"subject_id": sid}, files={"file": ("a.txt", LECTURE.encode(), "text/plain")}, headers=h).json()
    assert r1["new"] and not r2["new"] and r2["duplicate"] and r2["duplicate_ar"] and r2["id"] == r1["id"]
    assert c.post("/api/lectures/youtube", json={"subject_id": sid, "url": "https://youtu.be/dQw4w9WgXcQ", "transcript": "x" * 80}, headers=h).status_code in (404, 405, 422)
    d = c.get(f"/api/lectures/{r1['id']}", headers=h).json()
    assert "video_links" not in d and "source_url" not in d
