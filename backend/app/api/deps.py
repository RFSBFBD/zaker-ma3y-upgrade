from __future__ import annotations
import hmac
from typing import Iterator
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.db import new_session
from ..identity.service import resolve_session
from ..models import SessionRow, User

COOKIE = "sid"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def get_db() -> Iterator[Session]:
    s = new_session()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def client_ip(request: Request) -> str:
    """The real client address.

    Behind Cloudflare -> Render (and behind the bundled nginx locally) the socket peer is a proxy, so every
    IP-based rate limit would be shared by all students: one busy hour of logins locks everybody out and one
    attacker can trip it. Cloudflare writes CF-Connecting-IP for the original client and our Pages bridge
    overwrites X-Forwarded-For from it, so both are read only when MSP_TRUST_PROXY is on; the last
    X-Forwarded-For hop is the one our own proxy appended. Otherwise the socket peer is the answer.
    """
    if get_settings().trust_proxy:
        cf = (request.headers.get("cf-connecting-ip") or "").strip()
        if cf:
            return cf[:64]
        xff = request.headers.get("x-forwarded-for", "")
        last = xff.split(",")[-1].strip()
        if last:
            return last[:64]
    return request.client.host if request.client else "unknown"


def current(request: Request, db: Session = Depends(get_db)) -> tuple[User, SessionRow]:
    got = resolve_session(db, request.cookies.get(COOKIE))
    if not got:
        raise HTTPException(401, "unauthenticated")
    user, sess = got
    if request.method in UNSAFE:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, sess.csrf):
            raise HTTPException(403, "csrf")
    return user, sess


def current_user(c: tuple[User, SessionRow] = Depends(current)) -> User:
    return c[0]


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "admin_only")
    return user


def check_origin(request: Request) -> None:
    """Login/signup have no session yet, so they get a same-origin check instead of a CSRF token."""
    origin = request.headers.get("origin")
    if origin is None:
        return
    allowed = {o.strip() for o in get_settings().cors_origins.split(",") if o.strip()}
    host = request.headers.get("host", "")
    if origin not in allowed and not origin.endswith("//" + host):
        raise HTTPException(403, "bad_origin")
