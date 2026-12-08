"""A lecture whose job disappeared must not spin on "queued" forever."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.jobs import queue
from app.lectures.service import heal_stuck
from app.models import Job, Lecture, Subject
from conftest import make_user


def _lec(db, u, s, **kw):
    lec = Lecture(user_id=u.id, subject_id=s.id, title="t", source="text", **kw)
    db.add(lec)
    db.commit()
    return lec


def test_heal_requeues_when_the_text_is_there_and_fails_loudly_when_the_file_is_gone(db):
    u = make_user(db)
    s = Subject(user_id=u.id, name="مادة")
    db.add(s)
    db.flush()
    old = datetime.now(timezone.utc) - timedelta(minutes=30)
    has_text = _lec(db, u, s, status="queued", transcript="نص المحاضرة. " * 20, created_at=old)
    no_text = _lec(db, u, s, status="queued", created_at=old)

    fixed = heal_stuck(db)

    assert {"lecture_id": has_text.id, "action": "requeued_pack"} in fixed
    assert {"lecture_id": no_text.id, "action": "failed_upload_lost"} in fixed
    db.refresh(no_text)
    assert no_text.status == "failed" and no_text.error == "upload_lost"
    job = db.scalar(select(Job).where(Job.status == "queued"))
    assert job is not None and job.type == "study_pack" and job.payload["lecture_id"] == has_text.id


def test_heal_leaves_a_lecture_that_still_has_a_live_job_alone(db):
    u = make_user(db)
    s = Subject(user_id=u.id, name="مادة")
    db.add(s)
    db.flush()
    old = datetime.now(timezone.utc) - timedelta(minutes=30)
    lec = _lec(db, u, s, status="processing", transcript="نص. " * 10, created_at=old)
    queue.enqueue(db, "study_pack", {"lecture_id": lec.id}, "pack:heal-live")
    db.commit()

    assert heal_stuck(db) == []


def test_heal_ignores_a_lecture_that_just_arrived(db):
    u = make_user(db)
    s = Subject(user_id=u.id, name="مادة")
    db.add(s)
    db.flush()
    _lec(db, u, s, status="queued", transcript="نص. " * 10)
    assert heal_stuck(db) == []


def test_heal_one_repairs_the_lecture_the_student_opened(db):
    from app.lectures.service import heal_one
    u = make_user(db)
    s = Subject(user_id=u.id, name="مادة")
    db.add(s)
    db.flush()
    old = datetime.now(timezone.utc) - timedelta(minutes=2)
    lec = _lec(db, u, s, status="queued", created_at=old)
    from app.models import Upload
    db.add(Upload(user_id=u.id, lecture_id=lec.id, status="stored", temp_path="/tmp/x.txt", mime="text/plain", sha256="0"*64, size_bytes=10))
    db.commit()
    assert heal_one(db, lec) == {"lecture_id": lec.id, "action": "requeued_convert"}
    job = db.scalar(select(Job).where(Job.status == "queued"))
    assert job is not None and job.type == "convert_lecture"
    # a second open does not stack a second job on top of the live one
    assert heal_one(db, lec) is None


def test_heal_one_ignores_a_lecture_that_just_arrived(db):
    from app.lectures.service import heal_one
    u = make_user(db)
    s = Subject(user_id=u.id, name="مادة")
    db.add(s)
    db.flush()
    lec = _lec(db, u, s, status="queued", created_at=datetime.now(timezone.utc))
    assert heal_one(db, lec) is None
