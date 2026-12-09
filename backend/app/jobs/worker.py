from __future__ import annotations
import logging
import os
import signal
import threading
import time
from sqlalchemy.orm import Session

from ..core.db import new_session
from ..lectures import service, storage
from ..orchestration.provider import AiProvider, get_provider
from ..orchestration import registry
from . import queue, wake

log = logging.getLogger("worker")

# Set when a failed job is waiting for its retry: the worker wakes exactly then instead of
# waiting for the next (long) idle poll.
_RETRY_AT: list[float] = []


def _start_heartbeat(job_id: int) -> tuple[threading.Event, threading.Thread]:
    """Keep the claim fresh while the job runs. Without this a job that takes longer than the stale window is
    requeued under its own worker, runs a second time, and pays the provider twice."""
    stop = threading.Event()

    def beat() -> None:
        from ..core.db import new_session
        db = new_session()
        try:
            while not stop.wait(queue.HEARTBEAT_SECONDS):
                try:
                    queue.heartbeat(db, job_id)
                except Exception:  # noqa: BLE001 - a missed beat must never take the job down
                    db.rollback()
        finally:
            db.close()

    thread = threading.Thread(target=beat, daemon=True, name="job-heartbeat")
    thread.start()
    return stop, thread


def _log_job_failure(db: Session, job) -> None:
    from ..core.errorlog import log_error
    from ..models import Lecture
    try:
        lec = db.get(Lecture, job.payload.get("lecture_id")) if job.payload.get("lecture_id") else None
        if lec:
            lec.status, lec.error = "failed", "provider_error"
        log_error(db, lec.user_id if lec else None, "convert" if job.type == "convert_lecture" else "ai", "provider_error",
                  (job.last_error or "")[:200], lec.id if lec else None)
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


def _lane_for(job_type: str) -> str:
    """The AI lane a background job belongs to. Each surface keeps its own switch: a job that converts an upload must not stop
    because the admin switched summaries off, and the study pack is exactly the summary surface."""
    return "summary" if job_type == "study_pack" else "convert"


def run_once(db: Session, provider: AiProvider | None) -> bool:
    job = queue.claim(db)
    if not job:
        return False
    # Resolved per job, not once at startup: the admin's provider, model and off-switch changes apply to the next job with
    # no restart, and the line logged is the provider that actually served it.
    provider = registry.resolve(db, _lane_for(job.type)) or provider
    log.info("job %s (%s) provider: %s", job.id, job.type, provider.name if provider else "NOT CONNECTED")
    stop, thread = _start_heartbeat(job.id)
    try:
        if job.type == "convert_lecture":
            service.convert_job(db, provider, job.payload)
        elif job.type == "study_pack":
            service.study_pack_job(db, provider, job.payload)
        else:
            raise ValueError("unknown_job_type")
        queue.complete(db, job)
    except Exception as e:  # noqa: BLE001 - the queue records the error and retries with backoff
        db.rollback()
        log.warning("job %s failed: %s", job.id, e)
        queue.fail(db, job, type(e).__name__ + ":" + str(e))
        if job.status != "failed" and job.run_after is not None:
            _RETRY_AT.clear()
            _RETRY_AT.append(job.run_after.timestamp())
        if job.status == "failed":
            _log_job_failure(db, job)
    finally:
        stop.set()
        thread.join(timeout=2)
    return True


def _env_seconds(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name) or default)
    except ValueError:
        return default
    return value if value > 0 else default


def main(poll_seconds: float | None = None, cleanup_every: int = 300) -> None:  # pragma: no cover - process entry point
    # How long the worker may wait before it asks the database for work again. A short interval keeps a
    # scale-to-zero Postgres awake around the clock and burns its monthly compute allowance, so the default
    # is long and new jobs arrive through the wake file instead (see app/jobs/wake.py).
    poll = poll_seconds if poll_seconds is not None else _env_seconds("MSP_WORKER_POLL_SECONDS", 900.0)
    logging.basicConfig(level=logging.INFO)
    provider = get_provider()
    # The env provider is only the fallback: production keeps its keys in the database (registry.resolve reads them per job),
    # so this line alone said "NOT CONNECTED" while every job was served. Report what the database says too.
    with new_session() as probe:
        db_provider = registry.resolve(probe, "summary")
    log.info("worker started; env provider: %s; database provider: %s",
             provider.name if provider else "none", db_provider.name if db_provider else "none")
    log.info("idle poll %ss; wake file %s", int(poll), wake.wake_path())
    last_cleanup = 0.0
    stop = {"now": False}

    def _stop(*_: object) -> None:  # finish the current job, then exit: no job is cut in half
        stop["now"] = True
        log.info("shutdown requested; finishing current job")

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    while not stop["now"]:
        db = new_session()
        try:
            if time.time() - last_cleanup > cleanup_every:
                storage.purge_expired(db)
                from ..identity import service as _ident
                _ident.purge_expired_deleted(db)
                db.commit()
                last_cleanup = time.time()
            busy = run_once(db, provider)   # the lane and the provider are resolved per job inside run_once
        finally:
            db.close()
        if busy or stop["now"]:
            continue
        delay = poll
        if _RETRY_AT:
            delay = max(1.0, min(delay, _RETRY_AT[0] - time.time()))
            _RETRY_AT.clear()
        wake.wait(delay, stop)
    log.info("worker stopped cleanly")


if __name__ == "__main__":  # pragma: no cover
    main()
