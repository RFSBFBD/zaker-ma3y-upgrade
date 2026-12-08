"""POST /api/internal/tick: the keep-alive cron asks the API to run any waiting job now.

The free Render plan gives no background service, so the worker sleeps on a wake file between long polls.
The GitHub Actions cron already pings /api/health every ten minutes to keep the instance warm; the same run
calls this endpoint, so a job that the inline path missed (an API restart, a failed wake file) starts within
ten minutes at worst instead of waiting for the worker's next 15-minute poll.

Guard: a shared key from MSP_INTERNAL_KEY, falling back to the tombstone secret (which production already
requires). With no key configured the endpoint answers 503 and does nothing, so it can never become an
unauthenticated "run my job" button.
"""
from __future__ import annotations

import os
import secrets

from fastapi import APIRouter, Header, HTTPException

from ..core.config import get_settings
from ..jobs import inline

router = APIRouter(prefix="/api/internal", tags=["internal"])


def _key() -> str:
    raw = (os.environ.get("MSP_INTERNAL_KEY") or "").strip()
    if raw:
        return raw
    tomb = (get_settings().tombstone_secret or "").strip()
    return "" if tomb == "dev-only-not-a-secret" else tomb


@router.post("/tick")
def tick(x_internal_key: str = Header(default="")) -> dict:
    key = _key()
    if not key:
        raise HTTPException(status_code=503, detail="internal_key_not_configured")
    if not secrets.compare_digest(x_internal_key.encode(), key.encode()):
        raise HTTPException(status_code=403, detail="forbidden")
    from ..core.db import session_scope
    from ..lectures.service import heal_stuck

    with session_scope() as db:
        healed = heal_stuck(db)          # a lecture whose job vanished gets a new one instead of waiting forever
    ran = inline.drain(limit=3)
    return {"ran": ran, "healed": healed, **inline.queue_state()}
