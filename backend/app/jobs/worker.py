from __future__ import annotations
import logging
import time
from sqlalchemy.orm import Session

from ..core.db import new_session
from ..lectures import service, storage
from ..orchestration.provider import AiProvider, get_provider
from . import queue

log = logging.getLogger("worker")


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
    return True


def main(poll_seconds: float = 2.0, cleanup_every: int = 300) -> None:  # pragma: no cover - process entry point
    logging.basicConfig(level=logging.INFO)
    provider = get_provider()
    log.info("worker started; AI provider: %s", provider.name if provider else "NOT CONNECTED")
    last_cleanup = 0.0
    while True:
        db = new_session()
        try:
            if time.time() - last_cleanup > cleanup_every:
                storage.purge_expired(db)
                db.commit()
                last_cleanup = time.time()
            busy = run_once(db, provider)
        finally:
            db.close()
        if not busy:
            time.sleep(poll_seconds)


if __name__ == "__main__":  # pragma: no cover
    main()
