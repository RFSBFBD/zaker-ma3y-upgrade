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


def _peer_is_proxy(host: str) -> bool:
    """True when the socket peer is one of the configured proxy networks (Cloudflare, the bundled nginx, loopback)."""
    try:
        ip = ipaddress.ip_address((host or "").split("%")[0])
    except ValueError:
        return False
    for raw in get_settings().trusted_proxy_cidrs.split(","):
        cidr = raw.strip()
        if not cidr:
            continue
        try:
            if ip in ipaddress.ip_network(cidr, strict=False):
                return True
        except ValueError:
            continue
    return False


def client_ip(request: Request) -> str:
    """The real client address.

    Behind Cloudflare -> Render (and behind the bundled nginx locally) the socket peer is a proxy, so every
    IP-based rate limit would be shared by all students: one busy hour of logins locks everybody out and one
    attacker can trip it. Our Pages bridge reads Cloudflare's cf-connecting-ip at the edge and sends it as
    x-nibras-client-ip together with a shared secret (MSP_PROXY_SECRET), and that pair is what the rate limits
    key on; a caller who cannot produce the secret cannot choose its own key. The older Cloudflare-IP and
    X-Forwarded-For paths still apply when the socket peer is a known proxy, and otherwise the peer is the
    answer.
    """
    peer = request.client.host if request.client else ""
    if get_settings().trust_proxy:
        # The Pages bridge knows the student's address (Cloudflare's cf-connecting-ip at the edge) and proves it is
        # our bridge with a shared secret. Render's own proxy sits in front of the app, so the socket peer is never
        # a Cloudflare address and a peer-range check would reject every real request; the secret is what makes the
        # header unforgeable instead. Without a match the request is treated exactly as before.
        secret = get_settings().proxy_secret
        sent = request.headers.get("x-nibras-proxy-secret") or ""
        bridge = (request.headers.get("x-nibras-client-ip") or "").strip()
        if secret and bridge and hmac.compare_digest(sent, secret):
            return bridge[:64]
        if peer and _peer_is_proxy(peer):
            cf = (request.headers.get("cf-connecting-ip") or "").strip()
            if cf:
                return cf[:64]
            xff = request.headers.get("x-forwarded-for", "")
            last = xff.split(",")[-1].strip()
            if last:
                return last[:64]
    return peer or "unknown"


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
