"""Postgres-backed job queue: idempotent enqueue, SKIP LOCKED claim, retry with backoff, stale recovery."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..models import Job
from . import inline, wake

STALE_AFTER = timedelta(minutes=15)


def enqueue(db: Session, type_: str, payload: dict[str, Any], idem_key: str, max_attempts: int = 3) -> Job:
    existing = db.scalar(select(Job).where(Job.idem_key == idem_key))
    if existing:
        return existing
    job = Job(type=type_, payload=payload, idem_key=idem_key, max_attempts=max_attempts)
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
