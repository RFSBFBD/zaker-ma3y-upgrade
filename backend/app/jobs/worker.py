from __future__ import annotations
import logging
import signal
import time
from sqlalchemy.orm import Session

from ..core.db import new_session
from ..lectures import service, storage
from ..orchestration.provider import AiProvider, get_provider
from ..orchestration import registry
from . import queue

log = logging.getLogger("worker")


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


def run_once(db: Session, provider: AiProvider | None) -> bool:
    job = queue.claim(db)
    if not job:
        return False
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
        if job.status == "failed":
            _log_job_failure(db, job)
    return True


def main(poll_seconds: float = 2.0, cleanup_every: int = 300) -> None:  # pragma: no cover - process entry point
    logging.basicConfig(level=logging.INFO)
    provider = get_provider()
    log.info("worker started; AI provider: %s", provider.name if provider else "NOT CONNECTED")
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
            busy = run_once(db, registry.resolve(db, "summary") or provider)   # admin changes apply to the next job, no restart
        finally:
            db.close()
        if not busy and not stop["now"]:
            time.sleep(poll_seconds)
    log.info("worker stopped cleanly")


if __name__ == "__main__":  # pragma: no cover
    main()
