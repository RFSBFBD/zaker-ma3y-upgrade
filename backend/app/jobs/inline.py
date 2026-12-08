"""Run a just-enqueued job inside the API process, so it starts in a second instead of a quarter of an hour.

The worker runs as a child process of the web service and sleeps on the wake file for up to
``MSP_WORKER_POLL_SECONDS`` (900s by default). When the wake file cannot be written (a read-only media
directory, a different media path per process) nothing tells the worker, and the lecture sits "queued"
until its next poll. This module removes that wait for the common case: right after a job is enqueued, one
thread waits for the row to become visible (the request commits after the handler returns) and runs it here.

The worker stays as the safety net: retries, leftovers from a crash, and jobs enqueued while the API was
restarting. ``claim()`` locks the row, so the two never run the same job twice.
"""
from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger("inline")

def _default_wait() -> float:
    """How long the in-process kick waits for the row to be committed. A slow upload can take longer than ten seconds
    to reach the database, and the kick then gave up and left the job to the worker's long poll."""
    try:
        return max(1.0, float(os.environ.get("MSP_INLINE_WAIT_SECONDS") or 45))
    except ValueError:
        return 45.0


DEFAULT_WAIT_SECONDS = _default_wait()


def enabled() -> bool:
    """On unless MSP_INLINE_JOBS=0 (an operator can turn it off without a code change)."""
    return (os.environ.get("MSP_INLINE_JOBS") or "1").strip() not in ("0", "false", "no")


def kick(job_id: int | None, wait_seconds: float = DEFAULT_WAIT_SECONDS) -> None:
    """Start `job_id` in a background thread once its row is committed. Never raises, never blocks the request."""
    if not job_id or not enabled():
        return
    try:
        threading.Thread(target=_wait_and_run, args=(int(job_id), wait_seconds), daemon=True, name="inline-job").start()
    except Exception:  # noqa: BLE001 - the worker is the safety net; the request must not fail here
        log.exception("could not start the inline job thread for %s", job_id)


def _wait_and_run(job_id: int, wait_seconds: float) -> None:
    from ..core.db import new_session
    from ..models import Job
    from . import worker

    deadline = time.time() + max(0.0, wait_seconds)
    db = new_session()
    try:
        while time.time() < deadline:
            job = db.get(Job, job_id)
            if job is not None and job.status == "queued":
                break
            if job is not None and job.status != "queued":
                return  # someone else took it (the worker, or a retry that already ran)
            db.rollback()
            time.sleep(0.2)
        else:
            log.warning("inline job %s was not visible after %.0fs; the worker will pick it up", job_id, wait_seconds)
            return
        drain(db, 1)
    except Exception:  # noqa: BLE001
        log.exception("inline job %s failed to start", job_id)
    finally:
        db.close()


def queue_state() -> dict:
    """What the queue holds right now, so a tick that ran nothing can say why. Never raises."""
    from sqlalchemy import func, select

    from ..core.db import new_session
    from ..models import Job

    db = new_session()
    try:
        counts = {status: n for status, n in db.execute(select(Job.status, func.count()).group_by(Job.status)).all()}
        job = db.scalar(select(Job).where(Job.status.in_(("queued", "running"))).order_by(Job.id))
        return {
            "jobs": counts,
            "oldest": None if job is None else {
                "id": job.id, "type": job.type, "status": job.status, "attempts": job.attempts,
                "run_after": job.run_after.isoformat() if job.run_after else None,
                "locked_at": job.locked_at.isoformat() if job.locked_at else None,
                "last_error": job.last_error,
            },
        }
    except Exception:  # noqa: BLE001 - diagnostics must never break the tick
        log.exception("queue_state failed")
        return {}
    finally:
        db.close()


def drain(db=None, limit: int = 3) -> int:
    """Run up to `limit` queued jobs now. Returns how many ran. Never raises."""
    from ..core.db import new_session
    from ..orchestration import registry
    from ..orchestration.provider import get_provider
    from . import worker

    own = db is None
    db = db or new_session()
    ran = 0
    try:
        provider = registry.resolve(db, "summary") or get_provider()
        for _ in range(max(1, limit)):
            if not worker.run_once(db, provider):
                break
            ran += 1
    except Exception:  # noqa: BLE001 - a background job must never take the API down
        log.exception("inline drain failed")
    finally:
        if own:
            db.close()
    return ran
