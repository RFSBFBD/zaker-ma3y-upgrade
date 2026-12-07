from __future__ import annotations
import hmac
import ipaddress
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
    """The client address for IP-based rate limits.

    Behind a proxy the socket peer is the proxy, so every limit would become global (one attacker locks everyone out).
    With MSP_TRUST_PROXY on, the address comes only from proxy_client_header (CF-Connecting-IP on the Cloudflare-to-Render
    path), and only if it is a single valid IP. Any other forwarded header, such as X-Forwarded-For, is ignored, so a client
    cannot pick its own address by sending it. When trust is on but the header is missing or invalid, the answer is a fixed
    "unknown" bucket and never the socket peer, because the peer can also be taken from a client-sent forwarded header."""
    s = get_settings()
    if s.trust_proxy:
        raw = request.headers.get(s.proxy_client_header, "").strip()
        try:
            return str(ipaddress.ip_address(raw))
        except ValueError:
            return "unknown"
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
