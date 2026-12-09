"""A job that is still working keeps its claim; a finished job never suppresses a new one.

Two failures this locks down:
- without a heartbeat, a job that runs longer than the stale window was requeued under its own worker, so the
  same paid AI call could run twice and the lecture could be written twice;
- a re-uploaded file reuses its Upload row, and the old ``convert:{upload_id}`` key returned a finished job,
  leaving the new lecture with no job at all and "queued" forever.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.jobs import queue
from app.models import Job


def _enqueue(db, key="convert:lec1"):
    job = queue.enqueue(db, "convert_lecture", {"lecture_id": 1}, key)
    db.commit()
    return job


def test_a_heartbeat_keeps_a_running_job_claimed(db):
    job = _enqueue(db)
    t0 = datetime.now(timezone.utc)
    claimed = queue.claim(db, now=t0)
    assert claimed is not None and claimed.id == job.id

    queue.heartbeat(db, job.id, now=t0 + timedelta(minutes=4))

    # six minutes after the claim: past the old 15-minute window's replacement, but the beat says it is alive
    assert queue.claim(db, now=t0 + timedelta(minutes=6)) is None
    db.refresh(job)
    assert job.status == "running"
    assert job.attempts == 1


def test_a_silent_job_is_requeued_and_claimed_again(db):
    job = _enqueue(db)
    t0 = datetime.now(timezone.utc)
    assert queue.claim(db, now=t0) is not None

    again = queue.claim(db, now=t0 + timedelta(minutes=6))
    assert again is not None and again.id == job.id
    assert again.attempts == 2


def test_a_finished_job_does_not_suppress_a_new_one(db):
    first = _enqueue(db, key="convert:lec7")
    queue.complete(db, first)

    second = _enqueue(db, key="convert:lec7")
    assert second.id != first.id
    assert second.status == "queued"


def test_a_queued_job_still_stands_in_for_the_same_key(db):
    first = _enqueue(db, key="convert:lec8")
    again = _enqueue(db, key="convert:lec8")
    assert again.id == first.id
    n = db.scalar(select(func.count()).select_from(Job).where(Job.idem_key == "convert:lec8"))
    assert n == 1
