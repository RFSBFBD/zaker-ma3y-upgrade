"""Local wake file: how the API tells the worker "there is a job" without polling the database.

Every database poll wakes a scale-to-zero Postgres (Neon Free: 100 CU-hours a month) for about
five minutes, so the worker cannot poll often enough to be responsive and stay cheap at the same
time. The API touches this file right after it enqueues a job; the worker sleeps on the file and
only asks the database when the file appears (or after its long idle interval). The file lives in
the media directory, which the API and the worker already share.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from ..core.config import get_settings

DEFAULT_NAME = ".wake"
log = logging.getLogger("wake")


def wake_path() -> Path:
    raw = (os.environ.get("MSP_WORKER_WAKE_FILE") or "").strip()
    if raw:
        return Path(raw)
    return Path(get_settings().media_dir) / DEFAULT_NAME


def poke() -> None:
    """Signal the worker. Never raises: a missing wake file must not fail the request that enqueued the job."""
    try:
        p = wake_path()
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        p.touch(exist_ok=True)
    except OSError as e:  # the worker will not hear about this job until its next poll: say so in the log
        log.warning("wake file %s could not be written (%s); the job waits for the worker's next poll", wake_path(), e)


def consume() -> bool:
    """True when a poke was waiting (and it is now cleared)."""
    try:
        p = wake_path()
        if p.exists():
            p.unlink()
            return True
    except OSError:
        pass
    return False


def wait(seconds: float, stop: dict | None = None, slice_seconds: float = 0.5) -> None:
    """Sleep until poked, until `seconds` pass, or until `stop["now"]` is set. No database traffic."""
    deadline = time.time() + max(0.0, seconds)
    while True:
        if consume():
            return
        if stop and stop.get("now"):
            return
        left = deadline - time.time()
        if left <= 0:
            return
        time.sleep(min(slice_seconds, left))
