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
    """The real client address. Behind the bundled nginx the socket peer is always the proxy, which would make every
    IP-based rate limit global (one attacker locks everyone out). nginx overwrites X-Forwarded-For with the real peer,
    so it is trusted only when MSP_TRUST_PROXY is on."""
    if get_settings().trust_proxy:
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
