"""Postgres-backed job queue: idempotent enqueue, SKIP LOCKED claim, retry with backoff, stale recovery."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Job
from . import inline, wake

STALE_AFTER = timedelta(minutes=5)

# A running job refreshes locked_at this often, so a job that is genuinely still working is never
# mistaken for one whose worker died. It must stay well below STALE_AFTER.
HEARTBEAT_SECONDS = 60.0


def enqueue(db: Session, type_: str, payload: dict[str, Any], idem_key: str, max_attempts: int = 3) -> Job:
    # Only a job that is still waiting or still running can stand in for this one. A done or failed row
    # with the same key must never suppress a new job: a re-uploaded file reuses its Upload row, and
    # returning the old finished job left the new lecture with no job at all (stuck on queued forever).
    existing = db.scalar(select(Job).where(Job.idem_key == idem_key, Job.status.in_(('queued', 'running'))))
    if existing:
        return existing
    key = idem_key
    if db.scalar(select(Job.id).where(Job.idem_key == idem_key).limit(1)) is not None:
        # The key belongs to a job that already finished. Returning it (the old behaviour) left the new lecture
        # with no job at all and stuck on queued forever, and the column is unique, so this job gets its own key.
        key = f"{idem_key}#{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    job = Job(type=type_, payload=payload, idem_key=key, max_attempts=max_attempts)
    db.add(job)
    db.flush()
    wake.poke()  # the worker picks it up in about a second without polling the database
    inline.kick(job.id)  # and this process starts it right away, without waiting for the worker's poll
    return job


def claim(db: Session, now: datetime | None = None) -> Job | None:
    now = now or datetime.now(timezone.utc)
    db.execute(update(Job).where(Job.status == "running", Job.locked_at < now - STALE_AFTER).values(status="queued"))
    job = db.scalar(select(Job).where(Job.status == "queued", Job.run_after <= now).order_by(Job.id).limit(1).with_for_update(skip_locked=True))
    if not job:
        db.commit()
        return None
    job.status, job.locked_at, job.attempts = "running", now, job.attempts + 1
    db.commit()
    return job


def heartbeat(db: Session, job_id: int, now: datetime | None = None) -> None:
    """Say "still working" for a claimed job, so a job that is genuinely running is never mistaken for one
    whose worker died. The sweep in ``claim()`` only requeues a job whose beat has gone quiet."""
    now = now or datetime.now(timezone.utc)
    db.execute(update(Job).where(Job.id == job_id, Job.status == "running").values(locked_at=now))
    db.commit()


def complete(db: Session, job: Job) -> None:
    job.status, job.last_error = "done", None
    db.commit()


def fail(db: Session, job: Job, error: str, now: datetime | None = None) -> None:
    now = now or datetime.now(timezone.utc)
    job.last_error = error[:200]
    if job.attempts >= job.max_attempts:
        job.status = "failed"
    else:
        job.status = "queued"
        job.run_after = now + timedelta(seconds=30 * 2 ** (job.attempts - 1))
    db.commit()
